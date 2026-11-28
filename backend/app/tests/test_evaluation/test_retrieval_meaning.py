"""Search by meaning and combined search, with a small stand-in model (the real one is optional and not needed here)."""
import importlib.util
import json
from pathlib import Path

import pytest

from app.evaluation import retrieval
from app.rag import embeddings

# each word below is one direction of meaning; "fort" and "castle" mean the same
MEANINGS = [("fort", "castle"), ("beach", "sand"), ("monkey", "monkeys"), ("train", "railway")]


class ToyModel:
    def __init__(self):
        self.asked: list[str] = []

    def embed(self, texts):
        for text in texts:
            self.asked.append(text)
            low = text.lower().removeprefix(embeddings.QUESTION_PREFIX.lower())
            yield [float(sum(low.count(w) for w in group)) for group in MEANINGS] + [0.1]


PASSAGES = [{"id": "p#0", "section": "See", "text": "The old fort opens at nine."},
            {"id": "p#1", "section": "Beaches", "text": "Golden sand near the harbour."},
            {"id": "p#2", "section": "Stay safe", "text": "Monkeys may take food."}]


def runner():
    path = Path(__file__).resolve().parents[3] / "evals" / "run_retrieval_eval.py"
    spec = importlib.util.spec_from_file_location("run_retrieval_eval", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_vectors_get_length_one_and_an_empty_one_stays_empty():
    assert embeddings.unit([3, 4]) == [0.6, 0.8]
    assert embeddings.unit([0, 0]) == [0.0, 0.0]


def test_only_questions_get_the_instruction_and_a_passage_is_worked_out_once():
    model = ToyModel()
    embedder = embeddings.Embedder(model)
    first = embedder.passages(["a fort", "a beach", "a fort"])
    assert first[0] == first[2] and model.asked == ["a fort", "a beach"]
    embedder.passages(["a beach", "a train"])
    assert model.asked[2:] == ["a train"]
    embedder.question("where is the castle")
    assert model.asked[-1] == embeddings.QUESTION_PREFIX + "where is the castle"


def test_meaning_finds_a_passage_that_shares_no_word_with_the_question():
    index = embeddings.MeaningIndex(PASSAGES, embeddings.Embedder(ToyModel()))
    found = index.search("Is there a castle?", 3)
    assert found[0][1]["id"] == "p#0" and found[0][0] > 0.9
    assert [score for score, _ in found] == sorted((score for score, _ in found), reverse=True)
    assert embeddings.MeaningIndex([], embeddings.Embedder(ToyModel())).search("castle") == []


def test_combined_search_adds_places_and_keeps_the_meaning_score(monkeypatch):
    index = embeddings.CombinedIndex(PASSAGES, embeddings.Embedder(ToyModel()))
    a, b, c = PASSAGES
    monkeypatch.setattr(index.meaning, "search", lambda q, k=5: [(0.9, a), (0.8, b), (0.7, c)])
    monkeypatch.setattr(index.words, "search", lambda q, k=5: [(7.0, c), (3.0, b)])
    # c: 1/63 + 1/61, b: 1/62 + 1/62, a: 1/61 only
    assert index.search("anything", 3) == [(0.7, c), (0.8, b), (0.9, a)]
    monkeypatch.setattr(index.words, "search", lambda q, k=5: [])             # no shared word: meaning order
    assert index.search("anything", 3) == [(0.9, a), (0.8, b), (0.7, c)]
    monkeypatch.setattr(index.words, "search", lambda q, k=5: [(7.0, b), (3.0, a)])
    assert [p["id"] for _, p in index.search("anything", 2)] == ["p#0", "p#1"]     # equal sums: meaning decides


def test_loading_explains_a_missing_package_or_model(tmp_path):
    def no_package(folder):
        raise ImportError("No module named 'fastembed'")

    def no_download(folder):
        raise OSError("connection refused")

    with pytest.raises(embeddings.Unavailable, match="fastembed package"):
        embeddings.load(tmp_path / "m", make=no_package)
    with pytest.raises(embeddings.Unavailable, match="BAAI/bge-small-en-v1.5.*connection refused"):
        embeddings.load(tmp_path / "m", make=no_download)
    seen = []
    loaded = embeddings.load(tmp_path / "models", make=lambda folder: seen.append(folder) or ToyModel())
    assert seen == [tmp_path / "models"] and seen[0].is_dir() and isinstance(loaded, embeddings.Embedder)


def test_the_two_methods_are_measured_like_the_others_and_unread_results_are_marked_not_final():
    extra = retrieval.meaning_methods(embeddings.Embedder(ToyModel()))
    found = retrieval.evaluate(extra=extra)
    assert list(found) == ["today", "tfidf", "bm25", "meaning", "both"]
    assert [found[n]["checked"] for n in found] == [True] * 5
    assert {n: found[n] for n in ("today", "tfidf", "bm25")} == retrieval.evaluate()   # the others do not move
    for name in ("meaning", "both"):
        a = found[name]["all"]
        assert 0 <= a["top1"] <= a["top3"] <= a["top5"] <= a["questions"] == 50
    assert "Not final" not in retrieval.text(found)
    unread = {n: {**found[n], "checked": n not in extra} for n in found}
    report = retrieval.text(unread)
    note = next(line for line in report.splitlines() if line.startswith("**Not final.**"))
    assert "search by meaning" in note and "combined" in note and "TF-IDF" not in note
    assert "Not final" not in retrieval.text(retrieval.evaluate())


def test_question_by_question_comparison():
    def row(i, rank, answerable=True):
        return {"id": i, "rank": rank, "answerable": answerable}

    results = {"bm25": {"rows": [row("a", 1), row("b", 4), row("c", None), row("d", 2), row("x", None, False)]},
               "other": {"rows": [row("a", 3), row("b", 2), row("c", 5), row("d", None), row("x", None, False)]}}
    assert retrieval.against(results, "bm25", "other") == {"only_other": ["b"], "only_base": ["d"]}


def test_the_time_for_a_question_is_the_middle_one_and_preparing_is_not_counted():
    ticks = iter([0.0, 0.001, 10.0, 10.005, 20.0, 20.002])
    built = []

    def build(page):
        built.append(page)
        return lambda question, k: []

    questions = [{"page": "P", "question": "one"}, {"page": "P", "question": "two"},
                 {"page": "P", "question": "three"}]
    assert retrieval.speed({"m": ("label", build)}, {"P": "P"}, questions, clock=lambda: next(ticks)) == {"m": 2.0}
    assert built == ["P"]


def test_without_the_package_the_meaning_run_says_how_to_set_it_up(monkeypatch, tmp_path, capsys):
    def missing():
        raise embeddings.Unavailable("The fastembed package cannot be used by this Python (not installed).")

    monkeypatch.setenv("EVAL_DIR", str(tmp_path))
    monkeypatch.setattr(embeddings, "load", missing)
    assert runner().main(["--meaning"]) == 1
    out = capsys.readouterr().out
    assert "requirements-search.txt" in out and r".runtime\search-env" in out
    assert not (tmp_path / "retrieval").exists()                      # nothing half-done is saved


def test_a_plain_run_never_loads_the_model_and_a_meaning_run_keeps_its_own_files(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("EVAL_DIR", str(tmp_path))
    monkeypatch.setattr(embeddings, "load", lambda: pytest.fail("the plain run must not load a model"))
    assert runner().main([]) == 0
    words_only = (tmp_path / "retrieval" / "report.md").read_text(encoding="utf-8")
    assert "The local model" not in words_only

    monkeypatch.setattr(embeddings, "load", lambda: embeddings.Embedder(ToyModel()))
    monkeypatch.setattr(embeddings, "model_folder", lambda: tmp_path / "no-model")
    assert runner().main(["--meaning"]) == 0
    assert (tmp_path / "retrieval" / "report.md").read_text(encoding="utf-8") == words_only
    report = (tmp_path / "retrieval" / "report-meaning.md").read_text(encoding="utf-8")
    assert "## The local model" in report and "950 passages" in report
    saved = json.loads((tmp_path / "retrieval" / "results-meaning.json").read_text(encoding="utf-8"))
    assert list(saved["results"])[-2:] == ["meaning", "both"] and saved["model"]["model"] == embeddings.MODEL
    # what a later check needs: the first five passages of every question
    assert all(len(r["found"]) == 5 for r in saved["results"]["meaning"]["rows"])
    capsys.readouterr()


def test_the_pinned_package_is_kept_apart_from_the_planner():
    backend = Path(__file__).resolve().parents[3]
    assert "fastembed==0.9.1" in (backend / "requirements-search.txt").read_text(encoding="utf-8")
    assert "fastembed" not in (backend / "requirements.txt").read_text(encoding="utf-8")
