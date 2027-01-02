"""Turn collected pages into text lines ready for labelling, and count the crops.

Lines are split the way the app splits them. "hints" are labels whose wording
appears in the line. They only help find examples and are not labels.
Run from the repository root: python ml/data/build_candidates.py
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.nlp_service import _split_sentences  # noqa: E402
from app.services.pattern_evidence import find_evidence  # noqa: E402

PAGES_DIR = ROOT / "ml" / "data" / "external" / "pages"
PATTERNS = ["fee_burial", "auto_renewal_trap", "urgency_language", "ambiguous_opt_out", "misleading_free"]


def main() -> None:
    """Write candidates.jsonl and print the counts."""
    rows, seen, crops, sites = [], set(), Counter(), set()
    for record in sorted(PAGES_DIR.glob("*/page.json")):
        page = json.loads(record.read_text(encoding="utf-8"))
        sites.add(page["site"])
        crops.update(shot["kind"] for shot in page["shots"])
        crops["checkboxes, ticked"] += sum(
            item.get("checked", False) for shot in page["shots"] for item in shot["items"]
        )
        for text in _split_sentences(page["text"]):
            text = " ".join(text.split())
            key = re.sub(r"\d+", "0", text.lower())
            if len(text) < 20 or key in seen:
                continue
            seen.add(key)
            hints = [label for label in PATTERNS if find_evidence(label, text)]
            rows.append({"text": text, "hints": hints, "source": page["url"], "group": page["site"]})
    with open(PAGES_DIR / "candidates.jsonl", "w", encoding="utf-8") as handle:
        handle.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    print("sites:", len(sites))
    print("lines:", len(rows), "hints:", dict(Counter(hint for row in rows for hint in row["hints"] or ["none"])))
    print("crops:", dict(crops))


if __name__ == "__main__":
    main()
