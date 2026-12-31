"""The states, the intent classes and the five families are one vocabulary."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.coordination import social  # noqa: E402


def main() -> None:
    states = [s for family in social.FAMILIES.values() for s in family]
    assert len(states) == len(set(states)), "a state belongs to one family"
    assert set(states) == set(social.INTENT_CLASS), set(social.INTENT_CLASS) - set(states)
    assert set(social.FAMILIES) == {
        social.COMMITMENT_SPECTRUM, social.CENTRE_DEFLECTION, social.ARRIVAL_DRIFT,
        social.SUBSTITUTION_LEAVE, social.SCOPE_BOUNDARY,
    }, social.FAMILIES
    # every family the grounding document names is non-empty and reads as itself
    for family, members in social.FAMILIES.items():
        assert members, family
        assert all(social.family_of(state) == family for state in members), family
    assert social.family_of(social.FIRM) == social.COMMITMENT_SPECTRUM
    assert social.family_of(social.PROXY) == social.CENTRE_DEFLECTION
    assert social.family_of(social.LANDMARK) == social.ARRIVAL_DRIFT
    assert social.family_of(social.GAON) == social.SUBSTITUTION_LEAVE
    assert social.family_of(social.SCOPE) == social.SCOPE_BOUNDARY
    assert social.INTENT_CLASS[social.SOFT_HEDGE] == "polite_hedge"
    print("taxonomy: seventeen states, five families, one vocabulary")


if __name__ == "__main__":
    main()
