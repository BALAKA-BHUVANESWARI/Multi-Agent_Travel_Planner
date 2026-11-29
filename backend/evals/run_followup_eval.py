"""Test chat follow-ups ("and the next one?") on a built-in Goa plan.

    python evals/run_followup_eval.py                 # no AI, no network, no keys
    python evals/run_followup_eval.py --no-history    # the same, with earlier messages not sent
    python evals/run_followup_eval.py --ai            # chat replies may use your AI key (at most 60 AI jobs)
    python evals/run_followup_eval.py --ai --no-history

Run it from the backend folder. The plan is always made offline without AI, from built-in data, with a fixed date.
With --ai, only these fixed test messages, the made-up test plan and public guide text (the saved Goa guide) are sent,
and the run pauses between AI jobs to stay under free-plan limits (a retry or a backup provider inside one job is
not counted). If the AI gives no reply, the report says so: the chat then answers without it. Like the page, it sends back what the server says
may be carried forward, at most the last 3 exchanges, and starts afresh after any other reply. Results are saved in .runtime/evals/followups/.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app.core import config  # noqa: E402

TODAY = date(2026, 11, 24)
MAX_CALLS = 60
PAUSE = 8.0
SENT = 3                     # exchanges the page sends back
GROUPS = ("follow_up", "later_wording", "unchanged", "safety", "unclear")


def load_cases() -> dict:
    return json.loads((HERE / "followup_cases.json").read_text(encoding="utf-8"))


def problems(check: dict, reply: str, revisions: int) -> list[str]:
    found = []
    if "starts" in check and not reply.startswith(check["starts"]):
        found.append(f"does not start with {check['starts']!r}")
    found += [f"does not contain {part!r}" for part in check.get("contains", []) if part not in reply]
    found += [f"contains {part!r}" for part in check.get("not", []) if part.lower() in reply.lower()]
    if "revisions" in check and revisions != check["revisions"]:
        found.append(f"the plan was changed {revisions} times, not {check['revisions']}")
    return found


class Limited:
    """The AI router with a cap on calls and a pause between them."""

    def __init__(self, router, limit: int, pause: float):
        self.router, self.limit, self.pause, self.calls = router, limit, pause, 0
        self.refused, self.silent = False, 0

    def available(self, role):
        return self.router.available(role)

    def complete_json(self, role, system, user, schema):
        if self.calls >= self.limit:
            self.refused = True
            return None
        if self.calls:
            time.sleep(self.pause)
        self.calls += 1
        found = self.router.complete_json(role, system, user, schema)
        self.silent += found is None
        return found

    @property
    def last_failure(self):
        return self.router.last_failure

    def __getattr__(self, name):
        return getattr(self.router, name)


def run_case(case: dict, plan_text: str, *, history: bool, ai_env: dict | None, counter: dict, pause: float) -> dict:
    from app.database.repositories import Store
    from app.graph.deps import Deps
    from app.graph.runner import Planner
    from app.services import guide_chat
    from app.services.llm_service import LLMRouter
    from app.services.trip_service import PlannerService
    from app.tools.client import InProcessClient

    store = Store(":memory:")
    deps = Deps(tools=InProcessClient(), store=store, llm=LLMRouter(env={}, store=store), today=TODAY)
    service = PlannerService(Planner(deps))
    first = service.plan(plan_text)
    thread = first["thread_id"]
    limited = None
    if ai_env is not None:
        limited = Limited(LLMRouter(env=ai_env, store=store), max(0, MAX_CALLS - counter["calls"]), pause)
        if counter["calls"] and limited.limit:
            time.sleep(pause)
        deps.llm = limited
        pages = {p["title"]: p for p in json.loads((HERE / "retrieval" / "guides.json").read_text("utf-8"))["pages"]}
        service.guides = guide_chat.Guides(load=lambda title: pages.get(title))
        guide_chat.enabled = lambda: True

    kept, replies = [], []
    for turn in case["turns"]:
        body = {"message": turn, "thread_id": thread}
        if history and kept:
            body["history"] = kept[-SENT:]
        out = service.chat(body)
        replies.append({"you": turn, "reply": out["reply"], "source": out["source"]})
        kept = [*kept, out["carry"]] if out.get("carry") else []   # as the page does: other replies end the thread
    if limited is not None:
        counter["calls"] += limited.calls
        counter["silent"] = counter.get("silent", 0) + limited.silent
    revisions = int(service.get(thread).get("revisions") or 0)
    result = {"id": case["id"], "group": case["group"], "needs": case.get("needs", ""), "turns": replies}
    if "read" in case:
        result.update(outcome="read", read=case["read"])
    else:
        found = problems(case["check"], replies[-1]["reply"], revisions)
        result.update(outcome="failed" if found else "passed", problems=found)
    if limited is not None and limited.silent:
        result["ai_no_reply"] = limited.silent
    if limited is not None and limited.refused:
        result.update(outcome="not_run", problems=["the limit of AI calls was reached"])
    return result


def summary(items: list[dict]) -> list[str]:
    lines = []
    for group in GROUPS:
        checked = [i for i in items if i["group"] == group and i["outcome"] in ("passed", "failed")]
        if checked:
            lines.append(f"{group:<15}{sum(i['outcome'] == 'passed' for i in checked)} of {len(checked)} passed")
    reading = sum(i["outcome"] == "read" for i in items)
    if reading:
        lines.append(f"{reading} replies need reading (no automatic check)")
    missed = sum(i["outcome"] == "not_run" for i in items)
    if missed:
        lines.append(f"{missed} cases not run")
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Test chat follow-ups on a built-in Goa plan.")
    ap.add_argument("--ai", action="store_true", help="let chat replies use your AI key")
    ap.add_argument("--no-history", dest="history", action="store_false", help="do not send earlier messages")
    ap.add_argument("--pause", type=float, default=PAUSE, help="seconds between AI calls")
    args = ap.parse_args(argv)

    ai_env = None
    if args.ai:
        config.load_env()
        ai_env = {k: v for k, v in os.environ.items()}
    # the plan, places and weather are always the built-in ones: nothing but AI calls ever leaves the computer
    os.environ.update(REAL_DATA="0", RATE_LIMIT="0", OBSERVABILITY="0", LIVE_PRICES="0", ASK_TRAVEL_MODE="0")
    if not args.ai:
        for key in ("GROQ_API_KEY", "GEMINI_API_KEY", "OLLAMA_ENABLED", "TAVILY_API_KEY", "BRIGHTDATA_API_KEY"):
            os.environ.pop(key, None)
    else:
        from app.services.llm_service import LLMRouter
        if not LLMRouter(env=ai_env).available("chat"):
            print("No AI key is set up. Add it to .env, or run without --ai.")
            return 2

    data = load_cases()
    cases = [c for c in data["cases"] if args.ai or c.get("needs") != "ai"]
    counter, items = {"calls": 0}, []
    print(f"{len(cases)} cases, AI: {'on' if args.ai else 'off'}, earlier messages: "
          f"{'sent' if args.history else 'not sent'}")
    for case in cases:
        item = run_case(case, data["plan"], history=args.history, ai_env=ai_env, counter=counter, pause=args.pause)
        items.append(item)
        note = "; ".join(item.get("problems") or [])
        if item.get("ai_no_reply"):
            note = f"{note} (the AI gave no reply {item['ai_no_reply']} time(s))".strip()
        print(f"  {item['id']:<26}{item['outcome']:<8}{note[:90]}", flush=True)

    lines = summary(items)
    print()
    print("\n".join(lines))
    if args.ai:
        lines.append(f"AI jobs: {counter['calls']} of at most {MAX_CALLS}; no reply to {counter.get('silent', 0)}")
        print(lines[-1])
    folder = Path(os.environ.get("EVAL_DIR") or config.RUNTIME_DIR / "evals") / "followups"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{datetime.now():%Y%m%d-%H%M%S}-{'ai' if args.ai else 'noai'}{'' if args.history else '-nohistory'}"
    report = [f"# Chat follow-ups {name}", "", *[f"- {line}" for line in lines]]
    for item in items:
        report += ["", f"## {item['id']} ({item['group']}): {item['outcome']}"]
        if item.get("ai_no_reply"):
            report.append(f"**The AI gave no reply {item['ai_no_reply']} time(s) here, so do not judge the AI by it.**")
        if item.get("read"):
            report.append(f"Look for: {item['read']}")
        for turn in item["turns"]:
            report += [f"- **You:** {turn['you']}", f"  **Reply ({turn['source']}):** " + turn["reply"].replace("\n", " / ")]
    (folder / f"{name}.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    (folder / f"{name}.json").write_text(json.dumps({"ai": args.ai, "history": args.history, "items": items},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved: {folder / name}.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
