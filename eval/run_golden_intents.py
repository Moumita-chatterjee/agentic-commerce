import json
from datetime import date
from pathlib import Path

from orchestrator.intent_parser import parse_intent

GOLDEN_FILE = Path(__file__).parent.parent / "tests" / "golden_intents.json"


def main():
    cases = json.loads(GOLDEN_FILE.read_text())
    for case in cases:
        today = date.fromisoformat(case["today"])
        intent = parse_intent(case["text"], today=today)
        print(case["id"])
        print("  expected:", case["expected"])
        print("  got:     ", intent.model_dump(mode="json", exclude={"deadline_phrase"}))


if __name__ == "__main__":
    main()