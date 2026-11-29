"""Time the planner on real outside data, to compare before and after a change. From the backend folder:

    python evals/run_speed_test.py            # 6 trips, a few minutes
    python evals/run_speed_test.py --no-ai    # without your AI key

It uses a throwaway database and an empty cache for every trip, so your app's data is not touched. Live prices are
switched off so that no Tavily credits are spent. With your keys, each trip makes a few free AI calls.
"""
import argparse
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_WORK = Path(tempfile.mkdtemp(prefix="speed-test-"))
# set before .env is read: a value that is already set wins over the file
os.environ.update(REAL_DATA="1", LIVE_PRICES="0", TRACE_FILE="off", TRIP_DB=str(_WORK / "app.db"),
                  OBSERVABILITY_DB=str(_WORK / "records.db"), TRIP_CACHE_DIR=str(_WORK / "cache"))

from app.core import config  # noqa: E402
from app.evaluation import results, speed  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Speed and failure test of the planner")
    ap.add_argument("--no-ai", action="store_true", help="do not use your AI keys")
    args = ap.parse_args()
    config.load_env()
    if args.no_ai:
        for key in ("GROQ_API_KEY", "GEMINI_API_KEY", "OLLAMA_ENABLED"):
            os.environ.pop(key, None)
    from app.graph.engine import make_planner
    plans = []
    print(f"{len(speed.PLACES)} trips, real outside data, empty cache for each. This takes a few minutes.")
    for n, place in enumerate(speed.PLACES):
        if n:
            time.sleep(speed.PAUSE)
        os.environ["TRIP_CACHE_DIR"] = str(_WORK / f"cache-{n}")
        os.environ["TRIP_DB"] = str(_WORK / f"app-{n}.db")        # so no AI reply is reused
        planner = make_planner()
        got = speed.one_plan(planner, place)
        plans.append(got)
        print(f"  {place:<12} waited {got['seconds']:>6.1f} s   restaurants {got['restaurants']:>2}   "
              f"{'FAILED ' + got['error'] if got['error'] else got['status']}")
    llm = getattr(planner.deps, "llm", None)
    run = {"id": datetime.now().strftime("%Y%m%d-%H%M%S"), "version": results.code_version(),
           "ai": "on" if llm and llm.available("activities") else "off", "engine": getattr(planner, "engine", ""),
           "plans": plans, "summary": speed.summary(plans)}
    report = speed.save(run)
    print("\n" + speed.markdown(run))
    print(f"Saved: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
