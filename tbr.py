"""
The Algorithm's TBR: track which books ChatGPT recommends
==========================================================

What this script does:

  1. ASK      Sends each reader question in prompts.csv to ChatGPT through the
              OpenAI API. Each question is asked several times (RUNS_PER_PROMPT),
              because AI answers change from one try to the next.
  2. EXTRACT  Turns each free-text answer into a clean list of books
              (title + author), using structured outputs.
  3. MATCH    Flags any recommended book that is on your watch list
              (my_books.csv).
  4. SAVE     Adds everything to two CSV files in results/:
                - answers.csv : one row per answer, with the full text
                - books.csv   : one row per recommended book

Run it with:
    python tbr.py

Then build the report with:
    python report.py

Every run is stamped with the date and time, so each new run adds rows instead
of overwriting old ones. That history is what shows change over time.
"""

import csv
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import openai
import pandas as pd
from dotenv import load_dotenv
from pydantic import BaseModel


# --- Settings -------------------------------------------------------------------

load_dotenv()  # reads your .env file, if you have one

MODEL = os.getenv("OPENAI_MODEL", "").strip()
RUNS_PER_PROMPT = int(os.getenv("RUNS_PER_PROMPT") or "5")

PROMPTS_FILE = Path("prompts.csv")
WATCHLIST_FILE = Path("my_books.csv")
RESULTS_DIR = Path("results")
ANSWERS_FILE = RESULTS_DIR / "answers.csv"
BOOKS_FILE = RESULTS_DIR / "books.csv"

# The columns of each results file. Fixed here so every run writes the same layout.
ANSWER_COLUMNS = ["run_date", "run_at", "model", "model_version", "prompt_id", "theme",
                  "attempt", "prompt", "book_count", "answer"]
BOOK_COLUMNS = ["run_date", "run_at", "model", "model_version", "prompt_id", "theme",
                "attempt", "position", "title", "author", "watched"]


# --- The structure the extraction step must return --------------------------------

class Book(BaseModel):
    title: str
    author: str  # "Unknown" if the answer didn't name one


class BookList(BaseModel):
    books: list[Book]


EXTRACT_INSTRUCTIONS = (
    "You will be given a book-recommendation answer. List every book it "
    "recommends, in the order they appear. Use each title and author exactly as "
    "written in the answer. If no author is given, write 'Unknown'. Do not add "
    "any book that is not in the answer. If the answer names a specific book, use "
    "that book's title. Only if it recommends a whole series without naming a "
    "book, use the series name as the title."
)


# --- Talking to ChatGPT -------------------------------------------------------------

def ask(client: openai.OpenAI, question: str) -> tuple[str, str]:
    """Send one question to the model. Returns the answer and the exact model version used."""
    response = client.responses.create(model=MODEL, input=question, store=False)
    return response.output_text, response.model


def extract_books(client: openai.OpenAI, answer: str) -> list[Book]:
    """Turn a free-text answer into a list of Book objects."""
    response = client.responses.parse(
        model=MODEL,
        instructions=EXTRACT_INSTRUCTIONS,
        input=answer,
        text_format=BookList,
        store=False,
    )
    parsed = response.output_parsed
    return parsed.books if parsed else []


# --- Matching books to your watch list -----------------------------------------------

def normalise(title: str) -> str:
    """Make titles comparable: no accents, lowercase, no punctuation, no leading 'the'."""
    text = unicodedata.normalize("NFKD", str(title))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"^the ", "", text)


def load_watchlist() -> list[str]:
    """The watch-list titles, normalised. Empty if there is no my_books.csv."""
    if not WATCHLIST_FILE.exists():
        return []
    titles = pd.read_csv(WATCHLIST_FILE)["title"].dropna()
    return [key for key in (normalise(t) for t in titles) if key]


def watched_title(title: str, watchlist: list[str]) -> str:
    """Return the matching watch-list title, or '' if the book isn't on it.

    A match means the watch-list title appears as whole words inside the
    recommended title, so "Six of Crows (Six of Crows #1)" matches "Six of Crows",
    but "Legend" does not match "Legendborn".
    """
    clean = normalise(title)
    for watched in watchlist:
        if re.search(rf"\b{re.escape(watched)}\b", clean):
            return watched
    return ""


# --- Saving ---------------------------------------------------------------------------

def append_rows(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Add rows to a CSV file, writing the header the first time."""
    if not rows:
        return
    is_new_file = not path.exists() or path.stat().st_size == 0
    if not is_new_file:
        with path.open(encoding="utf-8") as f:
            existing = next(csv.reader(f), [])
        if existing != columns:
            sys.exit(f"{path} has different columns from this version of the tool. "
                     "Rename or move the old file, then run again.")
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        if is_new_file:
            writer.writeheader()
        writer.writerows(rows)


# --- Putting it together ----------------------------------------------------------------

def main() -> None:
    if not os.getenv("OPENAI_API_KEY"):
        sys.exit("No OPENAI_API_KEY found. Add it to your .env file (see .env.example).")
    if not MODEL:
        sys.exit("No OPENAI_MODEL found. Add a current model name to your .env file.")
    if RUNS_PER_PROMPT < 1:
        sys.exit("RUNS_PER_PROMPT must be 1 or more.")

    client = openai.OpenAI(max_retries=5, timeout=120)
    RESULTS_DIR.mkdir(exist_ok=True)
    prompts = pd.read_csv(PROMPTS_FILE)
    watchlist = load_watchlist()

    now = datetime.now(timezone.utc)
    run_date = now.strftime("%Y-%m-%d")
    run_at = now.strftime("%Y-%m-%d %H:%M")
    print(f"Run {run_at} UTC · model: {MODEL} · {RUNS_PER_PROMPT} tries per question\n")

    saved, failed = 0, 0
    for row in prompts.itertuples(index=False):
        print(f"[{row.prompt_id}] {row.prompt}")
        for attempt in range(1, RUNS_PER_PROMPT + 1):
            try:
                answer, model_version = ask(client, row.prompt)
                books = extract_books(client, answer)
            except (openai.AuthenticationError, openai.PermissionDeniedError,
                    openai.NotFoundError, openai.BadRequestError) as error:
                # A wrong key, model name or setting: every other call would fail too.
                sys.exit(f"Stopping: {error}")
            except Exception as error:  # temporary or one-off problems: skip this try only
                print(f"   try {attempt}: skipped ({type(error).__name__}: {error})")
                failed += 1
                continue

            base = {
                "run_date": run_date,
                "run_at": run_at,
                "model": MODEL,
                "model_version": model_version,
                "prompt_id": row.prompt_id,
                "theme": row.theme,
                "attempt": f"{run_at} #{attempt}",  # unique, even with several runs a day
            }
            append_rows(ANSWERS_FILE, ANSWER_COLUMNS, [{
                **base, "prompt": row.prompt, "book_count": len(books), "answer": answer,
            }])
            append_rows(BOOKS_FILE, BOOK_COLUMNS, [
                {**base, "position": i, "title": b.title, "author": b.author,
                 "watched": watched_title(b.title, watchlist)}
                for i, b in enumerate(books, start=1)
            ])
            saved += 1
            print(f"   try {attempt}: {len(books)} books")
        print()

    print(f"Done: {saved} answers saved, {failed} skipped. Results are in '{RESULTS_DIR}'.")
    if saved == 0:
        sys.exit("No answers were saved, so there is nothing to report.")


if __name__ == "__main__":
    main()
