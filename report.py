"""
The Algorithm's TBR report
==========================

Reads the results/ folder and writes a plain-English report to reports/latest.md
(plus a dated copy and a chart). Run it after tbr.py:

    python report.py

What the report measures, for the latest day with results:

  - Visibility:    the share of answers that mention each book.
  - Position:      where in the list a book usually appears (1 = first).
  - Concentration: how much of all recommendations go to the 10 most-mentioned books.
                   A high number means ChatGPT keeps recommending the same few titles.
  - Consistency:   how similar the answers are when the same question is asked again
                   (0% = completely different books, 100% = identical lists).
  - Watch list:    how your own titles are doing, and the change since the previous day.
"""

import math
import sys
from itertools import combinations
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")  # draw charts without a screen (needed on GitHub)
import matplotlib.pyplot as plt  # noqa: E402

from tbr import ANSWERS_FILE, BOOKS_FILE, WATCHLIST_FILE, normalise, watched_title  # noqa: E402

REPORTS_DIR = Path("reports")


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    if not BOOKS_FILE.exists() or not ANSWERS_FILE.exists():
        sys.exit("No results yet. Run: python tbr.py")
    books = pd.read_csv(BOOKS_FILE, keep_default_na=False, dtype=str)
    answers = pd.read_csv(ANSWERS_FILE, keep_default_na=False, dtype=str)
    books["position"] = pd.to_numeric(books["position"])
    answers["book_count"] = pd.to_numeric(answers["book_count"])
    books["key"] = books["title"].map(normalise)
    # Each answer is one try at one question, so the ID combines the two.
    books["answer_id"] = books["prompt_id"] + " | " + books["attempt"]
    # One row per book per answer, even if an answer mentions the same book twice.
    books = books.drop_duplicates(["answer_id", "key"])
    return books, answers


def visibility(books: pd.DataFrame, n_answers: int) -> pd.DataFrame:
    """One row per book: share of answers mentioning it, and its average position."""
    table = books.groupby("key").agg(
        title=("title", "first"),
        author=("author", "first"),
        answers=("answer_id", "nunique"),
        avg_position=("position", "mean"),
    )
    table["visibility"] = table["answers"] / max(n_answers, 1) * 100
    return table.sort_values(["visibility", "avg_position"], ascending=[False, True])


def consistency(books: pd.DataFrame) -> float:
    """Average overlap (Jaccard similarity) between repeat answers to the same question."""
    scores = []
    for _, group in books.groupby("prompt_id"):
        sets = [set(g["key"]) for _, g in group.groupby("attempt")]
        for a, b in combinations(sets, 2):
            scores.append(len(a & b) / len(a | b))
    return sum(scores) / len(scores) * 100 if scores else math.nan


def concentration(books: pd.DataFrame) -> float:
    """Share of all recommendations that go to the 10 most-mentioned books."""
    counts = books["key"].value_counts()
    return counts.head(10).sum() / counts.sum() * 100 if len(counts) else math.nan


def watch_visibility(books: pd.DataFrame, n_answers: int, key: str) -> tuple[float, float]:
    """Visibility (%) and best average position for one watch-list title."""
    hits = books[books["key"].map(lambda title: watched_title(title, [key]) != "")]
    if hits.empty:
        return 0.0, math.nan
    return hits["answer_id"].nunique() / max(n_answers, 1) * 100, hits["position"].mean()


def watch_table(today: pd.DataFrame, n_today: int,
                before: pd.DataFrame | None, n_before: int) -> list[str]:
    if not WATCHLIST_FILE.exists():
        return ["_No watch list found (my_books.csv)._"]
    lines = ["| Book | Visibility | Avg position | Change since previous day |",
             "| --- | --- | --- | --- |"]
    for title in pd.read_csv(WATCHLIST_FILE)["title"].dropna():
        key = normalise(title)
        if not key:
            continue
        vis, pos = watch_visibility(today, n_today, key)
        change = "–"
        if before is not None:
            vis_before, _ = watch_visibility(before, n_before, key)
            change = f"{vis - vis_before:+.0f} pts"
        pos_text = "–" if math.isnan(pos) else f"{pos:.1f}"
        lines.append(f"| {md(title)} | {vis:.0f}% | {pos_text} | {change} |")
    return lines


def md(text: str) -> str:
    """Stop a title with a '|' in it from breaking a Markdown table."""
    return str(text).replace("|", "\\|")


def pct(value: float) -> str:
    return "n/a" if math.isnan(value) else f"{value:.0f}%"


def chart(table: pd.DataFrame, date: str) -> None:
    top = table.head(10).iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.barh(top["title"], top["visibility"], color="#534AB7")
    ax.set_xlabel("Share of ChatGPT answers mentioning the book (%)")
    ax.set_title(f"Most recommended books · {date}")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(REPORTS_DIR / "top_books.png", dpi=150)
    plt.close(fig)


def main() -> None:
    books, answers = load()
    dates = sorted(answers["run_date"].unique())
    if not dates:
        sys.exit("The results files are empty. Run: python tbr.py")
    date = dates[-1]
    previous = dates[-2] if len(dates) > 1 else None

    today_answers = answers[answers["run_date"] == date]
    today_books = books[books["run_date"] == date]
    n_today = len(today_answers)
    table = visibility(today_books, n_today)

    before_books, n_before = None, 0
    if previous:
        before_books = books[books["run_date"] == previous]
        n_before = int((answers["run_date"] == previous).sum())

    REPORTS_DIR.mkdir(exist_ok=True)
    if not table.empty:
        chart(table, date)

    versions = ", ".join(f"`{v}`" for v in sorted(today_answers["model_version"].unique()))
    lines = [
        f"# The Algorithm's TBR report · {date}",
        "",
        f"Model: {versions} · {today_answers['prompt_id'].nunique()} questions · "
        f"{n_today} answers · {len(table)} different books recommended",
        "",
        "## Headlines",
        "",
        f"- **Concentration:** the 10 most-mentioned books made up "
        f"{pct(concentration(today_books))} of all recommendations.",
        f"- **Consistency:** asking the same question again gave {pct(consistency(today_books))} "
        f"overlap in books, on average.",
        f"- **Average answer length:** {today_answers['book_count'].mean():.1f} books.",
        "",
    ]
    if not table.empty:
        lines += ["![Most recommended books](top_books.png)", ""]
    lines += [
        "## Your watch list",
        "",
        *watch_table(today_books, n_today, before_books, n_before),
        "",
        "## Top 15 books",
        "",
        "| # | Book | Author | Visibility | Avg position |",
        "| --- | --- | --- | --- | --- |",
    ]
    for i, r in enumerate(table.head(15).itertuples(), start=1):
        lines.append(f"| {i} | {md(r.title)} | {md(r.author)} | "
                     f"{r.visibility:.0f}% | {r.avg_position:.1f} |")

    text = "\n".join(lines) + "\n"
    (REPORTS_DIR / "latest.md").write_text(text, encoding="utf-8")
    (REPORTS_DIR / f"report_{date}.md").write_text(text, encoding="utf-8")
    print(f"Report written to {REPORTS_DIR / 'latest.md'}")


if __name__ == "__main__":
    main()
