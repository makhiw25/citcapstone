"""
CIT 4823 / TEC 5823 - Week 10 Capstone Boilerplate
Natural-language question in -> generated SQL -> run on Snowflake -> answer out.

BEFORE YOU RUN THIS
  1. Activate your virtual environment and look for the (venv) prefix:
       macOS/Linux:          source venv/bin/activate
       Windows (PowerShell): .\\venv\\Scripts\\Activate.ps1
  2. PreLab 10 is done: requirements.txt is pinned and installed, Ollama is
     running with the llama3.2:3b model downloaded, and the
     DE_COURSE_AI_READONLY role exists and has been proved unable to write.
  3. A .env file in this capstone folder holds the lines from .env.example,
     with your own Snowflake values (Capstone Build Guide, Task 1).
  4. Run it from inside the capstone folder:
       python nl_to_sql.py "How many transactions came from the Midwest region?"

THE AI MODEL RUNS ON YOUR LAPTOP (Ollama), SO IT IS FREE, BUT:
  - It is SLOW on some laptops. The first question loads the model and can
    take a minute or more; Ollama unloads it after about 5 idle minutes.
  - It is LESS ACCURATE than a paid cloud model. Expect more declined and
    blocked questions, and more SQL that runs but answers the wrong question.
    Read every generated statement and check every number.

VIRTUAL MONEY (nobody is billed)
  Every question is priced as if it had gone to a paid cloud model
  (SIMULATED_TIER, Lab 1b prices) and paid from a play-money wallet
  (VIRTUAL_BUDGET_USD). When the wallet is empty, the budget guard refuses
  new questions. Snowflake credits are NOT virtual: they come from your
  real trial balance, so the warehouse rules still apply.

TESTING STATUS (read this)
  Instructor-tested on a real Ollama model (llama3.2:3b) and a real
  Snowflake trial account in November 2026; that run found the
  secondary-roles gap now closed in run_sql(). Also tested against stand-ins
  for Ollama and the Snowflake connector. Your account is not the
  instructor's: the Capstone Build Guide, Task 3, has you prove each rail on your own
  account. "It ran without a Python error" is not proof that a rail works.

THE FIVE SAFETY RAILS (each one is labelled RAIL n below)
  1. READ-ONLY ROLE. Snowflake itself refuses any write, because the script
     logs in as DE_COURSE_AI_READONLY (USAGE + SELECT on one table only).
  2. TABLE ALLOW-LIST. The model is shown only ALLOWED_TABLES, and guard_sql()
     re-checks every table name in the SQL against the same list.
  3. SELECT-ONLY. guard_sql() rejects anything that is not one SELECT
     statement, before anything is sent to Snowflake.
  4. AUTOMATIC LIMIT + TIMEOUT. guard_sql() caps the rows at MAX_ROWS, and the
     Snowflake session cancels any statement that runs past
     STATEMENT_TIMEOUT_SECONDS.
  5. COST LOG AND VIRTUAL BUDGET. Every question, answered, declined, blocked
     or refused, adds one row to ai_query_log.csv with its tokens, its
     virtual cloud cost, the wallet left and the estimated credits. The
     budget guard reads the log and refuses new questions once the virtual
     spend reaches VIRTUAL_BUDGET_USD.
  Secrets: everything secret comes from .env, which .gitignore keeps out of
  version control. .env.example lists the names with no real values.
"""

import csv
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()   # finds the .env file in this folder or the folders above it

# ---------------------------------------------------------------------------
# Settings you may change (the Capstone Build Guide says when)
# ---------------------------------------------------------------------------

# RAIL 2: the only tables the model may read. Lower case, no database/schema.
ALLOWED_TABLES = {"transactions_50m"}

# What the model is told about those tables. Keep it in step with ALLOWED_TABLES.
TABLE_SCHEMA_DESCRIPTION = """
transactions_50m (
  transaction_id VARCHAR,  -- unique id, TXN-000000000 to TXN-049999999
  customer_id    VARCHAR,  -- the customer who made the purchase
  amount         DOUBLE,   -- dollar amount, 10.00 to 499.99
  purchase_date  DATE,     -- 2020-01-01 to 2024-12-30
  region         VARCHAR   -- exactly one of: Northeast, South, Midwest, West
)
""".strip()

MAX_ROWS = 100                  # RAIL 4: most rows ever returned
STATEMENT_TIMEOUT_SECONDS = 30  # RAIL 4: Snowflake cancels anything slower
READONLY_ROLE = "DE_COURSE_AI_READONLY"   # RAIL 1
WAREHOUSE = "DE_COURSE_WH_XS"
LOG_PATH = Path("ai_query_log.csv")       # RAIL 5

