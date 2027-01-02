"""Split the drafted text lines into training and test sets by whole site.

A person must check the test labels before they are used.
Run from the repository root: python ml/data/split_text.py
"""

from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "external"
SOURCES = ["pages/draft_labels.jsonl", "ec-darkpattern/review_labels.jsonl", "ec-darkpattern/converted.jsonl"]
# Lines wanted in the test set, at most about a third of what we have.
WANTED = {"auto_renewal_trap": 40, "fee_burial": 32, "ambiguous_opt_out": 20, "misleading_free": 18, "urgency_language": 45}
CLEAN_WANTED = 150
ALWAYS_TEST = {"bajajfinserv.in"}  # the page where the old model flagged harmless lines


def load() -> list[dict]:
    """Read every drafted line, with its labels in one shape."""
    rows = []
    for name in SOURCES:
        for line in (DATA_DIR / name).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            row["labels"] = row.get("labels") or [row["label"]]
            rows.append({key: row[key] for key in ("text", "source", "group", "labels")})
    return rows


def choose_sites(rows: list[dict]) -> set[str]:
    """Pick sites at random until each label has enough lines."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        counts[row["group"]].update(row["labels"])
    chosen = set(ALWAYS_TEST)
    have = sum((counts[site] for site in chosen), Counter())
    sites = sorted(counts)
    random.Random(7).shuffle(sites)
    for label in sorted(WANTED, key=WANTED.get):
        for site in sites:
            if have[label] >= WANTED[label]:
                break
            # Skip a site that would take far more than any label needs.
            too_many = any(have[k] + n > WANTED[k] * 1.3 for k, n in counts[site].items() if k in WANTED)
            if site not in chosen and counts[site][label] and not too_many:
                chosen.add(site)
                have += counts[site]
    return chosen


def main() -> None:
    """Write train.jsonl and test_unchecked.jsonl and print the counts."""
    rows = load()
    chosen = choose_sites(rows)
    test = [row for row in rows if row["group"] in chosen]
    clean = [row for row in test if row["labels"] == ["clean"]]
    random.Random(7).shuffle(clean)
    test = [row for row in test if row["labels"] != ["clean"]] + clean[:CLEAN_WANTED]
    seen = {row["text"].lower() for row in test}
    train = [row for row in rows if row["group"] not in chosen and row["text"].lower() not in seen]
    out = DATA_DIR / "text_split"
    out.mkdir(exist_ok=True)
    for name, part in (("train", train), ("test_unchecked", test)):
        (out / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in part), encoding="utf-8")
        print(name, len(part), "lines,", len({r["group"] for r in part}), "sites,", dict(Counter(k for r in part for k in r["labels"])))


if __name__ == "__main__":
    main()
