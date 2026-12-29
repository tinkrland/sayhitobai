"""Sarvam AI - the household side of sayhitobai.

Three jobs, all on Indic languages:

* speech-to-text  - turn a voice note into text (saaras:v4)
* chat            - turn that text into a structured job, and translate the
                    confirmation into the household's language (sarvam-105b)
* text-to-speech  - read the confirmation back out loud (bulbul:v4-flash)

Auth is the `api-subscription-key` header, per the Sarvam docs. The key is read
from SARVAM_API_KEY and never logged.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from dataclasses import dataclass
from datetime import date as date_cls, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from ..config import Settings
from ..languages import SARVAM_LANGUAGES, language_name, normalize_household_language
from ..models import HelpRequestDraft, ServiceType

IST = ZoneInfo("Asia/Kolkata")


class SarvamError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, body: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


@dataclass
class Transcript:
    text: str
    language_code: str
    request_id: str = ""


EXTRACTION_SYSTEM_PROMPT = """You are the intake desk for sayhitobai, a service that arranges domestic help \
(cleaning, dishes, cooking, laundry) for Indian households. A household has described what it needs, \
usually in an Indian language, often casually.

Return ONE JSON object and nothing else, with exactly these keys:
{
  "service_type": one of "jharu_pocha" | "bartan" | "cooking" | "laundry" | "other",
  "service_detail": short description in the household's own language (e.g. "झाड़ू-पोछा और बर्तन"),
  "relative_day": one of "today" | "tomorrow" | "day_after" | "explicit" | "none",
  "needed_date": "YYYY-MM-DD" only when relative_day is "explicit", else "",
  "time_window": "HH:MM-HH:MM" in 24h local time (morning -> 07:00-09:00, evening -> 17:00-19:00),
  "duration_hours": number (default 2 if unstated),
  "society": apartment society or tower name, else "",
  "flat": flat or house number, else "",
  "area": locality or colony, else "",
  "city": city name, else "",
  "pincode": 6-digit pincode as string, else "",
  "bhk": home size such as "2BHK", else "",
  "bathrooms": number of bathrooms as an integer, 0 if unstated,
  "family_size": number of people living there as an integer, 0 if unstated,
  "frequency": "daily" | "alternate_days" | "weekly" | "one_time" | "monthly" | "",
  "worker_type": "cleaning" | "cooking" | "both" | "childcare" | "eldercare" | "",
  "cooking_pref": "veg" | "non_veg" | "both" | "not_applicable" | "",
  "meals": how many meals and which ones, else "",
  "verification_required": true only if they said police verification or ID check is needed,
  "budget_note": what they expect to pay, in their words, else "",
  "notes": anything else useful, in the household's own language, else "",
  "confidence": 0..1 how sure you are the job can be dispatched as-is
}

Rules:
- Never invent a pincode, phone number or address.
- Do the date in two steps. First set relative_day from what the household said:
  "aaj"/"today" -> today, "kal"/"tomorrow" -> tomorrow, "parso"/"day after" -> day_after,
  a specific named date -> explicit, no date mentioned -> none.
  Only when relative_day is explicit do you put the calendar date in needed_date.
  Do not compute tomorrow's date yourself.
