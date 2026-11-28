"""How well search finds the guide passage that answers a question, and whether it can tell when none does.

The guides and questions are fixed files, so every run gives the same figures. Nothing here calls an AI or the network.
A "method" takes one guide and returns ``search(question, k) -> [(score, passage), ...]``, best first; the search is
limited to the destination's own guide, as the plan on screen says where the traveller is going.
"""
from __future__ import annotations

import json
import re
import statistics
import time
from pathlib import Path
from typing import Callable

from app.core import config
from app.integrations import wikivoyage
from app.rag import embeddings, guide_chunks, search
from app.rag.vector_store import KnowledgeBase

FOLDER = config.PROJECT_ROOT / "backend" / "evals" / "retrieval"
TOP = 5


def _planner_text_and_ranking(page: dict):
    """What the planner uses today to pick tips: its own cut of the page and its TF-IDF ranking."""
    knowledge = KnowledgeBase()
    for n, text in enumerate(wikivoyage.chunk(page["text"])):
        knowledge.add(text, id=f"{page['title']}~{n + 1}", section="")
    return lambda question, k: [(hit["score"], hit) for hit in knowledge.query(question, k=k)]


def _whole_guide_tfidf(page: dict):
    knowledge = KnowledgeBase()
    for p in guide_chunks.passages(page):
        knowledge.add(search.searchable(p), passage=p)
    return lambda question, k: [(hit["score"], hit["passage"]) for hit in knowledge.query(question, k=k)]


def _whole_guide_bm25(page: dict):
    return search.WordIndex(guide_chunks.passages(page)).search


METHODS = {
    "today": ("The planner's text cut and ranking (TF-IDF)", _planner_text_and_ranking),
    "tfidf": ("Whole guide in sections, same ranking (TF-IDF)", _whole_guide_tfidf),
    "bm25": ("Whole guide in sections, BM25 word matching", _whole_guide_bm25),
}


def meaning_methods(embedder: "embeddings.Embedder") -> dict:
    """The two methods that need the local model. Both see the same passages as the word methods."""
    def index(kind):
        return lambda page: kind(guide_chunks.passages(page), embedder).search

    return {"meaning": ("Whole guide in sections, search by meaning (local model)", index(embeddings.MeaningIndex)),
            "both": ("Whole guide in sections, BM25 and meaning combined", index(embeddings.CombinedIndex))}


def checked_methods(folder: Path = FOLDER) -> list[str]:
    """The methods whose first results have been read for answers that were not marked yet."""
    return json.loads((folder / "questions.json").read_text(encoding="utf-8"))["checked_for_unmarked_answers"]


def load(folder: Path = FOLDER) -> tuple[dict, list[dict]]:
    """(page name -> page, the questions)."""
    guides = json.loads((folder / "guides.json").read_text(encoding="utf-8"))
    questions = json.loads((folder / "questions.json").read_text(encoding="utf-8"))["questions"]
    return {p["asked_for"]: p for p in guides["pages"]}, questions


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def answers(passage_text: str, evidence: list[str]) -> bool:
    found = plain(passage_text)
    return any(plain(e) in found for e in evidence)


def run_method(build, pages: dict, questions: list[dict]) -> list[dict]:
    """One row per question: the best score, and the place (1 = first) of the first passage that answers it."""
    indexes: dict = {}
    rows = []
    for q in questions:
        if q["page"] not in indexes:
            indexes[q["page"]] = build(pages[q["page"]])
        hits = indexes[q["page"]](q["question"], TOP)
        rank = next((n for n, (_, p) in enumerate(hits, 1) if answers(p["text"], q["evidence"])), None)
        rows.append({"id": q["id"], "split": q["split"], "answerable": bool(q["evidence"]), "rank": rank,
                     "score": hits[0][0] if hits else 0.0, "found": [p["id"] for _, p in hits]})
    return rows


def finding(rows: list[dict]) -> dict:
    """Questions with an answer: how often it is first, in the first three, in the first five."""
    mine = [r for r in rows if r["answerable"]]
    return {"questions": len(mine), **{f"top{k}": sum(bool(r["rank"] and r["rank"] <= k) for r in mine)
                                       for k in (1, 3, 5)},
            "mrr": round(sum(1 / r["rank"] for r in mine if r["rank"]) / len(mine), 3) if mine else None}


def telling_apart(rows: list[dict]) -> float | None:
    """The chance that a question with an answer gets a higher best score than one without (0.5 = no better than
    guessing, 1.0 = always)."""
    yes = [r["score"] for r in rows if r["answerable"]]
    no = [r["score"] for r in rows if not r["answerable"]]
    if not yes or not no:
        return None
    return round(sum((a > b) + 0.5 * (a == b) for a in yes for b in no) / (len(yes) * len(no)), 3)


def choose_cutoff(rows: list[dict]) -> float:
    """The best score below which to say "not enough information", from these rows only: the cut with the highest
    average of (answerable questions kept) and (unanswerable questions refused); the lowest such cut on a tie."""
    scores = sorted({r["score"] for r in rows})
    cuts = [0.0, *[(a + b) / 2 for a, b in zip(scores, scores[1:])]]

    def value(cut: float) -> float:
        yes = [r["score"] >= cut for r in rows if r["answerable"]]
        no = [r["score"] < cut for r in rows if not r["answerable"]]
        return (sum(yes) / len(yes) + sum(no) / len(no)) / 2

    return max(cuts, key=lambda cut: (value(cut), -cut))


def refusing(rows: list[dict], cutoff: float) -> dict:
    yes = [r for r in rows if r["answerable"]]
    no = [r for r in rows if not r["answerable"]]
    return {"without_answer": len(no), "rightly_refused": sum(r["score"] < cutoff for r in no),
            "with_answer": len(yes), "wrongly_refused": sum(r["score"] < cutoff for r in yes)}


