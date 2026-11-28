"""Measure search over the saved travel guides. Offline apart from one model download; never calls an AI service.

    python evals/run_retrieval_eval.py              # the word-matching methods; same figures every run
    python evals/run_retrieval_eval.py --meaning    # also search by meaning and both combined (needs fastembed)
    python evals/run_retrieval_eval.py --misses     # also list the questions each method misses in its first 3

Run it from the backend folder. The report is saved in .runtime/evals/retrieval/. For --meaning, see
evals/retrieval/README.md: the package goes into its own environment.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.evaluation import results, retrieval  # noqa: E402
from app.rag import embeddings, guide_chunks, search  # noqa: E402

SETUP = r"""
Set it up once, from the project folder (PowerShell):
    python -m venv .runtime\search-env
    .runtime\search-env\Scripts\python.exe -m pip install -r backend\requirements-search.txt
Then, from the backend folder:
    ..\.runtime\search-env\Scripts\python.exe evals\run_retrieval_eval.py --meaning"""


def prepare_model() -> tuple[embeddings.Embedder, dict]:
    """The loaded model with every passage worked out, and what that took."""
    print("Loading the model (the first time downloads it) ...", flush=True)
    started = time.perf_counter()
    embedder = embeddings.load()
    loaded = time.perf_counter()
    pages, _ = retrieval.load()
    texts = [search.searchable(p) for page in pages.values() for p in guide_chunks.passages(page)]
    print(f"Preparing {len(texts)} passages ...", flush=True)
    embedder.passages(texts)
    prepared = time.perf_counter()
    return embedder, {"model": embeddings.MODEL, "versions": embeddings.versions(),
                      "bytes": embeddings.folder_size(embeddings.model_folder()), "passages": len(texts),
                      "load_seconds": round(loaded - started, 2), "prepare_seconds": round(prepared - loaded, 2)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--meaning", action="store_true", help="also measure search by meaning (local model)")
    ap.add_argument("--misses", action="store_true", help="list questions not found in the first 3 results")
    args = ap.parse_args(argv)
    extra, model = None, None
    if args.meaning:
        try:
            embedder, model = prepare_model()
        except embeddings.Unavailable as error:
            print(f"{error}\n{SETUP}")
            return 1
        extra = retrieval.meaning_methods(embedder)
    found = retrieval.evaluate(extra=extra)
    if model:
        pages, questions = retrieval.load()
        model["question_ms"] = retrieval.speed({**retrieval.METHODS, **extra}, pages, questions)
    report = retrieval.text(found, model)
    print(report)
    if args.misses:
        for name, r in found.items():
            missed = [x["id"] for x in r["rows"] if x["answerable"] and not (x["rank"] and x["rank"] <= 3)]
            print(f"\n{name}: not in the first 3 ({len(missed)}): {', '.join(missed)}")
    folder = results.folder() / "retrieval"
    folder.mkdir(parents=True, exist_ok=True)
    suffix = "-meaning" if model else ""                # a words-only run does not overwrite the model's results
    (folder / f"report{suffix}.md").write_text(report + "\n", encoding="utf-8")
    (folder / f"results{suffix}.json").write_text(
        json.dumps({"results": found, "model": model}, indent=1), encoding="utf-8")
    print(f"\nSaved in {folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
