# Text-to-SQL Assistant with a Local LLM

Ask questions about **349,563 New Jersey mortgage applications** in plain English. A small local language model writes the SQL, the query runs on a remote PostgreSQL server, and the model explains the answer in a sentence or two.

```
Question: What is the most common loan denial reason?

--- SQL query ---------------------------------------------------
SELECT dr.denial_reason_name, COUNT(*) AS n FROM application a
JOIN application_denial_reason adr ON a.sequence_number = adr.sequence_number
JOIN denial_reason dr ON adr.denial_reason = dr.denial_reason
GROUP BY dr.denial_reason_name ORDER BY n DESC LIMIT 1;

--- Answer ------------------------------------------------------
The most common denial reason is debt-to-income ratio, cited in 11,821 denied applications.
```

> 📽️ **Demo:** [add a GIF or video link here]

Built as a 3-person team project for CS336 (Principles of Information and Data Management) at Rutgers University, Fall 2026.

---

## How it works

```mermaid
flowchart LR
    A[Plain-English question] --> B[Local LLM<br/>Phi-4-mini 3.8B<br/>writes SQL]
    B --> C[SQL check<br/>one read-only SELECT,<br/>real tables and columns]
    C --> D[SSH to remote server<br/>paramiko]
    D --> E[(PostgreSQL<br/>23-table BCNF database)]
    E --> F[Results table]
    F --> G[Local LLM<br/>explains the answer]
```

1. **Question to SQL.** The model gets a compact prompt containing rules, join patterns, a few worked examples, and every `CREATE TABLE` statement, then writes one PostgreSQL `SELECT`.
2. **Validation.** Plain Python (regex, no LLM) pulls a single `SELECT` out of the model's reply. It rejects anything that would write to the database and checks that every table and column actually exists. If something is wrong, the model gets one retry with the exact problem named.
3. **Execution.** The query is sent over SSH to a script that runs it on PostgreSQL in a **read-only session** with a 30-second timeout and returns at most 50 rows.
4. **Answer.** A second prompt gives the model the question, the SQL and the results, and asks for a short plain-English answer using only the numbers returned.

## Example results

| Question | Answer |
| --- | --- |
| How many mortgages have a loan value greater than the applicant income? | 260,878 |
| What is the average income of owner-occupied applications? | About $159,600 |
| What is the most common loan denial reason? | Debt-to-income ratio (11,821 denied applications) |
| How many applications were denied in each county? | One row per county, e.g. Bergen County: 4,340 |
| Which agency received the most applications? | Department of Housing and Urban Development (196,440) |

## The database

The data is the public [HMDA 2017 New Jersey mortgage dataset](https://www.consumerfinance.gov/data-research/hmda/historic-data/) (one row per loan application, 78 columns). `generate.sql` loads the raw CSV, and `step3.sql` normalizes it into **23 tables in BCNF**:

- **Lookup tables** for every code -> name pair (agency, loan type, denial reason, race, county, and so on)
- **1NF join tables** that replace repeated columns (`applicant_race_1` to `_5`, `denial_reason_1` to `_3`) with one row per value
- **A `location` table** where each distinct combination of census-tract fields gets a generated key (`DENSE_RANK`), so the main `application` table stores only codes and IDs

## Design notes

- **Fitting the schema in a small context window.** All 23 `CREATE TABLE` statements came to about 1,300 tokens. `build_prompt_file.py` strips comments, `NOT NULL`, `DEFAULT` and `CHECK` clauses but keeps keys and `REFERENCES`, so the model still knows how to join. The context window was set to 4,096 tokens.
- **Examples beat rules.** A 3.8B model kept making join mistakes that written rules didn't fix. Adding exact join patterns and four worked question/SQL examples fixed most of them.
- **Safe by design.** The model can only ever run one read-only `SELECT`. Write keywords are blocked in Python, the database session is read-only, and passwords are entered with a hidden prompt and never stored.
- **Testable without dependencies.** `--demo` mode runs the whole question loop with placeholder functions, so the main program could be tested before the SSH and LLM parts were finished.

## Tech stack

Python · PostgreSQL · SQL · llama-cpp-python (Ollama as a backup) · Phi-4-mini-instruct (3.8B, Q4_K_M GGUF) · paramiko (SSH) · psycopg2 · pandas

## Project structure

| File | What it does |
| --- | --- |
| `database_llm.py` | Main program: login, question loop, error handling, `--demo` mode |
| `llm_part.py` | Loads the model, question -> SQL, SQL extraction and schema check, results -> answer |
| `ilab_ssh.py` | Opens the SSH connection and sends a query to the server |
| `ilab_script.py` | Runs one read-only `SELECT` on PostgreSQL and prints the table |
| `build_prompt_file.py` | Builds `prompt_file.txt` from `prompt_rules.txt`, the schema and sample rows |
| `prompt_rules.txt`, `sample_rows.sql` | Rules, join patterns, examples and sample data for the prompt |
| `generate.sql`, `step3.sql` | Load the raw CSV, then build the 23 normalized tables |
| `test_llm.py`, `test_tunnel.py` | Test the LLM on 5 questions, and test the SSH connection |

## How to run

**1. Database (one time).** Load the data into PostgreSQL:

```
psql -d <your_db> -f generate.sql
psql -d <your_db> -f step3.sql
```

`SELECT COUNT(*) FROM application;` should return 349563. Put `ilab_script.py` on the database server in a virtual environment with `pandas` and `psycopg2-binary`.

**2. Laptop.** Python 3.10 or newer:

```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install paramiko pandas huggingface_hub
pip install llama-cpp-python --only-binary=:all: --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
python build_prompt_file.py step3.sql
python database_llm.py
```

The first run downloads the model (about 2.5 GB). To try the question loop without a server or model:

```
python database_llm.py --demo
```
