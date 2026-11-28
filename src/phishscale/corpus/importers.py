import csv
import hashlib
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

SUBJECT_LINE = re.compile(r"^\s*Subject:\s*(.*?)\s*(?:\r?\n|$)")
KEYWORDS_LINE = re.compile(r"(?:\r?\n)+\s*Keywords:\s*(.*?)\s*$", re.DOTALL)


def _stable_id(prefix: str, text: str, index: int) -> str:
    return f"{prefix}-{index:05d}-{hashlib.sha1(text.encode('utf-8')).hexdigest()[:8]}"


def kaggle_kd10000(path: str | Path, split: str = "dev") -> Iterator[dict[str, Any]]:
    csv.field_size_limit(10**8)
    with open(path, newline="", encoding="utf-8") as handle:
        for index, row in enumerate(csv.DictReader(handle)):
            text = row["text"]
            subject = ""
            match = SUBJECT_LINE.match(text)
            if match:
                subject = match.group(1)
                text = text[match.end():]
            keywords = None
            kw = KEYWORDS_LINE.search(text)
            if kw:
                keywords = kw.group(1)
                text = text[: kw.start()]
            text = text.strip()
            label = "phish" if row["label"].strip() == "1" else "benign"
            lure = row.get("phishing_type") or None
            meta: dict[str, Any] = {
                "dataset": "kaggle:kuladeep19/phishing-and-legitimate-emails-dataset",
                "file": "phishing_legit_dataset_KD_10000.csv",
                "row": index,
                "severity": row.get("severity"),
                "dataset_confidence": float(row["confidence"]) if row.get("confidence") else None,
                "keywords": keywords,
                "artifacts_removed": [a for a, hit in (("subject_prefix", bool(match)), ("keywords_suffix", bool(kw))) if hit],
            }
            yield {
                "external_id": _stable_id("kd10k", row["text"], index),
                "label": label,
                "source": "public",
                "split": split,
                "lure_type": None if lure == "legitimate" else lure,
                "subject": subject,
                "body_text": text,
                "meta": meta,
            }


def jsonl(path: str | Path) -> Iterator[dict[str, Any]]:
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                yield json.loads(line)


IMPORTERS = {"jsonl": jsonl, "kaggle_kd10000": kaggle_kd10000}
