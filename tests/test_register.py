"""The register, checked as data: does it sound like a neighbour or a call centre.

Run:  python3 tests/test_register.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.coordination import register as reg  # noqa: E402


def main() -> None:
    # every language in the lineup addresses her the way her street does
    expected = {"hi-IN": "didi", "pa-IN": "bhenji", "bn-IN": "didi", "ml-IN": "chechi", "mr-IN": "tai"}
    for locale, word in expected.items():
        line = reg.opening_for(locale, "Sunita", clock="9")
        assert word in line, (locale, line)

    # the opener asks for a time, not for a yes
    for locale in expected:
        line = reg.opening_for(locale, "Sunita", clock="9").lower()
        assert "na?" not in line and "hain na" not in line, line
        assert any(word in line for word in ("kitne", "kinne", "koyta", "ethra", "kiti")), line

    # the call-centre smell test
    assert reg.sounds_like_a_call_centre("Kripya apna reference number batayein")
    assert reg.sounds_like_a_call_centre("Dhanyavaad, aapka request process ho raha hai")
    assert not reg.sounds_like_a_call_centre(reg.opening_for("hi-IN", "Sunita", clock="9"))

    # a language outside the lineup falls back to Hindi, never to English
    assert reg.register_for("pl-PL").prefix == "hi"

    print("register: five languages, no yes/no, no call-centre smell")


if __name__ == "__main__":
    main()
