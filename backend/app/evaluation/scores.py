"""Saved test results behind the dashboard's scorecard. It only reads files that a test run wrote; it never runs a
test, and a file that is missing gives None, never a made-up or zero score.

* guide search (Recall@K, MRR): ``python evals/run_retrieval_eval.py``
* answer faithfulness: ``python evals/run_live_evals.py`` (AI judge) and ``python evals/run_answer_eval.py``
* preference matching in tests: ``python -m evaluation.run_evaluation`` and ``python evals/run_evals.py --judge``
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from app.core import config
from app.evaluation import results
from app.observability import reports

SEARCH_FILES = ("results-meaning.json", "results.json")
SEARCH_ORDER = ("bm25", "meaning", "both", "tfidf", "today")
# (part of the case-by-case evaluation, measured value, what it means)
PREFERENCE_MEASURES = (
    ("activity", "preference_match_share", "Planned activities that match a requested interest"),
    ("destination", "preference_match_share", "Suggested destinations that match a requested interest"),
    ("group", "members_served_share", "Group members whose interests are served"),
)


def _read(path: Path) -> tuple[dict | None, str | None]:
    """(contents, when the file was last changed)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        changed = datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds")
    except (OSError, ValueError):
        return None, None
    return (data, changed) if isinstance(data, dict) else (None, None)


def search_in_use() -> str:
    """The guide search method the chat is set to use."""
    return "meaning" if os.environ.get("GUIDE_SEARCH", "").strip().lower() == "meaning" else "bm25"


def guide_search(folder: Path | None = None) -> dict | None:
    """Recall@K and MRR for each search method. A newer saved file wins for a method both files hold."""
    folder = folder or results.folder() / "retrieval"
    saved = [(data, changed) for data, changed in (_read(folder / name) for name in SEARCH_FILES) if data]
    methods: dict = {}
    for data, changed in sorted(saved, key=lambda pair: pair[1], reverse=True):
        for name, r in (data.get("results") or {}).items():
            found, rows = r.get("all") or {}, r.get("rows") or []
            total = found.get("questions")
            if name in methods or not total:
                continue
            refusing = r.get("refusing_on_test") or {}
            methods[name] = {
                "method": name, "label": r.get("label", name), "questions": total, "saved": changed,
                "marked_final": bool(r.get("checked")), "mrr": found.get("mrr"),
                **{f"hit{k}": found.get(f"top{k}") for k in (1, 3, 5)},
                **{f"recall{k}": round(found[f"top{k}"] / total, 4) if f"top{k}" in found else None
                   for k in (1, 3, 5)},
                "unanswerable": sum(not row.get("answerable") for row in rows),
                "refusing": refusing or None,
            }
    if not methods:
        return None
    ordered = [methods[n] for n in SEARCH_ORDER if n in methods]
    return {"methods": ordered + [m for n, m in methods.items() if n not in SEARCH_ORDER], "in_use": search_in_use()}


def judged_answers(runs: list | None = None) -> dict | None:
    """Faithfulness of AI summaries and chat answers in the newest finished live test that the AI judge read."""
    runs = results.runs("live") if runs is None else runs
    for run in runs:
        if not run.get("finished"):
            continue
        rows, itself = [], 0
        for provider, info in (run.get("providers") or {}).items():
            for job in ("summary", "chat"):
                group = (info.get("groups") or {}).get(job) or {}
                judged = group.get("judged") or 0
                if judged:
                    flagged = group.get("judge_flagged") or 0
                    itself += group.get("judged_by_itself") or 0
                    rows.append({"provider": provider, "job": job, "judged": judged, "flagged": flagged,
                                 "faithful": judged - flagged})
        if rows:
            judged, faithful = sum(r["judged"] for r in rows), sum(r["faithful"] for r in rows)
            return {"run": run.get("id"), "started": run.get("started"), "version": run.get("version"),
                    "judged": judged, "faithful": faithful, "share": round(faithful / judged, 4),
                    "judged_by_itself": itself, "rows": rows}
    return None


def _run_time(run_id) -> str | None:
    """A test run's id starts with the local time it began."""
    try:
        return datetime.strptime(str(run_id)[:15], "%Y%m%d-%H%M%S").astimezone().isoformat(timespec="seconds")
    except ValueError:
        return None


def guide_answers(folder: Path | None = None) -> dict | None:
    """The newest finished guide-answer test in which every question got a reply."""
    folder = folder or results.folder() / "answers"
    for path in sorted(folder.glob("*.json"), reverse=True):
        record, changed = _read(path)
        totals = (record or {}).get("totals") or {}
        if record and record.get("finished") and totals.get("replied") and not totals.get("without_reply"):
            return {"run": record.get("id"), "saved": _run_time(record.get("id")) or changed, "version": record.get("version"),
                    "model": record.get("model"), "search": record.get("search"), "totals": totals}
    return None


def evaluation_folder() -> Path:
    """Where ``python -m evaluation.run_evaluation`` writes. EVALUATION_DIR moves where the dashboard looks."""
    return Path(config.runtime_path(os.environ.get("EVALUATION_DIR"), "evaluation"))


def planner_cases(folder: Path | None = None) -> dict | None:
    """The planner's pass counts in the newest saved case-by-case evaluation. The evaluator's self-checks are not
    counted, and the share is of ALL planner cases, so unsupported ones are never hidden."""
    data, changed = _read((folder or evaluation_folder()) / "report.json")
    found = ((data or {}).get("summary") or {}).get("planner") or {}
    total = found.get("total")
    if not total:
        return None
    counted = {k: found.get(k) or 0 for k in ("passed", "failed", "error", "not_supported", "not_run")}
    return {**counted, "total": total, "share": round(counted["passed"] / total, 4),
            "saved": data.get("timestamp") or changed, "version": data.get("version")}


def preference_tests(folder: Path | None = None, report: Path | None = None) -> dict:
    data, changed = _read((folder or evaluation_folder()) / "report.json")
    measures = []
    for part, key, label in PREFERENCE_MEASURES:
        found = (((data or {}).get("metrics") or {}).get(part) or {}).get("averages", {}).get(key)
        if found:
            measures.append({"part": part, "label": label, "mean": found.get("mean"), "cases": found.get("cases")})
    offline = reports.eval_scores(report)
    return {"measures": measures, "saved": ((data or {}).get("timestamp") or changed) if measures else None,
            "version": (data or {}).get("version") if measures else None,
            "judge_mean": (offline or {}).get("judge_mean"), "judge_changed": (offline or {}).get("file_changed")}
