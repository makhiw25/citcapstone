# Natural-Language-to-SQL Analytics Pipeline (CIT 4823 Capstone)

Natural-language-to-SQL analytics prototype built as part of a 3-person Data Engineering capstone at Eastern Illinois University. Combines **Snowflake**, **dbt**, and a local **Ollama (`llama3.2:3b`)** model for query generation and validation.

## Overview
- **Role:** Pipeline Owner & Live-Demo Lead
- **Stack:** Python, dbt, Snowflake, Ollama (`llama3.2:3b`), SQL
- **Highlights:**
  - Configured project profiles and resolved programmatic access-token authentication/MFA issues for Snowflake connectivity.
  - Implemented query safety rails to validate generated SQL before execution.
  - Delivered a live, slide-free spoken technical walkthrough (95% presentation score).

## Project Structure (Example)
- `nl_to_sql.py` — Natural-language-to-SQL workflow and safety checks
- `hello_ai.py` — Local model connectivity sanity check
- `capstone.sql` — Verification queries for Snowflake row/table counts
