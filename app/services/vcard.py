"""The contact card that goes with the confirmation.

The parent should not have to type a number into the phone to read it at the
intercom. One attached card, the same name and number the guard is given, and
nothing to remember.
"""

from __future__ import annotations


def _escape(value: str) -> str:
    return (
        str(value or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def worker_vcard(name: str, phone: str, org: str = "sayhitobai", note: str = "") -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit() or ch == "+")
    lines = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"FN:{_escape(name)}",
        f"N:{_escape(name)};;;;",
        f"ORG:{_escape(org)}",
        f"TEL;TYPE=CELL,VOICE:{digits}",
        "END:VCARD",
    ]
    if note:
        lines.insert(-1, f"NOTE:{_escape(note)}")
    return "\r\n".join(lines) + "\r\n"


def filename_for(name: str) -> str:
    safe = "".join(ch if ch.isalnum() else "_" for ch in str(name or "worker")).strip("_")
    return f"{safe or 'worker'}.vcf"
