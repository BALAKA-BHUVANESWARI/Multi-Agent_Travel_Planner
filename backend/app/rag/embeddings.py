"""Search by meaning, with a small model that runs on this computer (the optional ``fastembed`` package).

The planner does not need any of this. The package is installed on its own (``requirements-search.txt``) and
downloads the model file once; the passages and the questions are then turned into numbers on this computer.

All settings are the usual published ones and were fixed before the first result.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Callable

from app.core import config
from app.rag.search import WordIndex, searchable

MODEL = "BAAI/bge-small-en-v1.5"
# The model's authors suggest this in front of a short question that searches longer passages. Passages get nothing.
QUESTION_PREFIX = "Represent this sentence for searching relevant passages: "
FUSION_K = 60                   # the usual constant of "reciprocal rank fusion"
PACKAGES = ("fastembed", "onnxruntime", "numpy", "tokenizers")


class Unavailable(RuntimeError):
    """The package or the model cannot be used here; the message says why."""


def model_folder() -> Path:
    """Where the downloaded model is kept (without this, the package would use a temporary folder)."""
    return Path(config.runtime_path(None, "models"))


def _fastembed(folder: Path):
    from fastembed import TextEmbedding
    return TextEmbedding(model_name=MODEL, cache_dir=str(folder))


def unit(vector) -> list[float]:
    """The same direction with length 1, so that a dot product is the cosine similarity."""
    values = [float(v) for v in vector]
    length = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / length for v in values]


class Embedder:
    """``model`` has ``embed(list of texts)`` giving one vector per text. A passage is only worked out once."""

    def __init__(self, model) -> None:
        self.model = model
        self._passages: dict[str, list[float]] = {}

    def passages(self, texts: list[str]) -> list[list[float]]:
        new = [t for t in dict.fromkeys(texts) if t not in self._passages]
        if new:
            for text, vector in zip(new, self.model.embed(new), strict=True):
                self._passages[text] = unit(vector)
        return [self._passages[t] for t in texts]

    def question(self, text: str) -> list[float]:
        return unit(next(iter(self.model.embed([QUESTION_PREFIX + text]))))


def load(folder: Path | None = None, make: Callable = _fastembed) -> Embedder:
    folder = folder or model_folder()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        model = make(folder)
    except ImportError as error:
        raise Unavailable(f"The fastembed package cannot be used by this Python ({error}).") from error
    except Exception as error:                          # noqa: BLE001 - download, disk or model file problems
        raise Unavailable(f"The model {MODEL} could not be loaded: {type(error).__name__}: {error}") from error
    return Embedder(model)


class MeaningIndex:
    """Passages whose meaning is closest to the question. Unlike word matching it always returns something, so a
    low score is the only sign that nothing fits."""

    def __init__(self, passages: list[dict], embedder: Embedder) -> None:
        self.passages = passages
        self.embedder = embedder
        self.vectors = embedder.passages([searchable(p) for p in passages])

    def search(self, query: str, k: int = 5) -> list[tuple[float, dict]]:
        """(cosine similarity, passage), closest first."""
        if not self.passages:
            return []
        asked = self.embedder.question(query)
        scored = [(sum(a * b for a, b in zip(asked, vector)), n) for n, vector in enumerate(self.vectors)]
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [(round(score, 4), self.passages[n]) for score, n in scored[:k]]


class CombinedIndex:
    """Word matching and meaning together, by reciprocal rank fusion: each list gives a passage 1 / (60 + its place),
    and the sums are sorted. Places are used because the two kinds of score cannot be added.

    The score returned with a passage is its meaning similarity, not the fused sum: the sum depends only on places,
    so it cannot say whether anything fits. The scores are therefore not always in falling order."""

    def __init__(self, passages: list[dict], embedder: Embedder) -> None:
        self.size = len(passages)
        self.words = WordIndex(passages)
        self.meaning = MeaningIndex(passages, embedder)

    def search(self, query: str, k: int = 5) -> list[tuple[float, dict]]:
        by_meaning = self.meaning.search(query, self.size)
        points: dict[str, float] = {}
        for ranking in (by_meaning, self.words.search(query, self.size)):
            for place, (_, passage) in enumerate(ranking, 1):
                points[passage["id"]] = points.get(passage["id"], 0.0) + 1 / (FUSION_K + place)
        # sorted() keeps the order by meaning when two sums are equal
        order = sorted(by_meaning, key=lambda hit: -points[hit[1]["id"]])
        return order[:k]


def versions() -> dict:
    from importlib import metadata
    out = {}
    for name in PACKAGES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "not installed"
    return out


def folder_size(folder: Path) -> int:
    """Bytes of the files in the folder. Links are not followed, so a linked file is not counted twice."""
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file() and not f.is_symlink())