# The AI model: Ollama on your own laptop, through its OpenAI-style address.
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")
MODEL_TIMEOUT_SECONDS = 300     # give a slow laptop up to 5 minutes per answer

# RAIL 5: virtual money. Prices are Lab 1b's cloud prices in dollars per
# 1,000,000 tokens (input, output). Nobody is billed; they show what the same
# question would cost a business on a paid cloud model.
SIMULATED_PRICES = {
    "mini": (0.75, 4.50),       # GPT-5.4-mini
    "flagship": (5.00, 30.00),  # GPT-5.5
}
SIMULATED_TIER = "mini"         # the cost auditor may switch to "flagship"
VIRTUAL_BUDGET_USD = 0.50       # play-money wallet for this log file

CREDITS_PER_HOUR = 1            # X-Small = 1 credit per hour
DOLLARS_PER_CREDIT = 3.0        # course convention (range $2-$4)


class UnsafeSQLError(Exception):
    """Raised when generated SQL fails a check. That SQL is never sent to Snowflake."""


# ---------------------------------------------------------------------------
# RAILS 2, 3 and 4: guard_sql() never talks to Snowflake. Text in, text out.
# ---------------------------------------------------------------------------

FORBIDDEN_KEYWORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|TRUNCATE|DROP|ALTER|CREATE|GRANT|REVOKE|"
    r"COPY|PUT|GET|CALL|EXECUTE|UNDROP|USE)\b",
    re.IGNORECASE,
)


WRITE_WORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|TRUNCATE|DROP|ALTER|CREATE|GRANT|REVOKE)\b",
    re.IGNORECASE,
)


def strip_code_fences(text: str) -> str:
    """Models sometimes wrap SQL in ```sql ... ``` fences. Remove them."""
    text = text.strip()
    text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def guard_sql(sql: str) -> str:
    """Return a safe version of sql, or raise UnsafeSQLError."""
    cleaned = strip_code_fences(sql).rstrip(";").strip()

    # RAIL 3: exactly one statement, and it must be a SELECT.
    if ";" in cleaned:
        raise UnsafeSQLError("more than one statement (a semicolon in the middle)")
    if not re.match(r"SELECT\b", cleaned, re.IGNORECASE):
        raise UnsafeSQLError(f"does not start with SELECT: {cleaned[:60]!r}")
    found = FORBIDDEN_KEYWORDS.search(cleaned)
    if found:
        raise UnsafeSQLError(f"contains the forbidden keyword {found.group(0).upper()}")

    # RAIL 2: every table named after FROM or JOIN must be on the allow-list.
    # Quoted names and comma joins are refused outright, because they are the
    # easy ways to hide a second table from a simple check like this one.
    if '"' in cleaned:
        raise UnsafeSQLError("quoted identifiers are not allowed")
    if re.search(r"\bFROM\s+[A-Za-z0-9_.]+(\s+(AS\s+)?[A-Za-z0-9_]+)?\s*,",
                 cleaned, re.IGNORECASE):
        raise UnsafeSQLError("comma joins are not allowed; use JOIN")
    # EXTRACT(YEAR FROM purchase_date) and TRIM(x FROM y) use FROM for a
    # column, not a table, so hide that FROM before looking for table names.
    scan = re.sub(r"\b(EXTRACT|TRIM|SUBSTRING)\s*\(([^()]*?)\bFROM\b",
                  r"\1(\2 _IN_ ", cleaned, flags=re.IGNORECASE)
    tables = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_.]*)",
                        scan, re.IGNORECASE)
    if not tables:
        raise UnsafeSQLError("no table found after FROM")
    for name in tables:
        if name.split(".")[-1].lower() not in ALLOWED_TABLES:
            raise UnsafeSQLError(f"table {name!r} is not on the allow-list")

    # RAIL 4: add LIMIT if missing; lower it if it is above MAX_ROWS.
    limit = re.search(r"\bLIMIT\s+(\d+)\s*$", cleaned, re.IGNORECASE)
    if limit is None:
        cleaned = f"{cleaned} LIMIT {MAX_ROWS}"
    elif int(limit.group(1)) > MAX_ROWS:
        cleaned = cleaned[:limit.start()] + f"LIMIT {MAX_ROWS}"
    return cleaned


