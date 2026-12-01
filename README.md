# AI Multi-Agent Travel Planner

Ask for a trip in plain language. A team of AI agents builds a day-by-day plan with travel, a hotel, weather,
activities and a budget, and **waits for your approval**. You check a summary, approve, and the trip is saved to
My Trips. Nothing is booked or paid for.

> *"Plan a 5 day trip to Goa from Delhi in December, budget 60k for 2, love beaches and food"*

The first plan costs more than the budget, so the Budget agent sends it back to the Supervisor. The Supervisor re-plans on a
cheaper tier, the Critic checks the result, and you get an approval screen.

Built on **LangGraph** and **MCP**. It runs on free tiers and free data sources, and still works with no API keys at all.

## Highlights

- **Multi-agent orchestration:** a supervisor, parallel worker agents, shared typed state and conditional re-planning.
- **Human in the loop:** the run pauses for approval, accepts change requests in plain English, and survives a restart.
- **Hard rules in code, not in the model:** money, dates and overlaps are plain Python. An AI model only handles
  language and soft preferences, and every step has a rule-based fallback.
- **Resilience:** retries with backoff, provider fallback (Groq, Gemini, Ollama, rules), partial plans when a tool fails,
  and approvals that are safe to repeat.
- **Honest data:** every price is labelled *estimated* or *live*, with its source.
- **Production habits:** input guardrails, accounts, rate limits, per-run tracing, an evaluation set and automated tests.

## Screenshots

Taken from the app running on a local computer. The home page, plan summary and dashboard pictures were taken before
“Approve & Save Trip” replaced a mock booking, so they still show some booking wording. Approving a plan now saves it
and books nothing.

**Plan a trip** with the form or in your own words.

![Home page with the trip form](docs/screenshots/01-home.png)

**The agents finish, then the plan waits for your approval.** This run read live flight and hotel prices; the page still
marks the total as estimated.

![Finished agent steps and the budget breakdown](docs/screenshots/02-plan-summary.png)

**The day-by-day plan has photos.** A note says when they show the area and not the exact place.

![First two days of a Goa plan with photos](docs/screenshots/03-day-plan.png)

![Photos for a beach, a neighbourhood and a sunset stop](docs/screenshots/04-day-plan-more.png)

**Ask about the destination in the chat:** a short AI answer, with the guide's own words below it.

![Chat answer about swimming in Goa, with a passage from the travel guide](docs/screenshots/05-chat-guide.png)

**Look up any place by name** on the World Destinations page.

![World Destinations page showing a search for Paris](docs/screenshots/06-world-destinations.png)

**Optional metrics dashboard**, here with local records. The picture shows it before the ten-measure overview was
added. Its plan times include runs made before the latest speed improvement.

![Metrics dashboard overview](docs/screenshots/07-dashboard.png)

