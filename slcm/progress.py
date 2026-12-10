"""Per-topic quiz & viva performance tracking -> weak-topic detection."""
from __future__ import annotations

import json
from pathlib import Path
from . import config


class Progress:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or config.PROGRESS_FILE)
        self.data: dict[str, dict] = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text())
            except (json.JSONDecodeError, OSError):
                self.data = {}

    def record(self, topic: str, correct: bool):
        topics = self.data.setdefault("_topics", {})
        # Backward compatibility if flat structure exists
        if topic in self.data and "_topics" not in self.data:
            topics = self.data
        d = topics.setdefault(topic or "General", {"attempts": 0, "correct": 0})
        d["attempts"] += 1
        d["correct"] += int(correct)
        self._save()

    def record_viva(self, topic: str, score: int):
        self.record(topic, score >= 6)
        viva = self.data.setdefault("_viva", {"sum": 0, "count": 0})
        viva["sum"] += int(score)
        viva["count"] += 1
        self._save()

    def _topic_map(self) -> dict[str, dict]:
        if "_topics" in self.data:
            return self.data["_topics"]
        return {k: v for k, v in self.data.items() if not k.startswith("_") and isinstance(v, dict)}

    def weak_topics(self, threshold: float = 0.6, min_attempts: int = 2) -> list[str]:
        rows = [(t, d["correct"] / d["attempts"]) for t, d in self._topic_map().items() if d.get("attempts", 0) >= min_attempts]
        return [t for t, a in sorted(rows, key=lambda x: x[1]) if a < threshold]

    def viva_avg(self) -> float | None:
        v = self.data.get("_viva")
        if v and v.get("count"):
            return round(v["sum"] / v["count"], 1)
        return None

    def summary(self) -> list[dict]:
        return sorted(
            (
                {"topic": t, "attempts": d["attempts"], "accuracy": round(d["correct"] / d["attempts"], 2)}
                for t, d in self._topic_map().items()
                if d.get("attempts")
            ),
            key=lambda r: r["accuracy"],
        )

    def reset(self):
        self.data = {}
        self._save()

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=2))
        except OSError:
            pass