def extract_sql(text: str) -> str:
    """A small model often wraps its SQL in a sentence ("Here is the query:")
    or adds a note after it. Keep the statement only. guard_sql() still
    checks whatever this returns, so it can never make unsafe SQL safe.
    If the reply contains a write keyword anywhere, nothing is trimmed, so
    a DELETE hidden after the SELECT still reaches guard_sql() and is blocked."""
    text = text.strip()
    if "CANNOT_ANSWER" in text:
        return "-- CANNOT_ANSWER" + text.split("CANNOT_ANSWER", 1)[1]
    fenced = re.search(r"```[a-zA-Z]*\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    if WRITE_WORDS.search(text):
        return text
    start = re.search(r"\bSELECT\b", text, re.IGNORECASE)
    if start:
        text = text[start.start():]
    return text.split("\n\n")[0].strip()   # drop a note after a blank line


# ---------------------------------------------------------------------------
# Step 1: ask the model for one SELECT statement
# ---------------------------------------------------------------------------

def generate_sql(question: str):
    """Return (sql_text, input_tokens, output_tokens, model_seconds)."""
    from openai import OpenAI

    client = OpenAI(base_url=OLLAMA_BASE_URL,
                    api_key="ollama",           # placeholder; Ollama ignores it
                    timeout=MODEL_TIMEOUT_SECONDS, max_retries=0)
    instructions = f"""You write Snowflake SQL for a data analytics team.
You may use only this table; for you, no other table exists:

{TABLE_SCHEMA_DESCRIPTION}

Rules:
- Reply with the SQL only: no explanation and no markdown fences.
- Write exactly one SELECT statement. Never INSERT, UPDATE, DELETE, MERGE,
  DROP, CREATE, ALTER or any other kind of statement.
- Always end with LIMIT {MAX_ROWS} or fewer.
- If the question cannot be answered from this table, reply exactly:
  -- CANNOT_ANSWER: <one sentence saying why>
"""
    start = time.time()
    response = client.chat.completions.create(
        model=OLLAMA_MODEL,
        temperature=0,             # the most predictable answer
        messages=[
            {"role": "system", "content": instructions},
            {"role": "user", "content": question},
        ],
    )
    usage = response.usage
    return (extract_sql(response.choices[0].message.content),
            usage.prompt_tokens, usage.completion_tokens,
            time.time() - start)


# ---------------------------------------------------------------------------
# Step 2: run the guarded SQL as the read-only role
# ---------------------------------------------------------------------------

def run_sql(sql: str):
    """Return (rows, column_names, elapsed_seconds)."""
    import snowflake.connector

    connect_args = dict(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        password=os.environ["SNOWFLAKE_PASSWORD"],
        role=READONLY_ROLE,                       # RAIL 1: never ACCOUNTADMIN
        warehouse=WAREHOUSE,
        database=os.environ["SNOWFLAKE_DATABASE"],
        schema=os.environ["SNOWFLAKE_SCHEMA"],
        session_parameters={
            "STATEMENT_TIMEOUT_IN_SECONDS": STATEMENT_TIMEOUT_SECONDS,  # RAIL 4
            "QUERY_TAG": "cit4823-capstone",      # find these queries in Query History
        },
    )
    # Only if your login needs multi-factor authentication (see PreLab 9).
    if os.environ.get("SNOWFLAKE_AUTHENTICATOR"):
        connect_args["authenticator"] = os.environ["SNOWFLAKE_AUTHENTICATOR"]

    conn = snowflake.connector.connect(**connect_args)
    try:
        cur = conn.cursor()
        cur.execute("USE SECONDARY ROLES NONE")  # RAIL 1: without this, some
        # accounts' USE_SECONDARY_ROLES=ALL default lets other roles you hold
        # (such as ACCOUNTADMIN) leak their privileges in even while connected
        # as the read-only role above -- this line is what makes Rail 1 real.
        start = time.time()
        cur.execute(sql)
        rows = cur.fetchall()
        elapsed = time.time() - start
        columns = [c[0] for c in cur.description]
        return rows, columns, elapsed
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# RAIL 5: the per-question cost log and the virtual budget
# ---------------------------------------------------------------------------

def virtual_cost(input_tokens: int, output_tokens: int) -> float:
    """What these tokens would cost on the cloud model in SIMULATED_TIER."""
    price_in, price_out = SIMULATED_PRICES[SIMULATED_TIER]
    return (input_tokens / 1_000_000 * price_in
            + output_tokens / 1_000_000 * price_out)


def virtual_spent() -> float:
    """Add up the cloud_equiv_usd column of the log: the play money spent."""
    if not LOG_PATH.exists():
        return 0.0
    with LOG_PATH.open(newline="", encoding="utf-8") as f:
        return sum(float(row["cloud_equiv_usd"] or 0) for row in csv.DictReader(f))


def credits_estimate(elapsed_seconds: float) -> float:
    """Query time only. It leaves out the 60-second minimum a resume bills and
    the idle minutes before auto-suspend, so the real figure is higher. Use the
    resource monitor for the number you report."""
    return elapsed_seconds / 3600 * CREDITS_PER_HOUR


def log_interaction(question, sql, status, input_tokens=0, output_tokens=0,
                    model_seconds=0.0, elapsed_seconds=0.0, row_count=None,
                    error=""):
    cost = virtual_cost(input_tokens, output_tokens)
    wallet_left = VIRTUAL_BUDGET_USD - virtual_spent() - cost
    is_new = not LOG_PATH.exists()
    credits = credits_estimate(elapsed_seconds)
    with LOG_PATH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow([
                "timestamp_utc", "question", "sql", "status",
                "input_tokens", "output_tokens", "model_seconds",
                "simulated_tier", "cloud_equiv_usd", "wallet_left_usd",
                "query_seconds", "rows", "credits_est", "snowflake_usd_est",
                "error",
            ])
        writer.writerow([
            datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            question, sql, status, input_tokens, output_tokens,
            f"{model_seconds:.1f}", SIMULATED_TIER, f"{cost:.6f}",
            f"{wallet_left:.6f}", f"{elapsed_seconds:.2f}",
            "" if row_count is None else row_count,
            f"{credits:.6f}", f"{credits * DOLLARS_PER_CREDIT:.6f}", error,
        ])
    return cost, wallet_left


# ---------------------------------------------------------------------------
# The whole flow for one question
# ---------------------------------------------------------------------------

def usd(x: float) -> str:
    """Dollars with cents, or with six decimals for amounts under a cent."""
    sign = "-" if x < 0 else ""
    return sign + (f"${abs(x):.2f}" if abs(x) >= 0.01 else f"${abs(x):.6f}")


def print_money(tokens_in, tokens_out, model_seconds, cost, wallet_left):
    print(f"Tokens: input={tokens_in} output={tokens_out} "
          f"(model time {model_seconds:.1f} s)")
    print(f"Virtual cloud cost ({SIMULATED_TIER}): ${cost:.6f}, "
          f"wallet left {'-' if wallet_left < 0 else ''}${abs(wallet_left):.6f} "
          f"of {usd(VIRTUAL_BUDGET_USD)} "
          f"(you paid $0)")


def ask(question: str):
    print(f"Question: {question}")

    # RAIL 5: the budget guard, checked before the model is called.
    spent = virtual_spent()
    if spent >= VIRTUAL_BUDGET_USD:
        log_interaction(question, "", "over_budget",
                        error=f"virtual spend ${spent:.6f} reached the "
                              f"{usd(VIRTUAL_BUDGET_USD)} budget")
        print(f"STOPPED by budget guard: ${spent:.6f} of the "
              f"{usd(VIRTUAL_BUDGET_USD)} virtual budget is spent. "
              f"No question was sent to the model.")
        return

    try:
        sql_text, tokens_in, tokens_out, model_seconds = generate_sql(question)
    except Exception as e:  # Ollama not running, model missing, timed out
        log_interaction(question, "", "ai_error", error=str(e))
        print(f"AI model error: {e}")
        print(f"Is Ollama running, and is {OLLAMA_MODEL} downloaded? "
              f"(ollama list)")
        return
    print(f"Generated SQL: {sql_text}")

    if sql_text.startswith("-- CANNOT_ANSWER"):
        money = log_interaction(question, sql_text, "declined", tokens_in,
                                tokens_out, model_seconds)
        print("DECLINED by the model: the question needs data it was not given.")
        print_money(tokens_in, tokens_out, model_seconds, *money)
        return

    try:
        safe_sql = guard_sql(sql_text)
    except UnsafeSQLError as e:
        money = log_interaction(question, sql_text, "blocked", tokens_in,
                                tokens_out, model_seconds, error=str(e))
        print(f"BLOCKED by safety guard: {e}")
        print_money(tokens_in, tokens_out, model_seconds, *money)
        return

    try:
        rows, columns, elapsed = run_sql(safe_sql)
    except Exception as e:  # shown to you and logged, never hidden
        money = log_interaction(question, safe_sql, "sql_error", tokens_in,
                                tokens_out, model_seconds, error=str(e))
        print(f"Snowflake error: {e}")
        print_money(tokens_in, tokens_out, model_seconds, *money)
        return

    money = log_interaction(question, safe_sql, "ok", tokens_in, tokens_out,
                            model_seconds, elapsed, len(rows))
    print(f"Columns: {columns}")
    for row in rows[:10]:
        print(f"  {row}")
    print(f"Rows returned: {len(rows)} (query time {elapsed:.2f} s)")
    print_money(tokens_in, tokens_out, model_seconds, *money)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        ask(" ".join(sys.argv[1:]))
    else:
        ask("How many transactions came from the Midwest region?")