def evaluate(names: list[str] | None = None, folder: Path = FOLDER, extra: dict | None = None) -> dict:
    """``extra``: more methods, such as ``meaning_methods(embedder)``."""
    pages, questions = load(folder)
    methods = {**METHODS, **(extra or {})}
    checked = checked_methods(folder)
    out = {}
    for name in names or list(methods):
        label, build = methods[name]
        rows = run_method(build, pages, questions)
        tune = [r for r in rows if r["split"] == "tune"]
        test = [r for r in rows if r["split"] == "test"]
        cutoff = choose_cutoff(tune)
        out[name] = {"label": label, "checked": name in checked, "all": finding(rows), "test": finding(test),
                     "telling_apart": telling_apart(rows), "cutoff": round(cutoff, 4),
                     "refusing_on_test": refusing(test, cutoff), "rows": rows}
    return out


def against(results: dict, base: str, other: str, within: int = 3) -> dict:
    """The questions one method finds in the first ``within`` results and the other does not. The totals alone hide
    this, and with few questions it shows how thin a difference is."""
    def found(name):
        return {r["id"] for r in results[name]["rows"] if r["answerable"] and r["rank"] and r["rank"] <= within}

    mine, theirs = found(other), found(base)
    return {"only_other": sorted(mine - theirs), "only_base": sorted(theirs - mine)}


def speed(methods: dict, pages: dict, questions: list[dict], clock: Callable = time.perf_counter) -> dict:
    """Middle time to answer one question, in milliseconds, for each method. Preparing the guides is not counted."""
    out = {}
    for name, (_, build) in methods.items():
        indexes = {page: build(pages[page]) for page in dict.fromkeys(q["page"] for q in questions)}
        times = []
        for q in questions:
            started = clock()
            indexes[q["page"]](q["question"], TOP)
            times.append(clock() - started)
        out[name] = round(1000 * statistics.median(times), 2)
    return out


def _share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({part / whole:.0%})" if whole else "no data"


def _model_text(model: dict, results: dict) -> list[str]:
    lines = ["", "## The local model", "",
             f"- Model: {model['model']}, run by " + ", ".join(f"{k} {v}" for k, v in model["versions"].items()) + ".",
             f"- Size on disk of the downloaded model folder: {model['bytes'] / 1_000_000:.0f} MB (the packages "
             "take more).",
             f"- Loading the model: {model['load_seconds']:.1f} s (the first time includes the download).",
             f"- Preparing all {model['passages']} passages: {model['prepare_seconds']:.1f} s.",
             "- Middle time to answer one question:",
             *[f"  - {results[name]['label']}: {ms} ms" for name, ms in model["question_ms"].items()],
             "- These times are from this computer and change from run to run.",
             f"- Settings, fixed before the first result: only this model was tried; \"{embeddings.QUESTION_PREFIX.strip()}\" "
             "(the model authors' suggestion) goes in front of questions only; same passages as BM25; combined "
             f"search is reciprocal rank fusion with {embeddings.FUSION_K}, and its \"not enough information\" score is "
             "the meaning similarity of its first passage."]
    return lines


def text(results: dict, model: dict | None = None) -> str:
    first = next(iter(results.values()))
    lines = ["# Search over travel guides", "",
             f"{first['all']['questions']} questions with a known answer and "
             f"{sum(not r['answerable'] for r in first['rows'])} that the guide cannot answer, on fixed copies of "
             "10 Wikivoyage guides (CC BY-SA 4.0). Search stays inside the destination's own guide.",
             "A few dozen questions written by reading the guides: one question is about 2 points, so small "
             "differences mean little.", "", "## Finding the passage that answers", "",
             "| Method | First result | In the first 3 | In the first 5 | Mean reciprocal rank |",
             "|---|---|---|---|---|"]
    for r in results.values():
        a = r["all"]
        lines.append(f"| {r['label']} | {_share(a['top1'], a['questions'])} | {_share(a['top3'], a['questions'])} | "
                     f"{_share(a['top5'], a['questions'])} | {a['mrr']} |")
    if "bm25" in results:
        lines += ["", "## Question by question against BM25 (answer in the first 3)", "",
                  "| Method | Finds, where BM25 does not | Misses, where BM25 finds |", "|---|---|---|"]
        for name, r in results.items():
            if name != "bm25":
                pair = against(results, "bm25", name)
                lines.append(f"| {r['label']} | {len(pair['only_other'])} | {len(pair['only_base'])} |")
    unchecked = [r["label"] for r in results.values() if not r["checked"]]
    if unchecked:
        lines += ["", "**Not final.** The first results of these methods have not yet been read for correct passages "
                      "that are not marked, so their figures can be too low: " + "; ".join(unchecked) + "."]
    lines += ["", "## Saying \"not enough information\"", "",
              "The rule: refuse when the best score is under a cut-off. The cut-off is set on one half of the "
              "questions and measured on the other half.", "",
              "| Method | Tells the two kinds apart (0.5 = guessing, 1 = always) | Unanswerable rightly refused | "
              "Answerable wrongly refused |", "|---|---|---|---|"]
    for r in results.values():
        t = r["refusing_on_test"]
        lines.append(f"| {r['label']} | {r['telling_apart']} | "
                     f"{_share(t['rightly_refused'], t['without_answer'])} | "
                     f"{_share(t['wrongly_refused'], t['with_answer'])} |")
    if model:
        lines += _model_text(model, results)
    lines += ["", "Finding a passage is not the same as answering well: no answer is written or checked here."]
    return "\n".join(lines)