- Keep service_detail and notes in the household's language; keep every other field machine-readable.
- Output JSON only, no prose, no code fences."""


class SarvamClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None):
        self.settings = settings
        self._http = http
        self._owns_http = http is None

    async def __aenter__(self) -> "SarvamClient":
        if self._http is None:
            self._http = httpx.AsyncClient(
                base_url=self.settings.sarvam_base_url, timeout=60.0
            )
        return self

    async def __aexit__(self, *exc) -> None:
        if self._owns_http and self._http is not None:
            await self._http.aclose()
            self._http = None

    # -- plumbing ---------------------------------------------------------
    @property
    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                base_url=self.settings.sarvam_base_url, timeout=60.0
            )
            self._owns_http = True
        return self._http

    @property
    def headers(self) -> dict[str, str]:
        if not self.settings.sarvam_api_key:
            raise SarvamError("SARVAM_API_KEY is not set")
        return {"api-subscription-key": self.settings.sarvam_api_key}

    async def _post_json(self, path: str, payload: dict, *, attempts: int = 2) -> dict:
        last: SarvamError | None = None
        for attempt in range(attempts):
            response = await self.http.post(
                path, json=payload, headers={**self.headers, "Content-Type": "application/json"}
            )
            if response.status_code < 400:
                return response.json()
            last = SarvamError(
                f"Sarvam {path} failed with {response.status_code}",
                response.status_code,
                response.text[:2000],
            )
            # 429 and 5xx are worth one more try on a live call; a 4xx is not.
            if response.status_code < 500 and response.status_code != 429:
                raise last
            await asyncio.sleep(0.6 * (attempt + 1))
        raise last or SarvamError(f"Sarvam {path} failed")

    # -- speech to text ---------------------------------------------------
    async def transcribe(
        self,
        audio: bytes,
        filename: str,
        language_code: str | None = None,
        mode: str = "transcribe",
    ) -> Transcript:
        data = {"model": self.settings.sarvam_stt_model, "mode": mode}
        if language_code:
            data["language_code"] = language_code
        files = {"file": (filename, audio, "application/octet-stream")}
        response = await self.http.post(
            "/speech-to-text", data=data, files=files, headers=self.headers
        )
        if response.status_code >= 400:
            raise SarvamError(
                f"Sarvam speech-to-text failed with {response.status_code}",
                response.status_code,
                response.text[:2000],
            )
        body = response.json()
        text = body.get("transcript") or ""
        if not text and isinstance(body.get("diarized_transcript"), dict):
            entries = body["diarized_transcript"].get("entries", [])
            text = " ".join(e.get("transcript", "") for e in entries).strip()
        return Transcript(
            text=text.strip(),
            language_code=body.get("language_code") or language_code or "hi-IN",
            request_id=body.get("request_id", ""),
        )

    # -- text to speech ---------------------------------------------------
    async def synthesize(self, text: str, language_code: str) -> bytes:
        body = await self._post_json(
            "/text-to-speech",
            {
                "text": text[:2500],
                "language_code": language_code,
                "model": self.settings.sarvam_tts_model,
                "speaker": self.settings.sarvam_tts_speaker,
                "speech_sample_rate": 22050,
            },
        )
        audios = body.get("audios") or []
        if not audios:
            raise SarvamError("Sarvam returned no audio")
        return base64.b64decode(audios[0])

    async def synthesize_for_phone(self, text: str, language_code: str) -> bytes:
        """8 kHz mu-law, which is what a phone line carries.

        Sarvam returns mu-law directly, so the audio we hand to the telephony
        bridge needs no resampling or codec conversion.
        """
        body = await self._post_json(
            "/text-to-speech",
            {
                "text": text[:2500],
                "language_code": language_code,
                "model": self.settings.sarvam_tts_model,
                "speaker": self.settings.sarvam_tts_speaker,
                "speech_sample_rate": 8000,
                "output_audio_codec": "mulaw",
            },
        )
        audios = body.get("audios") or []
        if not audios:
            raise SarvamError("Sarvam returned no audio")
        return base64.b64decode(audios[0])

    # -- chat -------------------------------------------------------------
    async def _chat(self, messages: list[dict], *, json_mode: bool = False) -> str:
        payload: dict = {
            "model": self.settings.sarvam_chat_model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": 2048,
            # sarvam-105b is a hybrid reasoning model; on short structured tasks
            # the default effort can spend the whole budget thinking and return
            # null content.
            "reasoning_effort": "low",
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        body = await self._post_json("/v2/chat/completions", payload)
        choices = body.get("choices") or []
        if not choices:
            raise SarvamError("Sarvam chat returned no choices")
        return (choices[0].get("message") or {}).get("content") or ""

    async def complete_json(self, system: str, user: str) -> dict:
        """One JSON object out of the chat model, for the live call loop."""
        raw = await self._chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            json_mode=True,
        )
        return _first_json_object(raw)

    async def extract_request(
        self, text: str, language_code: str | None = None
    ) -> HelpRequestDraft:
        today = datetime.now(IST).date().isoformat()
        language = normalize_household_language(language_code)
        content = (
            f"TODAY: {today} (Asia/Kolkata)\n"
            f"HOUSEHOLD LANGUAGE: {language} ({language_name(language)})\n"
            f"MESSAGE:\n{text}"
        )
        raw = await self._chat(
            [
                {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
            json_mode=True,
        )
        payload = _first_json_object(raw)
        draft = HelpRequestDraft(**_coerce_draft(payload))
        draft.needed_date = resolve_needed_date(
            draft.relative_day, draft.needed_date, datetime.now(IST).date()
        )
        return draft

    async def translate(self, text: str, source_language: str, target_language: str) -> str:
        """Translate with the dedicated translation endpoint.

        Done line by line: the endpoint returns one paragraph, which would
        flatten the WhatsApp template into an unreadable block.
        """
        if not text.strip() or source_language == target_language:
            return text
        lines = text.split("\n")
        translated: list[str] = []
        for line in lines:
            if not line.strip():
                translated.append("")
                continue
            translated.append(
                await self._translate_line(line, source_language, target_language)
            )
        return "\n".join(translated)

    async def _translate_line(
        self, text: str, source_language: str, target_language: str
    ) -> str:
        try:
            body = await self._post_json(
                "/translate",
                {
                    "input": text[:2000],
                    "source_language_code": source_language,
                    "target_language_code": target_language,
                    "model": self.settings.sarvam_translate_model,
                    "numerals_format": "international",
                },
            )
            translated = (body.get("translated_text") or "").strip()
            return translated or text
        except SarvamError:
            # fall back to the chat model rather than shipping an English
            # message to a household that asked for Hindi
            return await self._translate_via_chat(text, source_language, target_language)

    async def _translate_via_chat(
        self, text: str, source_language: str, target_language: str
    ) -> str:
        raw = await self._chat(
            [
                {
                    "role": "system",
                    "content": (
                        "Translate the user's message. Keep names, phone numbers, times, "
                        "dates and money amounts exactly as they are. Reply with the "
                        "translation only, no notes."
                    ),
                },
                {
                    "role": "user",
                    "content": f"From {source_language} to {target_language}:\n\n{text}",
                },
            ]
        )
        return raw.strip() or text


def resolve_needed_date(relative_day: str, explicit: str, today) -> str:
    """Turn what was heard into a real date, in code.

    Date arithmetic is the one field we refuse to leave to the model: "kal"
    means tomorrow, and a model that returns yesterday's date sends a worker to
    the wrong day.
    """
    day = (relative_day or "none").strip().lower()
    offsets = {"today": 0, "tomorrow": 1, "day_after": 2}
    if day in offsets:
        return (today + timedelta(days=offsets[day])).isoformat()
    if day == "explicit" and explicit:
        try:
            parsed = date_cls.fromisoformat(explicit.strip())
        except ValueError:
            return ""
        if parsed < today or (parsed - today).days > 120:
            return ""
        return parsed.isoformat()
    return ""


def _first_json_object(raw: str) -> dict:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start : index + 1])
    raise SarvamError("Sarvam chat did not return JSON", None, raw[:500])


_SERVICE_ALIASES = {
    "jharu_pocha": ServiceType.jharu_pocha,
    "jhadu_pocha": ServiceType.jharu_pocha,
    "cleaning": ServiceType.jharu_pocha,
    "safai": ServiceType.jharu_pocha,
    "bartan": ServiceType.bartan,
    "dishes": ServiceType.bartan,
    "utensils": ServiceType.bartan,
    "cooking": ServiceType.cooking,
    "khana": ServiceType.cooking,
    "laundry": ServiceType.laundry,
    "kapde": ServiceType.laundry,
}


def _coerce_draft(payload: dict) -> dict:
    allowed = set(HelpRequestDraft.model_fields)
    clean = {k: v for k, v in payload.items() if k in allowed}
    service = str(clean.get("service_type", "other")).strip().lower()
    clean["service_type"] = _SERVICE_ALIASES.get(service, ServiceType.other).value
    try:
        clean["duration_hours"] = float(clean.get("duration_hours") or 2.0)
    except (TypeError, ValueError):
        clean["duration_hours"] = 2.0
    try:
        clean["confidence"] = max(0.0, min(1.0, float(clean.get("confidence") or 0.5)))
    except (TypeError, ValueError):
        clean["confidence"] = 0.5
    clean["relative_day"] = str(clean.get("relative_day") or "none").strip().lower()
    for key in ("bathrooms", "family_size"):
        try:
            clean[key] = max(0, int(float(clean.get(key) or 0)))
        except (TypeError, ValueError):
            clean[key] = 0
    clean["verification_required"] = bool(clean.get("verification_required"))
    # the model likes to repeat the city inside the area ("Sector 12 Noida Noida")
    area, city = clean.get("area", ""), clean.get("city", "")
    if area and city:
        while city and area.endswith(city) and area[: -len(city)].strip().endswith(city):
            area = area[: -len(city)].strip()
        clean["area"] = area
    for key in ("service_detail", "needed_date", "time_window", "society", "flat", "area",
                "city", "pincode", "bhk", "frequency", "worker_type", "cooking_pref",
                "meals", "budget_note", "notes"):
        clean[key] = str(clean.get(key) or "").strip()
    clean.setdefault("pincode", "")
    return clean


__all__ = ["SarvamClient", "SarvamError", "Transcript", "SARVAM_LANGUAGES"]
