"""Live check of the Sarvam side with the real key. Makes four small API calls.

    python3 scripts/smoke_sarvam.py

Speaks a line, listens to it back, structures a household request, and
translates a confirmation. Nothing is dialled.
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import load_settings  # noqa: E402
from app.services.sarvam import SarvamClient  # noqa: E402
from app.services.whatsapp import render_confirmation  # noqa: E402
from app.models import Booking, HelpRequest  # noqa: E402


LINE = "नमस्ते, कल सुबह सात बजे सुनीता दीदी झाड़ू पोछा के लिए आएँगी।"
REQUEST_TEXT = "कल सुबह झाड़ू पोछा और बर्तन के लिए कोई भेज दीजिए, सेक्टर बारह नोएडा"


async def main() -> None:
    settings = load_settings()
    if not settings.sarvam_api_key:
        print("SARVAM_API_KEY is not set")
        raise SystemExit(1)

    async with SarvamClient(settings) as sarvam:
        audio = await sarvam.synthesize(LINE, "hi-IN")
        out = "sarvam_smoke.wav"
        with open(out, "wb") as handle:
            handle.write(audio)
        print(f"tts     ok  {len(audio)} bytes -> {out}")

        transcript = await sarvam.transcribe(audio, out, language_code="hi-IN")
        print(f"stt     ok  [{transcript.language_code}] {transcript.text}")

        draft = await sarvam.extract_request(REQUEST_TEXT, "hi-IN")
        print("extract ok  " + draft.model_dump_json())

        booking = Booking(
            request_id="req_demo",
            provider_id="prov_demo",
            worker_name="सुनीता देवी",
            worker_phone="+919810000001",
            service_date=draft.needed_date or "2026-12-30",
            arrival_time="07:15",
            duration_hours=2,
            scope="झाड़ू-पोछा और बर्तन",
            rate_rupees=400,
            confirmed_at="2026-12-29T00:00:00+00:00",
        )
        stub_request = HelpRequest(
            id="req_demo",
            household_id="hh_demo",
            contact_phone="+919811111111",
            household_language="hi-IN",
            call_locale="hi-IN",
            call_language_exact=True,
            call_language_note="",
            raw_text=REQUEST_TEXT,
            transcript=REQUEST_TEXT,
            service_type=draft.service_type,
            service_detail=draft.service_detail,
            needed_date=draft.needed_date,
            time_window=draft.time_window,
            duration_hours=draft.duration_hours,
            area=draft.area,
            city=draft.city,
            pincode=draft.pincode,
            notes=draft.notes,
            confidence=draft.confidence,
            status="confirmed",
            followup_round=0,
            created_at="2026-12-29T00:00:00+00:00",
            updated_at="2026-12-29T00:00:00+00:00",
        )
        english = render_confirmation(booking, stub_request).body
        hindi = await sarvam.translate(english, "en-IN", "hi-IN")
        print("translate ok\n" + hindi)


if __name__ == "__main__":
    asyncio.run(main())
