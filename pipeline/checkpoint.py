import hashlib
import json
from pathlib import Path

CHECKPOINT_DIR = Path("checkpoints")


def key(passport: dict) -> str:
    raw = json.dumps(passport, ensure_ascii=False, sort_keys=True)
    return hashlib.md5(raw.encode()).hexdigest()[:16]


def save(ckpt_key: str, step: str, data) -> None:
    CHECKPOINT_DIR.mkdir(exist_ok=True)
    (CHECKPOINT_DIR / f"{ckpt_key}_{step}.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


def load(ckpt_key: str, step: str):
    path = CHECKPOINT_DIR / f"{ckpt_key}_{step}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
