# CIT 4823 / TEC 5823 - Week 10 Capstone Boilerplate

Question in plain English -> SQL written by an AI model on your own laptop
(Ollama, `llama3.2:3b`) -> checked by five safety rails -> run on Snowflake as a
read-only role -> answer out. Every question is priced in **virtual money**
(what a paid cloud model would charge) and logged to `ai_query_log.csv`. Your
capstone team builds on this for the Week 11 live demo. The Week 10 Capstone
Build Guide walks you through it step by step.

## Free, but slow and less accurate

- **You pay nothing for the AI part.** The model runs on your laptop: no account,
  no key, no card. Nothing you type leaves your laptop.
- **It can be slow.** Speed depends on your laptop. The first question loads the
  model and can take a minute or more; Ollama unloads it after about 5 idle
  minutes, so ask a warm-up question before a demo.
- **It is less accurate than a paid cloud model.** Expect more declined and
  blocked questions, and more SQL that runs but answers the wrong question.
  Read every generated statement and check every number.
- **Snowflake credits are real.** Only the AI cost is virtual. The warehouse
  rules (suspend when you finish) still apply.

## Virtual money: how the wallet works

| Setting in `nl_to_sql.py` | Default | What it does |
|---|---|---|
| `SIMULATED_PRICES` | Mini $0.75 / $4.50, Flagship $5.00 / $30.00 per 1,000,000 tokens | Lab 1b's cloud prices |
| `SIMULATED_TIER` | `"mini"` | Which price each question is charged at |
| `VIRTUAL_BUDGET_USD` | `0.50` | The play-money wallet for this log file |

Each row of the log records the question's tokens, its `cloud_equiv_usd` and the
`wallet_left_usd` after it. Before every question the **budget guard** adds up
`cloud_equiv_usd` in the log; once that reaches `VIRTUAL_BUDGET_USD` it refuses to
call the model and prints `STOPPED by budget guard`. The check happens before
each question, so the question that crosses the line is still answered and the
wallet can end slightly below zero; the next one is refused. Nobody is billed.

## Testing status

Instructor-tested on a real Ollama model (llama3.2:3b) and a real Snowflake
trial account in November 2026: a normal question, the deliberate DELETE
question (declined by the model), the row limit, the budget guard, the guard
tests in a Python shell, and five questions of the instructor's own. That run
found the secondary-roles gap described under the five rails, now closed in
`run_sql()`. Before release the code was also tested against stand-ins for
Ollama and the Snowflake connector (good and bad SQL, hidden second statements,
Ollama not running, the Flagship tier).

Your account is not the instructor's: prove each rail on your own account
(Capstone Build Guide, Task 3) before you rely on it.

## Files

| File | What it is |
|---|---|
| `nl_to_sql.py` | The boilerplate. The docstring at the top lists the five rails. |
| `.env.example` | The setting names, with no real values. Copy it to `.env` in this folder. |
| `.gitignore` | Keeps `.env` and `ai_query_log.csv` out of version control. |
| `README.md` | This file. |

## Setup (short form; the Build Guide has every click)

1. Activate the venv and look for `(venv)`:
   - macOS/Linux: `source venv/bin/activate`
   - Windows (PowerShell): `.\venv\Scripts\Activate.ps1`
2. PreLab 10 is done: `requirements.txt` pinned and installed, Ollama running
   with `llama3.2:3b` downloaded, and `DE_COURSE_AI_READONLY` exists and cannot
   write.
3. Copy `.env.example` to a new file named `.env` in this `capstone` folder and
   fill in your own Snowflake values.
4. From inside the `capstone` folder:
   `python nl_to_sql.py "How many transactions came from the Midwest region?"`

No new packages: `openai`, `python-dotenv` and `snowflake-connector-python` are
already pinned in `requirements.txt` by PreLab 10. The `openai` package is only
the messenger: it talks to Ollama on your laptop, not to OpenAI.

## The five rails, and how to prove each one

| Rail | Where in the code | How to prove it on your account |
|---|---|---|
| 1. Read-only role | `run_sql()` logs in as `DE_COURSE_AI_READONLY` and runs `USE SECONDARY ROLES NONE` first | PreLab 10 Step 10 (with secondary roles off) showed this role cannot DELETE. |
| 2. Table allow-list | `ALLOWED_TABLES` and `guard_sql()` | In a Python shell, `guard_sql("SELECT * FROM customers")` raises `UnsafeSQLError`. |
| 3. SELECT-only | `guard_sql()` | Ask the deliberate DELETE question; the output says `DECLINED` or `BLOCKED by safety guard`. |
| 4. LIMIT and timeout | `MAX_ROWS`, `STATEMENT_TIMEOUT_SECONDS` | Ask for "every transaction in the West"; no more than 100 rows come back. |
| 5. Cost log and virtual budget | `log_interaction()`, `virtual_spent()` | `ai_query_log.csv` has one row per question; with `VIRTUAL_BUDGET_USD = 0.0001` the next question prints `STOPPED by budget guard`. |

**A gotcha that can make Rail 1 look broken:** some Snowflake accounts default
the session parameter `USE_SECONDARY_ROLES` to `ALL`. That lets every other
role you hold -- including `ACCOUNTADMIN` -- leak its privileges in even while
`DE_COURSE_AI_READONLY` is the active role, so a DELETE can succeed when it
should be refused. `run_sql()` already issues `USE SECONDARY ROLES NONE` right
after connecting to close this gap; if you ever modify the connection
logic, keep that line.

## Known limits (say them on demo day; do not hide them)

- `cloud_equiv_usd` is an estimate. Ollama counts tokens with llama3.2's own
  tokenizer, which splits text a little differently from a cloud model's, and it
  may count fewer input tokens when it reuses part of an earlier prompt.
- `credits_est` in the log counts query time only. It leaves out the 60-second
  minimum each warehouse resume bills and the idle minutes before auto-suspend,
  so the real cost is higher. Report credits from `DE_COURSE_MONITOR` (END minus
  START), and use the log for tokens and virtual dollars.
- The guard is deliberately strict: it refuses `WITH` queries, quoted names and
  comma joins, and any SQL containing a word such as DELETE or USE, even inside a
  string. A refused good question is a safe failure; rephrase it.
- The rails stop unsafe SQL. They do not stop **valid-looking but wrong** SQL (a
  wrong filter, a wrong definition of revenue). Only checking the SQL catches that,
  and a small local model writes more of it than a cloud model would.
