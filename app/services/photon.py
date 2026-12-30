"""Photon: the WhatsApp side.

The household should never have to open an app, remember a number or track a
thread. They get one message when it is arranged, in their own language, with
who is coming and when, and they can reply to it.

Photon's send SDK is TypeScript and speaks gRPC to their gateway, so the Python
backend talks to a very small bridge (`integrations/photon/bridge.mjs`) over
localhost. The bridge runs in dry mode when credentials are absent, which keeps
the whole flow testable before an account exists.
"""

from __future__ import annotations

import base64

import json
from dataclasses import dataclass

import httpx

from ..models import Booking, HelpRequest

SERVICE_LABELS = {
    "jharu_pocha": "cleaning (jharu-pocha)",
    "bartan": "utensils (bartan)",
    "cooking": "cooking",
    "laundry": "laundry",
    "other": "household work",
}

CONFIRMATION = """*Kaam set hai* ✅
{service}
Kaun aa raha hai: {worker_name}
Phone: {worker_phone}
Date: {service_date}
Pahunchne ka time: {arrival_time}
Kitna kaam: {duration} · {frequency}
Kaam: {scope}{rate_line}{verified_line}

Kuch badle to isi message ka jawab de dijiye."""

UNFILLED = """{service} ke liye {service_date} ({window}) par abhi koi confirm nahi hua.
Hum baaki numbers par try kar rahe hain aur jaise hi koi haan kahega, aapko bata denge.
Koi doosra din ya time theek ho to isi message par likh dijiye."""

FOLLOWUP = """{worker_name} kal {arrival_time} par aane wale hain.
Agar kuch badla ho to isi message ka jawab de dijiye."""


@dataclass
class Rendered:
    body: str
    language: str


def _pretty_date(iso: str) -> str:
    if not iso:
        return "the date asked for"
    try:
        from datetime import date as date_cls

        return date_cls.fromisoformat(iso).strftime("%a, %d %b %Y")
    except ValueError:
        return iso


def render_confirmation(booking: Booking, request: HelpRequest) -> Rendered:
    rate_line = ""
    if booking.rate_rupees:
        basis = getattr(booking, "rate_basis", "") or ""
        rate_line = f"\nRate: ₹{booking.rate_rupees:g}{(' ' + basis.replace('_', ' ')) if basis and basis != 'unknown' else ''}"
    verified_line = ""
    if getattr(booking, "police_verified", None):
        verified_line = "\nPolice verified: haan"

    body = CONFIRMATION.format(
        service=SERVICE_LABELS.get(request.service_type.value, "household work").capitalize(),
        worker_name=booking.worker_name,
        worker_phone=booking.worker_phone or "centre se pooch lein",
        service_date=_pretty_date(booking.service_date),
        arrival_time=booking.arrival_time,
        duration=f"{booking.duration_hours:g} hours",
        frequency=(getattr(request, "frequency", "") or "").replace("_", " "),
        scope=booking.scope or "as discussed",
        rate_line=rate_line,
        verified_line=verified_line,
    )
    return Rendered(body=body, language="hi-IN")


def render_unfilled(request: HelpRequest) -> Rendered:
    body = UNFILLED.format(
        service=SERVICE_LABELS.get(request.service_type.value, "household work"),
        service_date=_pretty_date(request.needed_date),
        window=request.time_window or "the time asked for",
    )
    return Rendered(body=body, language="hi-IN")


class PhotonSender:
    """Talks to the local Photon bridge, not to Photon directly."""

    def __init__(self, bridge_url: str, token: str = "", http: httpx.AsyncClient | None = None):
        self.bridge_url = bridge_url.rstrip("/")
        self.token = token
        self._http = http

    async def send(self, to_phone: str, body: str) -> None:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        client = self._http or httpx.AsyncClient(timeout=30.0)
        try:
            response = await client.post(
                f"{self.bridge_url}/send",
                json={"to": to_phone, "text": body},
                headers=headers,
            )
            response.raise_for_status()
        finally:
            if self._http is None:
                await client.aclose()


    async def send_voice_note(self, to_phone: str, audio: bytes, mime: str = "audio/ogg") -> None:
        """The same card, spoken, for a parent who will not read a screen.

        Sent only through the same bridge and the same settled moment as the text:
        a voice note is an alternative surface for one message, not a second one.
        """
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        client = self._http or httpx.AsyncClient(timeout=60.0)
        try:
            response = await client.post(
                f"{self.bridge_url}/send/voice",
                json={"to": to_phone, "audio_base64": base64.b64encode(audio).decode(),
                      "mime": mime},
                headers=headers,
            )
            response.raise_for_status()
        finally:
            if self._http is None:
                await client.aclose()


def parse_inbound(event: dict) -> dict | None:
    """A household reply, reduced to the two things we act on.

    The bridge forwards Photon's event shape; we only need who said it and what
    they said, because the interesting replies are short: "cancel", "kal nahi",
    "time badal do".
    """
    message = event.get("message") or event
    content = message.get("content") or {}
    text = content.get("body") if isinstance(content, dict) else None
    sender = message.get("from") or event.get("from")
    if not sender or not text:
        return None
    return {"from": sender, "text": str(text).strip(), "message_id": message.get("id")}


def intent_of(text: str) -> str:
    """Small, boring, and good enough: what does this reply want."""
    lowered = text.lower()
    # The post arrival check-in gets the first look, because its answers are the
    # shortest in the system: a bare haan or nahi.
    if any(word in lowered for word in ("nahi aayi", "nahi aya", "nahi aaya", "not come",
                                        "no one came", "koi nahi aaya", "नहीं आई", "नहीं आया")):
        return "arrived_no"
    if any(word in lowered for word in ("aa gayi", "aa gaya", "aa gaye", "pahunch gayi",
                                        "pahunch gaya", "arrived", "आ गई", "आ गया", "पहुँच गई")):
        return "arrived_yes"
    if any(word in lowered for word in ("cancel", "nahi chahiye", "नहीं चाहिए", "band karo", "stop")):
        return "cancel"
    if any(word in lowered for word in ("change", "badal", "shift", "reschedule", "kal", "postpone")):
        return "reschedule"
    if any(word in lowered for word in ("thanks", "thank", "dhanyavad", "theek hai", "ok", "okay")):
        return "ack"
    return "other"


__all__ = [
    "PhotonSender",
    "render_confirmation",
    "render_unfilled",
    "parse_inbound",
    "intent_of",
    "json",
]
