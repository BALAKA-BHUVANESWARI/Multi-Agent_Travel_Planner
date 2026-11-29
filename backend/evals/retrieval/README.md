# Search over travel guides: test data

- `guides.json`: plain text of 10 Wikivoyage guides, downloaded once and kept unchanged so that every run gives the
  same figures. Each page records its address and revision number.
- `questions.json`: 50 questions with the exact guide text that answers them, and 15 that the guide cannot answer.

**Licence of the guide text:** the text in `guides.json`, and the short quotes from it in `questions.json`, are from
[Wikivoyage](https://en.wikivoyage.org) by its contributors, under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The `url` of each page leads to the version used and
its history of authors. The project's own code is not covered by that licence.

## Run

    python evals/run_retrieval_eval.py            # from the backend folder; offline, no AI
    python evals/run_retrieval_eval.py --misses

## Search by meaning (optional)

Word matching needs no packages. Search by meaning uses [FastEmbed](https://github.com/qdrant/fastembed) with the
`BAAI/bge-small-en-v1.5` model on your own computer: no key, no cost and no text sent to a service. The first run
downloads the model from Hugging Face into `.runtime/models`.

It goes into its own environment, so the packages of the planner are not changed. From the project folder
(PowerShell):

    python -m venv .runtime\search-env
    .runtime\search-env\Scripts\python.exe -m pip install -r backend\requirements-search.txt

Then, from the `backend` folder:

    ..\.runtime\search-env\Scripts\python.exe evals\run_retrieval_eval.py --meaning

On Linux or macOS the program is `.runtime/search-env/bin/python`. The results are saved as `report-meaning.md` and
`results-meaning.json`, so a word-only run does not overwrite them. The tests use a small stand-in model and need
neither the package nor the download.

Two methods are added: **meaning** (the passages closest to the question by cosine similarity) and **both**
(BM25 and meaning joined by reciprocal rank fusion). The settings are the published, usual ones and were fixed before
the first result. Only one model is tried: picking the best of several on these questions would make its figure look
better than it is.

## What is measured

- **Finding:** whether a passage holding a marked answer is the first result, in the first 3 or in the first 5.
  Search stays inside the destination's own guide.
- **Not enough information:** whether a low best score can tell that the guide has no answer. The cut-off is set on
  the "tune" half of the questions and measured on the "test" half.

## Results (first run with the real model, 2026-11-29, Windows PC)

Answer found, of 50 questions:

| Method | First result | In the first 3 | In the first 5 |
|---|---|---|---|
| The planner's text cut and TF-IDF | 8 | 12 | 12 |
| Whole guide, TF-IDF | 25 | 37 | 40 |
| Whole guide, BM25 | 29 | 40 | 42 |
| Whole guide, search by meaning | 41 | 48 | 48 |
| Whole guide, BM25 and meaning combined | 35 | 45 | 46 |

- In the first 3, search by meaning finds 8 questions that BM25 misses and misses none that BM25 finds. It also did
  better than the combined method.
- After the run, the first 3 results of both new methods were read for answers that were not marked: 132 passages not
  read before. 3 answer texts were added. No figure above changed. 5 passages that only partly answer were left
  unmarked; counting them would raise search by meaning's first-result figure from 41 to 43 and leave every first-3
  figure the same. None of the new passages answered any of the 15 unanswerable questions.
- Saying "not enough information" by score alone is still not good enough: on the test half, search by meaning refused
  4 of 7 unanswerable questions and also 7 of 25 answerable ones. (BM25: 7 of 7, but 17 of 25.)
- Cost on that PC: 67 MB model folder (packages extra), about 145 s to prepare 950 passages, about 35 ms a question.
  Memory use was not measured.
- Many questions were deliberately or naturally worded differently from the guide. That can favour search by meaning,
  and real travellers may ask differently.

## Answering from the passages

`app/services/guide_answer.py` shows an AI model the first 5 passages. The model must say they do not answer, or give
a short answer with a passage number and a quote. The reply is shown only if the quote is in that passage word for
word (case, spacing, curly marks and dashes aside), every number written in digits is in the quote or the question,
and there is no link or place name that the passage does not hold. The quote and source come from the guide itself.
These checks cannot tell whether the quote answers the question or whether the answer reports it correctly (a dropped
"not" passes). Numbers written as words are not checked.

To measure it with a real AI (uses your key, at most 100 calls, about 10 minutes or more), from the `backend` folder:

    python evals/run_answer_eval.py --list          # calls nothing
    python evals/run_answer_eval.py                 # Groq, passages found by search by meaning
    python evals/run_answer_eval.py --search bm25   # word matching instead
    python evals/run_answer_eval.py --continue      # only the questions the last run got no reply to

A run stops asking as soon as the provider says a daily limit is used up. `--continue` keeps the earlier replies only
when the instructions, questions, passages and model are the same.

The default uses the passages saved by `run_retrieval_eval.py --meaning`, so the local model is not loaded again.
Results and a report with every answer are saved in `.runtime/evals/answers/`. Code only counts what was answered,
what was refused and whether the quote is a marked answer: **to say how many answers are right, read them.** The
instructions to the model were written before any real result. If they are changed after one, only a new set of
questions can measure the change fairly.

### First complete run (2026-11-29)

Groq `openai/gpt-oss-120b`, search by meaning. The 65 replies were collected over two runs with the same
instructions, questions, passages and model (7 kept from the first). Every shown answer was then compared with its
passage by one reader, an AI assistant; no second person has checked it.

| | Questions |
|---|---|
| Guide has the answer: answered | 43 of 50 (38 quoting a marked answer, 5 another quote) |
| Of those 43: matched the passage / overstated or left out a limit / seriously wrong | 40 / 2 / 1 |
| Guide has the answer: not answered | 7 (5 with a marked passage given, of which 2 failed the quote check; 2 where search missed it) |
| Guide has no answer: refused | 15 of 15 |

- **Seriously wrong** (`varanasi-photos`): it said cremations may be photographed from a distance. The passage first
  says not to photograph cremations, even from the river, then that photographs from a distance are tolerated. The
  quote was real, so the checks passed it.
- **Overstated or incomplete:** `jaipur-solo-woman` begins "It is not fine" where the guide says it might be a bit
  unsafe. `kochi-night-bus` says buses run until 10:30 PM and leaves out that very few run after 9:45 PM.
- Some correct answers are thin (a name only), and some quotes need the passage around them to make sense.
- The instructions and checks were not changed after seeing these results.
- For these reasons the chat always shows the whole passage with an answer. The chat searches by words by default;
  this run did not test that.

## Limits

- The questions were written by one author after reading the guides, not collected from travellers.
- 50 questions are few: one question is 2 points.
- A passage counts only when it states a marked answer. Marked answers were widened once after reading the first
  results of the word methods; a method added later needs the same check, or it is judged unfairly. The report says
  "Not final" until `checked_for_unmarked_answers` in `questions.json` names the method.
- The search figures measure finding text, not the quality of a written answer.
- The planner does not answer questions from the guides today. The first method shows how its text cut and ranking,
  made for picking tips, would do at that job.
