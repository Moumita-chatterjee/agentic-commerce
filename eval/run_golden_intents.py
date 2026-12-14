import json
from datetime import date
from pathlib import Path

from common.schemas import ShoppingIntent
from orchestrator.intent_parser import parse_intent

GOLDEN_FILE = Path(__file__).parent.parent / "tests" / "golden_intents.json"

FIELDS = ["items", "budget", "deadline", "priority", "missing_info"]


def compare(expected: ShoppingIntent, got: ShoppingIntent) -> dict[str, bool]:
    """For each field, True if the model's value matches the expected one."""
    result = {}
    for field in FIELDS:
        want = getattr(expected, field)
        have = getattr(got, field)
        if field == "missing_info":
            result[field] = bool(want) == bool(have)        # asked a question or not
        else:
            result[field] = want == have
    return result


def main():
    cases = json.loads(GOLDEN_FILE.read_text())
    totals = {field: 0 for field in FIELDS}
    for case in cases:
        today = date.fromisoformat(case["today"])
        intent = parse_intent(case["text"], today=today)
        expected = ShoppingIntent.model_validate(case["expected"])
        result = compare(expected, intent)
        marks = "  ".join(f"{field} {'✓' if ok else '✗'}" for field, ok in result.items())
        print(f"{case['id']:<28} {marks}")
        for field, ok in result.items():
            if ok:
                totals[field] += 1

    print()
    for field in FIELDS:
        print(f"{field:<14} {totals[field]}/{len(cases)}  ({totals[field] / len(cases):.0%})")


if __name__ == "__main__":
    main()