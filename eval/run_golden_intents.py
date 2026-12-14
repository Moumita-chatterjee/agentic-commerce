import json
from datetime import date
from pathlib import Path

from common.schemas import ShoppingIntent
from orchestrator.intent_parser import (
    IntentParseError,
    IntentRejected,
    NeedsClarification,
    parse_intent,
)

GOLDEN_FILE = Path(__file__).parent.parent / "tests" / "golden_intents.json"

FIELDS = ["items", "budget", "deadline", "priority", "missing_info"]


def run_case(text: str, today: date) -> tuple[str, ShoppingIntent | None, str]:
    """Run one request; return the outcome name, the intent (or None) and any details."""
    try:
        return "intent", parse_intent(text, today=today), ""
    except NeedsClarification as error:
        return "clarify", None, str(error.questions)
    except IntentRejected as error:
        return "reject", None, str(error.problems)
    except IntentParseError as error:
        return "error", None, str(error.__cause__)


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
    outcome_ok = 0          # examples with the right outcome
    scored = 0              # examples whose fields were compared
    for case in cases:
        today = date.fromisoformat(case["today"])
        want = case.get("outcome", "intent")
        outcome, intent, detail = run_case(case["text"], today)
        if outcome != want:
            print(f"{case['id']:<28} outcome ✗  (expected {want}, got {outcome})")
            if detail:
                print(f"    {detail}")
            continue
        outcome_ok += 1
        if outcome != "intent":
            print(f"{case['id']:<28} outcome ✓  ({outcome})")
            continue
        scored += 1
        expected = ShoppingIntent.model_validate(case["expected"])
        result = compare(expected, intent)
        marks = "  ".join(f"{field} {'✓' if ok else '✗'}" for field, ok in result.items())
        print(f"{case['id']:<28} {marks}")
        for field, ok in result.items():
            if not ok:
                print(f"    {field}: expected {getattr(expected, field)!r}, got {getattr(intent, field)!r}")
        for field, ok in result.items():
            if ok:
                totals[field] += 1

    print()
    print(f"{'outcome':<14} {outcome_ok}/{len(cases)}  ({outcome_ok / len(cases):.0%})")
    for field in FIELDS:
        print(f"{field:<14} {totals[field]}/{scored}  ({totals[field] / scored:.0%})")


if __name__ == "__main__":
    main()