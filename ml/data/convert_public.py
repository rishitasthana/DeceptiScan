"""Convert the ec-darkpattern dataset (Apache-2.0) to DeceptiScan's text labels.

Source: https://github.com/yamanalab/ec-darkpattern (dataset/dataset.tsv)

Writes converted.jsonl (label is clear) and review.jsonl (a person must decide).
Run from the repository root: python ml/data/convert_public.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.pattern_evidence import find_evidence  # noqa: E402

DATA_DIR = ROOT / "ml" / "data" / "external" / "ec-darkpattern"
PATTERNS = ["fee_burial", "auto_renewal_trap", "urgency_language", "ambiguous_opt_out", "misleading_free"]
CLEAR = {"Urgency": "urgency_language", "Scarcity": "urgency_language", "Not Dark Pattern": "clean"}
# These categories mix several of our labels, so each line needs a decision.
UNCLEAR = {"Obstruction", "Sneaking", "Forced Action"}
# Misdirection (confirmshaming) is found by rules, and we have no social proof label.
MIN_CHARS = 20  # the app ignores shorter lines


def main() -> None:
    """Convert the dataset and print what happened to every row."""
    clear, review, seen, dropped = [], [], set(), Counter()
    with open(DATA_DIR / "dataset.tsv", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            text, category = " ".join(row["text"].split()), row["Pattern Category"]
            if category not in CLEAR and category not in UNCLEAR:
                dropped[f"no matching label: {category}"] += 1
                continue
            if len(text) < MIN_CHARS:
                dropped["too short"] += 1
                continue
            # "Only 5 left" and "Only 8 left" are the same example.
            key = re.sub(r"\d+", "0", text.lower())
            if key in seen:
                dropped["duplicate"] += 1
                continue
            seen.add(key)

            item = {"text": text, "source": "ec-darkpattern", "group": f"ec-{row['page_id']}"}
            hints = [label for label in PATTERNS if find_evidence(label, text)]
            if category in UNCLEAR or (category == "Not Dark Pattern" and hints):
                review.append({**item, "category": category, "hints": hints})
            else:
                clear.append({**item, "label": CLEAR[category]})

    for name, rows in (("converted", clear), ("review", review)):
        with open(DATA_DIR / f"{name}.jsonl", "w", encoding="utf-8") as handle:
            handle.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    print("converted:", dict(Counter(row["label"] for row in clear)))
    print("needs review:", dict(Counter(row["category"] for row in review)))
    print("dropped:", dict(dropped))


if __name__ == "__main__":
    main()
