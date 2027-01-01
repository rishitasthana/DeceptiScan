"""Train and check the text classifier on the labelled lines.

First each line is scored by a model that never saw its site (cross-validation).
Then the final model is trained on every training line.
The test set is not touched here. Run from the ml folder:
    python nlp/train.py --dry-run
    python nlp/train.py --epochs 4
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

# Transformers would otherwise download and run extra code from the Hugging Face site.
os.environ.setdefault("USE_HUB_KERNELS", "NO")

import numpy as np
import torch
from sklearn.metrics import precision_recall_fscore_support
from sklearn.model_selection import GroupKFold
from torch.utils.data import DataLoader
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR))
from nlp.labels import NLP_ID2LABEL, NLP_LABEL2ID, NLP_LABELS  # noqa: E402

MODEL_NAME = "nlpaueb/legal-bert-base-uncased"
TRAIN_FILE = ML_DIR / "data/external/text_split/train.jsonl"
OUTPUT_DIR = ML_DIR / "weights/nlp_candidate"  # not the folder the backend loads
MAX_LENGTH = 192
THRESHOLD = 0.5
CLEAN = NLP_LABEL2ID["clean"]
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"


def load_rows(path: Path) -> list[dict]:
    """Read labelled lines and turn label names into 0/1 vectors."""
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for row in rows:
        row["target"] = [float(label in row["labels"]) for label in NLP_LABELS]
    return rows


def batches(rows: list[dict], tokenizer, batch_size: int, shuffle: bool) -> DataLoader:
    """Group rows into padded batches."""

    def collate(part: list[dict]) -> dict:
        batch = tokenizer([r["text"] for r in part], padding=True, truncation=True, max_length=MAX_LENGTH, return_tensors="pt")
        batch["labels"] = torch.tensor([r["target"] for r in part])
        return batch

    return DataLoader(rows, batch_size=batch_size, shuffle=shuffle, collate_fn=collate)


def fit(rows: list[dict], tokenizer, args: argparse.Namespace):
    """Fine-tune one model. Rare labels count for more in the loss."""
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.base_model,
        num_labels=len(NLP_LABELS),
        problem_type="multi_label_classification",
        id2label=NLP_ID2LABEL,
        label2id=NLP_LABEL2ID,
    ).to(DEVICE)
    # Start the last layer afresh, also when the base is an earlier classifier.
    torch.nn.init.normal_(model.classifier.weight, std=0.02)
    torch.nn.init.zeros_(model.classifier.bias)

    positives = np.array([r["target"] for r in rows]).sum(axis=0)
    weights = np.sqrt((len(rows) - positives) / np.maximum(positives, 1)).clip(1, 10)
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=torch.tensor(weights, dtype=torch.float32, device=DEVICE))

    loader = batches(rows, tokenizer, args.batch_size, shuffle=True)
    steps = 2 if args.dry_run else len(loader) * args.epochs
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=0.01)
    schedule = get_linear_schedule_with_warmup(optimizer, steps // 10, steps)
    scaler = torch.amp.GradScaler(DEVICE, enabled=DEVICE == "cuda")
    model.train()
    done = 0
    while done < steps:
        for batch in loader:
            batch = batch.to(DEVICE)
            labels = batch.pop("labels")
            with torch.autocast(DEVICE, dtype=torch.float16, enabled=DEVICE == "cuda"):
                logits = model(**batch).logits
            loss = loss_fn(logits.float(), labels)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            optimizer.zero_grad()
            schedule.step()
            done += 1
            if done >= steps:
                break
    return model


@torch.no_grad()
def predict(model, rows: list[dict], tokenizer, batch_size: int = 32) -> np.ndarray:
    """Return one score per label for every row."""
    model.eval()
    scores = [
        torch.sigmoid(model(**{k: v.to(DEVICE) for k, v in batch.items() if k != "labels"}).logits.float()).cpu().numpy()
        for batch in batches(rows, tokenizer, batch_size, shuffle=False)
    ]
    return np.concatenate(scores)


def report(rows: list[dict], scores: np.ndarray) -> dict:
    """Print and return precision, recall and F1 per label, and false flags on clean lines."""
    truth = np.array([r["target"] for r in rows]).astype(int)
    guess = (scores >= THRESHOLD).astype(int)
    precision, recall, f1, count = precision_recall_fscore_support(truth, guess, average=None, zero_division=0)
    clean = truth[:, CLEAN] == 1
    false_flags = float(np.delete(guess[clean], CLEAN, axis=1).any(axis=1).mean() * 100)
    result = {
        "labels": {
            name: {"precision": round(float(p), 3), "recall": round(float(r), 3), "f1": round(float(f), 3), "lines": int(n)}
            for name, p, r, f, n in zip(NLP_LABELS, precision, recall, f1, count)
        },
        "macro_f1": round(float(f1.mean()), 3),
        "false_flags_per_100_clean": round(false_flags, 1),
    }
    print(f"{'label':<20}{'precision':>10}{'recall':>8}{'F1':>7}{'lines':>7}")
    for name, m in result["labels"].items():
        print(f"{name:<20}{m['precision']:>10.2f}{m['recall']:>8.2f}{m['f1']:>7.2f}{m['lines']:>7}")
    print(f"average F1 {result['macro_f1']:.2f}, false flags per 100 clean lines {false_flags:.1f}", flush=True)
    return result


def main() -> None:
    """Cross-validate, then train and save the final model."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-model", default=MODEL_NAME, help="model name or local folder to start from")
    parser.add_argument("--train-file", type=Path, default=TRAIN_FILE)
    parser.add_argument("--extra-file", type=Path, help="more lines to train on; they are never scored")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--learning-rate", type=float, default=3e-5)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--dry-run", action="store_true", help="two steps per model, nothing saved")
    args = parser.parse_args()

    rows = load_rows(args.train_file)
    extra = load_rows(args.extra_file) if args.extra_file else []
    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    print(f"{len(rows)} lines and {len(extra)} extra, {len({r['group'] for r in rows})} sites, on {DEVICE}, from {args.base_model}", flush=True)

    scores = np.zeros((len(rows), len(NLP_LABELS)))
    splitter = GroupKFold(n_splits=args.folds, shuffle=True, random_state=args.seed)
    for fold, (train_ids, held_ids) in enumerate(splitter.split(rows, groups=[r["group"] for r in rows]), 1):
        start = time.time()
        held_sites = {rows[i]["group"] for i in held_ids}
        more = [row for row in extra if row["group"] not in held_sites]
        model = fit([rows[i] for i in train_ids] + more, tokenizer, args)
        scores[held_ids] = predict(model, [rows[i] for i in held_ids], tokenizer)
        del model
        torch.cuda.empty_cache()
        print(f"fold {fold} of {args.folds} done in {time.time() - start:.0f} s", flush=True)
    result = report(rows, scores)
    if args.dry_run:
        return

    model = fit(rows + extra, tokenizer, args)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.output_dir)
    tokenizer.save_pretrained(args.output_dir)
    settings = {k: str(v) for k, v in vars(args).items()}
    (args.output_dir / "cross_validation.json").write_text(json.dumps({"settings": settings, **result}, indent=2), encoding="utf-8")
    with open(args.output_dir / "cross_validation_scores.jsonl", "w", encoding="utf-8") as f:
        for row, score in zip(rows, scores):
            f.write(json.dumps({"text": row["text"], "labels": row["labels"], "scores": [round(float(s), 3) for s in score]}, ensure_ascii=False) + "\n")
    print(f"saved to {args.output_dir}")


if __name__ == "__main__":
    main()
