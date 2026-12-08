# The Algorithm's TBR

**More and more readers ask AI what to read next. So what's on the algorithm's TBR, and whose books are missing from it?**

The Algorithm's TBR ("to be read" list) is a small, free tool that asks ChatGPT the kinds of questions real readers ask, records every book it recommends, and tracks how those recommendations change over time.

It is built for authors, small publishers, librarians, booksellers and researchers who want to see how visible books are when people ask AI for recommendations. You can use it for any genre or set of books by editing two CSV files.

## What it measures

For each run, the tool reports:

| Measure | What it tells you |
| --- | --- |
| **Visibility** | The share of ChatGPT's answers that mention a book |
| **Position** | Where in the list a book usually appears (1 = first) |
| **Concentration** | How much of all recommendations go to the 10 most-mentioned books. A high number means AI keeps recommending the same few titles |
| **Consistency** | How similar answers are when the same question is asked again |
| **Watch list** | How the books you care about are doing, and the change since the last run |

## How it works

1. **Ask.** Each question in `prompts.csv` is sent to ChatGPT through the OpenAI API. Each question is asked several times, because AI answers vary from one try to the next. One answer is a snapshot; several answers show a pattern.
2. **Extract.** Each answer is turned into a structured list of books (title and author) using structured outputs.
3. **Match.** Books on your watch list (`my_books.csv`) are flagged.
4. **Save.** Results are added to `results/answers.csv` and `results/books.csv`, stamped with the date. Old rows are never overwritten, so you build up a history. The report covers the latest day and compares it with the previous one.
5. **Report.** `report.py` writes a readable summary and a chart to `reports/latest.md`.

## Quick start

You need Python 3.10 or newer and an [OpenAI API key](https://platform.openai.com/api-keys). A full run of the example questions costs a few pence with a small model.

```bash
pip install -r requirements.txt
cp .env.example .env    # then open .env and paste in your API key and model name
python tbr.py           # asks the questions and saves the results
python report.py        # writes reports/latest.md
```

## Run it automatically

The repository includes a GitHub Actions workflow (`.github/workflows/daily-run.yml`) that runs the tool every day at 06:17 UTC and saves the results back to the repository. Daily runs build a detailed picture quickly; to run less often, change the `cron` line in the workflow (for example `17 6 * * 1` for every Monday). If no API key has been added, the workflow skips itself, so a copy without a key never fails.

1. In your repository, go to **Settings > Secrets and variables > Actions**.
2. Under **Secrets**, add `OPENAI_API_KEY` with your key.
3. Under **Variables**, add `OPENAI_MODEL` with a current model name, and optionally `RUNS_PER_PROMPT` (default 5).
4. To run it straight away, go to the **Actions** tab, choose **Daily Algorithm's TBR run** and press **Run workflow**.

## Tests

The tests check title matching, saving, and a full run with a simulated ChatGPT, so they need no API key and cost nothing:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Make it your own

- **Change the questions:** edit `prompts.csv`. Keep the same `prompt_id` for a question you want to track over time.
- **Track your own books:** edit `my_books.csv`.
- **Change the genre:** the questions are the only genre-specific part. Swap them for romance, crime, non-fiction or anything else.

## Limitations

- **API answers are not app answers.** ChatGPT in the app can use memory, personalisation and web search. The API gives a cleaner, more comparable baseline, but it is not exactly what any one reader sees.
- **Models change.** Each row records the exact model version that answered (`model_version`). When OpenAI updates a model, recommendations may shift. That shift is part of what this tool is designed to capture.
- **Extraction can make mistakes.** Book lists are extracted by the model itself. Spot-check `answers.csv` against `books.csv` now and then.
- **Title matching is simple.** Watch-list matching ignores case, accents, punctuation and a leading "The", and looks for the whole title as words (so "Six of Crows (Six of Crows #1)" matches, but "Legend" does not match "Legendborn"). A book recommended only by its series name, or by a very different title, may not match.
- **Privacy.** Requests are sent with `store=False`, so OpenAI is asked not to keep the responses for later retrieval.

## About

Built by [Dr Ikram Belaid](https://www.linkedin.com/in/ikram-belaid-phd-929856115/), who researches how AI shapes which books readers discover. PhD in Information Studies (Publishing), University College London.

Licensed under the MIT License: free to use, change and share.
