"""Tests for The Algorithm's TBR. Run with:  python -m pytest"""

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import report  # noqa: E402
import tbr  # noqa: E402


# --- Title matching ---------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("The Cruel Prince", "cruel prince"),
    ("Six of Crows!", "six of crows"),
    ("Her Hidden Fire (Clíodhna's debut)", "her hidden fire cliodhna s debut"),
    ("  Babel:  An Arcane History ", "babel an arcane history"),
])
def test_normalise(raw, expected):
    assert tbr.normalise(raw) == expected


def test_watched_title_matches_whole_words_only():
    watchlist = [tbr.normalise(t) for t in ["Six of Crows", "Legendborn", "Babel"]]
    assert tbr.watched_title("Six of Crows (Six of Crows #1)", watchlist) == "six of crows"
    assert tbr.watched_title("Babel, or the Necessity of Violence", watchlist) == "babel"
    assert tbr.watched_title("Legend", watchlist) == ""          # not a false match
    assert tbr.watched_title("Crows", watchlist) == ""
    assert tbr.watched_title("Shadow and Bone", watchlist) == ""


# --- Saving -------------------------------------------------------------------------

def test_append_rows_writes_header_once(tmp_path):
    path = tmp_path / "out.csv"
    cols = ["a", "b"]
    tbr.append_rows(path, cols, [{"a": 1, "b": 2}])
    tbr.append_rows(path, cols, [{"a": 3, "b": 4}])
    rows = list(csv.reader(path.open()))
    assert rows == [["a", "b"], ["1", "2"], ["3", "4"]]


def test_append_rows_refuses_mismatched_columns(tmp_path):
    path = tmp_path / "out.csv"
    tbr.append_rows(path, ["a", "b"], [{"a": 1, "b": 2}])
    with pytest.raises(SystemExit):
        tbr.append_rows(path, ["a", "c"], [{"a": 1, "c": 2}])


# --- Full run with a fake ChatGPT, then the report ------------------------------------

FAKE_ANSWERS = {
    # prompt_id -> list of book lists, one per try
    "P01": [["Six of Crows", "The Cruel Prince"], ["Six of Crows", "Legendborn"]],
    "P02": [["The Cruel Prince", "Six of Crows"], ["Shadow and Bone", "Six of Crows"]],
}


def test_full_run_and_report(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("prompts.csv").write_text(
        "prompt_id,theme,prompt\nP01,general,Question one?\nP02,general,Question two?\n")
    Path("my_books.csv").write_text("title,author\nSix of Crows,Leigh Bardugo\nBabel,R. F. Kuang\n")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr(tbr, "MODEL", "test-model")
    monkeypatch.setattr(tbr, "RUNS_PER_PROMPT", 2)

    calls = {}

    def fake_ask(client, question):
        pid = "P01" if "one" in question else "P02"
        n = calls.get(pid, 0)
        calls[pid] = n + 1
        return f"{pid}:{n}", "test-model-2026-01-01"

    def fake_extract(client, answer):
        pid, n = answer.split(":")
        return [tbr.Book(title=t, author="A") for t in FAKE_ANSWERS[pid][int(n)]]

    monkeypatch.setattr(tbr, "ask", fake_ask)
    monkeypatch.setattr(tbr, "extract_books", fake_extract)
    monkeypatch.setattr(tbr.openai, "OpenAI", lambda **kwargs: None)

    tbr.main()
    report.main()

    text = Path("reports/latest.md").read_text()
    # Six of Crows is in all 4 answers; The Cruel Prince in 2 of 4.
    assert "| 1 | Six of Crows | A | 100% |" in text
    assert "| The Cruel Prince | A | 50% |" in text
    assert "| Six of Crows | 100% |" in text      # watch list
    assert "| Babel | 0% | – |" in text           # never mentioned
    assert "`test-model-2026-01-01`" in text
    assert Path("reports/top_books.png").exists()

    # Consistency: P01 tries share 1 of 3 books (33%), P02 tries share 1 of 3 (33%).
    assert "gave 33% overlap" in text