Credits for the screenshots: the photos come from Wikipedia and Wikimedia Commons, each with its own author and licence
(in the app, a photo links to its file page). The quoted guide text is from
[Wikivoyage's Goa guide](https://en.wikivoyage.org/wiki/Goa), CC BY-SA 4.0.
[Weather data by Open-Meteo.com](https://open-meteo.com/).

## Measured results

Measured on 2026-11-29 on the author's computer or with the author's free AI key. These are small tests: read them as
a sign of how the app behaves, not as guarantees.

**Waiting time.** 6 trips with real outside data, an empty cache and live prices off, before and after shortening the
waits for a slow free map service:

| | Before | After the first change | After the second change |
|---|---|---|---|
| Median wait for a plan | 26.1 s | 8.8 s | 8.5 s |
| Longest wait | 26.9 s | 43.6 s | 10.1 s |

All 18 plans were made, and each trip had the same number of restaurants and sights in all three runs. The cause of
the 43.6 s wait is not known. The map service itself is no more reliable; the planner just waits less for it.

**Finding the answer in travel guides.** 50 questions with a known answer, from 10 saved guides. How often the right
passage was in the first three results:

| Search | Found |
|---|---|
| The planner's earlier text cut and ranking | 12 of 50 |
| Word matching (BM25), **the default** | 40 of 50 |
| Search by meaning (optional local model) | 48 of 50 |

One author wrote the questions after reading the guides, which can favour search by meaning.

**Answers written from the guides.** 65 questions with search by meaning: 50 the guide can answer and 15 it cannot.
It refused all 15. It answered 43 of the 50: 40 matched the guide's passage, 2 overstated it or left out a limit, and
1 was **seriously wrong**, about where photographs are acceptable. The automatic checks let that one through, so the
chat shows the whole guide passage under every answer. One reader, an AI assistant, compared the answers with the
passages; no second person has checked them. Answers with the default word search have not been measured. See
[the test notes](backend/evals/retrieval/README.md).

### Evaluation evidence

Taken on 2026-12-01 from the dashboard on the author's computer. These are small tests and local records, not
real-world accuracy. A card marked **Saved test** comes from an earlier test run, some on older code. A card marked
**Your use** comes from requests recorded on that computer.

**Overview.** The planner passed 158 of 180 offline cases on made-up data: none failed and 22 are not supported.
The faithfulness figure is from only 12 answers, judged by the same AI that wrote them.

![Dashboard overview with the planner test result and the first six measures](docs/screenshots/08-Eval-Overview.png)

**Against a single-agent baseline** on offline test requests. The baseline has no safety check, weather swaps, budget
retries, critic or approval step.

![Planner compared with a single-agent baseline](docs/screenshots/09-Eval-Baseline.png)

**One live AI test run** (29 November, older code). Reading trip details: 32 of 43 right with the rules alone, 40 of 43
with the AI added. The Gemini column has no reading result.

![Live AI test results by provider](docs/screenshots/10.Eval_Live_AI.png)

**Reliability, speed and cost** from local records. The average time here covers different recorded requests from
the 6-trip speed test under Measured results, so the two figures cannot be compared directly. A hallucination rate
from automatic checks can miss made-up claims.

![Dashboard cards for search, AI answers, reliability, speed and cost](docs/screenshots/11.Eval%28Reliability%2C%20Speed%20%26%20Cost%29.png)

## What you can do with it

| Feature | Summary |
|---|---|
| Dashboard | A trip form or plain language, agent status, and 10 popular destinations in India to start from |
| World destinations | A second page with 15 popular places around the world, and "Explore more places": type any place name to see it with its top sights and pictures |
| Plan any destination | A day-by-day itinerary with times, top sights, where to eat (veg and non-veg), a map and a budget breakdown |
| Photos in the day plan | Thumbnails under each sight, a full-screen gallery with up to 24 photos, labelled example photos for flexible suggestions such as dinner, and links to Google Images and Maps |
| Approve & Save Trip | Check a summary (destination, dates, travellers, hotel, transport, estimated total) and confirm. The trip is saved to My Trips; nothing is booked or paid for. A guest's list is kept in that browser only. If the step fails, the reason shows next to the buttons |
| Choose how to travel | Flight, train, bus, car or bike, with price, time and estimated emissions side by side |
| Chatbot with voice input | Plan, change and ask about a trip by typing or speaking. You check the text before it is sent, and only the buttons can approve, save or cancel |
| Chat follow-up memory | “and the next one?”, or “how much is it?” after the hotel, is understood from your last few messages, which are used for that reply only. It helps the chat only: the planning agents do not learn from it. AI answers to follow-ups can be wrong ([test results](docs/features.md#follow-up-questions-in-the-chat)) |
| Answers from travel guides | Ask about the destination in the chat: a short AI answer with the guide’s own passage and a source link, or "not enough information" |
| Change the plan by chatting | "make it cheaper", "add 1 person", "go by train", "more food" |
| Get suggestions | Leave the destination out and compare places that fit your budget |
| Accounts and saved preferences (optional) | Signed-in travellers keep their trips. Home city, interests, usual way to travel and pace are remembered, learned from saved trips, and can be edited or erased. The budget is never remembered |
| Plan for a group | Everyone's likes and dislikes, with a fairness report |
| Trip toolkit | Packing list and local customs, emergency numbers and nearby help, document reminders, emissions, expense tracking |
| Live prices (optional) | Google Flights and Google Hotels prices through a free Tavily key |
| Metrics dashboard (optional) | A password-protected page at `/dashboard` for whoever runs the app: an overview of ten measures (task completion, budget, preferences, Recall@K and MRR, faithfulness, hallucination rate, tool success, failure and recovery, latency, cost), with detail pages for timings, agents, AI calls, request timelines, data lookups, logs, safety rules, made-up fact checks and test results, kept on your computer |

Details of each feature are in [docs/features.md](docs/features.md).

## Tech stack

| Layer | Technology |
|---|---|
| Agents | Python, LangGraph (parallel fan-out, `interrupt()`, SQLite checkpoints), MCP tools |
| AI models | Groq, then Gemini, then Ollama, then plain rules (all optional) |
| Backend | FastAPI, SQLite |
| Frontend | React, built with esbuild; Leaflet with OpenFreeMap vector maps and OSRM road routes |
| Data | Open-Meteo, OpenStreetMap, Wikipedia, Wikivoyage, Tavily (optional) |
| Quality | pytest, evaluation set with a single-agent baseline |

## How the agents work

```mermaid
flowchart TD
    R([Request]) --> G[Guardrail] --> I[Intake] --> S[Supervisor]
    S --> T[Transport] & H[Accommodation] & W[Weather] & A[Activities]
    T & H & W & A --> M[Itinerary]
    M --> B[Budget]
    B -- over budget --> S
    B --> C[Critic]
    C -- problem found --> S
    C --> P{{You approve}}
    P -- change request --> S
    P -- approved --> K[Save trip] --> F([Final summary])
```

A blocked or incomplete request ends early with an explanation. Automatic re-plans are capped at 2 and so are your
change requests, so a run can never loop forever. See [docs/architecture.md](docs/architecture.md).

## Project structure

```
.
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI application
│   │   ├── cli.py           # the planner in a terminal
│   │   ├── api/             # HTTP routes (v1) and a no-FastAPI fallback server
│   │   ├── agents/          # one file per agent
│   │   ├── graph/           # shared state, routing rules, LangGraph workflow
│   │   ├── tools/           # everything an agent can call, also served over MCP
│   │   ├── evaluation/      # offline, live AI and voice tests and their saved results
│   │   ├── services/        # business logic: budget, itinerary, pricing, trip toolkit
│   │   ├── integrations/    # one client per outside data source
│   │   ├── rag/             # small local search over travel-guide text
│   │   ├── data/            # hand-checked reference data
│   │   ├── schemas/         # the shapes of trips, hotels, budgets and so on
│   │   ├── database/        # SQLite connection, tables, queries
│   │   ├── core/            # configuration, security, rate limits, caching, tracing
│   │   └── tests/           # grouped by layer
│   ├── evaluation/          # case-by-case checks of the planner and its agents
│   ├── evals/               # test cases, offline, live and voice test runners, latest report
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── app/                 # page entry point and styles
│   ├── dashboard/           # the metrics dashboard page (/dashboard)
│   ├── components/          # dashboard, account, planner, plan, toolkit, emergency
│   ├── hooks/               # account, planner, group and map state
│   ├── services/            # API client and formatting helpers
│   └── package.json
├── docs/                    # features, architecture, decisions, demo script
├── scripts/                 # Windows helpers, and the script that locks package versions
├── .env.example
└── docker-compose.yml
```

## Quick start

You need **Python 3.11 or newer** and **Node.js 18 or newer**.

**Windows, without typing commands:** run `scripts\install_requirements.bat` once, then `scripts\run_server.bat`.

**Any system, in a terminal:**

```bash
# 1. build the web page
cd frontend
npm install
npm run build

# 2. start the app
cd ../backend
python -m pip install -r requirements.txt      # a virtual environment is recommended
python -m uvicorn app.main:create_app --factory --port 8000
```

Open http://127.0.0.1:8000. After changing anything in `frontend/`, run `npm run build` again.

**API keys are optional.** Without them the planner runs in rule-based mode. To add them, copy `.env.example` to `.env`
in the project root and fill in what you have. Never commit `.env`.

**Docker:** `docker compose up --build` (Docker Compose 2.24 or newer).

**Fixed versions:** `backend/constraints.txt` lists the exact Python versions the tests passed with, and
`frontend/package-lock.json` does the same for the web packages. GitHub's checks and Docker install those:
`python -m pip install -r requirements.txt -c constraints.txt` (from `backend/`) and `npm ci` (from `frontend/`).
After changing a package, install it, run the tests, then run `python scripts/lock_versions.py` from the project folder.

**Automated checks:** on every push, [GitHub Actions](.github/workflows/checks.yml) runs the tests and the offline
evaluation, builds the web page, and starts the Docker setup from a fresh copy. No API keys are used.

**Terminal only** (from `backend/`):

```bash
python -m app "Plan a 5 day trip to Goa from Delhi in December, budget 60k for 2"
python -m app.api.stdlib_server --port 8000     # same API and page without FastAPI
```

## API

All routes start with `/api/v1`. FastAPI serves interactive documentation at `/docs`.

| Route | Purpose |
|---|---|
| `POST /plan` | Plan a trip: `{"request": "...", "group": [...]}` |
| `POST /approve/{thread_id}` | `{"action": "approve" \| "revise" \| "cancel", "feedback": ""}` |
| `GET /plan/{thread_id}` | Read a saved plan |
| `POST /explore` | Show a place and its top sights, with pictures: `{"place": "Prague"}` |
| `POST /photos` | Which article shows each sight of a saved plan: `{"thread_id": "..."}` |
| `POST /chat` | One chat message: `{"message": "...", "thread_id": "..."}` (never approves, saves or cancels) |
| `POST /transcribe` | Voice input: the recording as the request body, the words back (needs the Groq key) |
| `/trip/{thread_id}/{tool}` | Trip toolkit: companion, emergency, documents, footprint, expenses |
| `POST /emergency` | Emergency numbers and nearby help (never needs sign-in) |
| `/auth/...`, `/me`, `/trips` | Optional accounts, saved preferences, "My trips" |
| `GET /health` | Engine, data mode and AI providers in use |

## Testing and evaluation

```bash
cd backend
python -m pytest              # offline and repeatable: tests never call outside services or use your keys
python -m evaluation.run_evaluation   # checks the planner and its agents case by case, offline
python evals/run_evals.py     # compares the agent graph with a single-agent baseline; checks dates, phrasings and chat
python evals/run_followup_eval.py     # chat follow-ups such as "and the next one?"; --no-history to compare
python evals/run_live_evals.py --list     # optional live AI tests with your keys (at most 100 calls a run)
python evals/run_voice_test.py --list     # optional voice test
```

The case-by-case evaluation had 180 planner cases on 2026-11-29: 158 passed, 0 failed and 22 are marked **not
supported** (things the planner cannot do yet). Its 92 checks of the evaluators themselves passed. See
[what it covers](backend/evaluation/README.md).

The metrics dashboard's Evaluations page shows the saved results ([details](docs/features.md#evaluations)). The
offline cases can also list **known gaps** in how requests are read; none are listed at the moment.

On the 23 evaluation prompts (offline tools, fixed date) the multi-agent graph gets the expected outcome for **100%**,
against **61%** for a single agent with the same tools. Most of the gap comes from budget re-planning. The full
[report](backend/evals/report.md) also has AI-judge scores for preference matching (mean 3.5 out of 5).

The tests cover agents, tools, routing, retries, approval and resume, saving a trip, parallel execution,
MCP parity, AI provider fallback and the HTTP layer. LangGraph and the dependency-free runner share the same agent
functions, and a test checks that both produce the same plans.

## Limitations

- The app does not book anything or take payments. Approving a plan only saves it.
- Without a Tavily key, flight and hotel prices are **estimates**. Train, bus, car and bike are always estimates.
- Reading Google's travel pages through Tavily suits a demo. Check both providers' terms before commercial use.
- Plan quality outside the five hand-checked destinations depends on free map and guide data.
- Accounts are for local or demo use: no HTTPS, email verification or password reset.
- Open-Meteo is for non-commercial use, with attribution.

## Documentation

- [Features](docs/features.md): how each feature works and what it will not do
- [Architecture](docs/architecture.md): graph, state, resilience and security model
- [Design decisions](docs/decisions.md): choices made and their trade-offs
- [Demo script](docs/demo.md): a 3-minute walkthrough
