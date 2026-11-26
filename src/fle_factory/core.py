from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSIONS = json.loads((ROOT / "config/versions.json").read_text())
RAW = {"iron-ore", "copper-ore", "coal", "stone", "water", "crude-oil"}
SCALES = (1.25, 1.5, 2.0)


class PipelineError(RuntimeError):
    pass


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fingerprint(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


@dataclass(frozen=True)
class Task:
    task_id: str
    product: str
    quota: int
    window_seconds: int = 60

    @property
    def rate(self):
        return self.quota / self.window_seconds

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class Box:
    left: float
    top: float
    right: float
    bottom: float

    @property
    def width(self):
        return max(self.right - self.left, 1)

    @property
    def height(self):
        return max(self.bottom - self.top, 1)

    @property
    def center(self):
        return {"x": (self.left + self.right) / 2, "y": (self.top + self.bottom) / 2}

    def to_dict(self):
        return asdict(self)
