"""Test answering travel questions from the guides with a real AI. Uses your API key, so you run it yourself.

    python evals/run_answer_eval.py --list      # what would run; calls nothing
    python evals/run_answer_eval.py             # every question once with Groq, at most 100 AI calls
    python evals/run_answer_eval.py --continue  # only the questions the last run got no reply to

Run it from the backend folder. It takes about 10 minutes or more, because it pauses between questions to stay under
free-plan limits. By default it uses the passages search by meaning found (saved by run_retrieval_eval.py
--meaning); --search bm25 uses word matching instead. Results are saved in .runtime/evals/answers/.
Only the fixed test questions and public guide text are sent.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import config  # noqa: E402
from app.evaluation import guide_answers, live, retrieval  # noqa: E402

WORDS = {"answered_marked": "answered (marked quote)", "answered_unmarked": "answered (other quote: read it)",
         "missed": "REFUSED although the passage was there", "refused_search_missed": "refused (search missed it)",
         "rightly_refused": "refused, rightly", "wrongly_answered": "ANSWERED, but the guide has no answer",
         "no_reply": "no reply", "not_run": "not run"}


def show_item(item: dict) -> None:
    line = f"  {item['id']:<28}{WORDS[item['outcome']]}"
    if item.get("why"):
        line += f": {item['why'][:160]}"
    elif item.get("reason"):
        line += f" [reply not shown: {item['reason']}]"
    print(line, flush=True)


def show_wait(provider: str, seconds: float) -> None:
    print(f"  {provider} says too many requests: waiting {seconds:.0f} s (Ctrl+C stops and keeps what finished)",
          flush=True)


def show_end(record: dict, report: str) -> None:
    print()
    print(report.split("**These are not accuracy figures.**")[0].strip())
    totals = record["totals"]
    if totals["without_reply"]:
        if any(i.get("why", "").startswith(guide_answers.DAY_LIMIT_WHY) for i in record["items"]):
            print(f"\nStopped asking: {guide_answers.DAY_LIMIT_WHY}.")
        print(f"{totals['without_reply']} questions have no reply. Later, run again with --continue to ask only those.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Test answers from the travel guides (uses your API key).")
    ap.add_argument("--list", action="store_true", help="show what would run; make no calls")
    ap.add_argument("--provider", default="groq", choices=live.PROVIDERS)
    ap.add_argument("--search", default="meaning", choices=guide_answers.SEARCHES)
    ap.add_argument("--limit", type=int, default=live.MAX_CALLS, help="most calls for this run (never above 100)")
    ap.add_argument("--pause", type=float, default=guide_answers.PAUSE, help="seconds between calls")
    ap.add_argument("--continue", dest="resume", action="store_true",
                    help="keep the replies of the last run of this test and ask only the other questions")
    args = ap.parse_args(argv)
    config.load_env()
    pages, questions = retrieval.load()
    try:
        passages = guide_answers.found_passages(args.search, pages, questions)
    except guide_answers.NoSearchResults as error:
        print(f"{error}\nMake them with run_retrieval_eval.py --meaning, or add --search bm25.")
        return 1
    limit = max(0, min(args.limit, live.MAX_CALLS))
    answerable = sum(bool(q["evidence"]) for q in questions)
    print(f"{len(questions)} questions ({answerable} the guide answers, {len(questions) - answerable} it does not), "
          f"one call each without retries. Provider: {args.provider}. Search: {args.search}. Limit: {limit} calls.")
    if args.resume:
        earlier = guide_answers.earlier_run(args.provider, args.search, "all",
                                            guide_answers.setup_id(questions, passages))
        if earlier is None:
            print("There is no earlier run of this same test to continue. Run without --continue.")
            return 1
        done = len(guide_answers.kept_replies(earlier, earlier.get("model", "")))
        print(f"Continuing run {earlier['id']}: it has {done} replies, so {len(questions) - done} questions are left. "
              f"The replies are kept only if the model is still {earlier.get('model')}.")
    if args.list:
        print("Nothing was called.")
        return 0
    if args.provider not in live.available_providers(os.environ):
        print(f"No key is set up for {args.provider}. Add it to .env.")
        return 2
    try:
        record = guide_answers.run(os.environ, provider=args.provider, search=args.search, limit=limit,
                                   pause=max(0.0, args.pause), on_item=show_item, on_wait=show_wait,
                                   resume=args.resume)
    except KeyboardInterrupt:
        print("\nStopped. What had finished is saved in " + str(guide_answers.folder()))
        return 130
    report = guide_answers.text(record)
    path = guide_answers.folder() / f"{record['id']}.md"
    path.write_text(report + "\n", encoding="utf-8")
    show_end(record, report)
    print(f"\nThese are not accuracy figures: the answers must be read. Full report: {path}")
    return 0 if record["totals"]["replied"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
