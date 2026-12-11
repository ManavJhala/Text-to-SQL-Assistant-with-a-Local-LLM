"""
Person B: local LLM part of CS336 Project 3.

Shared interface (from the team plan; Person C imports these into database_llm.py):
    load_llm() -> llama_cpp.Llama
    question_to_sql(llm, question: str) -> str
    answer_from_results(llm, question: str, sql: str, results: str) -> str

Model: Phi-4-mini-instruct (3.8B parameters), GGUF Q4_K_M (~2.5 GB),
run with llama-cpp-python.

Sources / citations:
  - llama-cpp-python docs (Llama, Llama.from_pretrained, __call__ completion API):
    https://llama-cpp-python.readthedocs.io/en/latest/api-reference/
  - Phi-4-mini chat format (<|system|>...<|end|><|user|>...<|end|><|assistant|>):
    https://huggingface.co/microsoft/Phi-4-mini-instruct
  - GGUF file: https://huggingface.co/unsloth/Phi-4-mini-instruct-GGUF
"""

import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROMPT_FILE = HERE / "prompt_file.txt"

# Set LLM_MODEL_PATH to a .gguf you already downloaded to skip the Hugging Face download.
MODEL_PATH = os.environ.get("LLM_MODEL_PATH")
MODEL_REPO = "unsloth/Phi-4-mini-instruct-GGUF"
MODEL_FILE = "Phi-4-mini-instruct-Q4_K_M.gguf"

N_CTX = 4096            # schema is ~1,300 tokens, so 2048 is too tight
MAX_SQL_TOKENS = 300
MAX_ANSWER_TOKENS = 150
MAX_RESULT_ROWS = 20    # rows passed to the second prompt


# --------------------------------------------------------------------------
# 1. Load the model
# --------------------------------------------------------------------------
OLLAMA_MODEL = "phi4-mini"   # same Phi-4-mini 3.8B model, served by Ollama


class OllamaLLM:
    """Fallback when llama-cpp-python can't be installed: the same Phi-4-mini model
    run through Ollama (https://ollama.com, Python client docs:
    https://github.com/ollama/ollama-python). Called exactly like a llama_cpp.Llama:
    llm(prompt, max_tokens=..., temperature=..., stop=[...]) -> {"choices": [{"text": ...}]}"""

    def __init__(self, model: str = OLLAMA_MODEL):
        import ollama
        self.client = ollama.Client()
        self.model = model

    def __call__(self, prompt, max_tokens=256, temperature=0.0, stop=None):
        resp = self.client.generate(
            model=self.model,
            prompt=prompt,
            raw=True,   # send our prompt as-is (it already has Phi-4's chat tokens)
            options={"temperature": temperature, "num_predict": max_tokens,
                     "stop": stop or [], "num_ctx": N_CTX, "seed": 0},
        )
        return {"choices": [{"text": resp["response"]}]}


def load_llm():
    """Load Phi-4-mini once. Uses llama-cpp-python (first run downloads ~2.5 GB from
    Hugging Face). If llama-cpp-python isn't installed, or LLM_BACKEND=ollama is set,
    uses Ollama instead."""
    use_ollama = os.environ.get("LLM_BACKEND", "").lower() == "ollama"
    if not use_ollama:
        try:
            from llama_cpp import Llama  # imported here so the string functions work without it
        except ImportError:
            use_ollama = True
    if use_ollama:
        return OllamaLLM()

    settings = dict(
        n_ctx=N_CTX,
        n_gpu_layers=-1,   # use the Mac GPU (Metal) for every layer; ignored on CPU-only builds
        seed=0,
        verbose=False,
    )
    if MODEL_PATH:
        return Llama(model_path=MODEL_PATH, **settings)
    return Llama.from_pretrained(repo_id=MODEL_REPO, filename=MODEL_FILE, **settings)


def _load_prompt_file() -> str:
    if not PROMPT_FILE.exists():
        raise FileNotFoundError(
            f"{PROMPT_FILE} not found. Build it with: python3 build_prompt_file.py step3.sql"
        )
    return PROMPT_FILE.read_text().strip()


# --------------------------------------------------------------------------
# 2. First prompt: question -> SQL
# --------------------------------------------------------------------------
def build_sql_prompt(question: str) -> str:
    """Instructions + schema (prompt_file.txt) + question, ending in ```sql
    (professor's tip: the model then starts writing SQL immediately)."""
    return (
        "<|system|>" + _load_prompt_file() + "<|end|>"
        "<|user|>Question: " + question.strip() + "\n"
        "Write one PostgreSQL SELECT query that answers the question.<|end|>"
        "<|assistant|>```sql\n"
    )


_SQL_STOP = ["```", "<|end|>", "<|user|>", "<|assistant|>"]


def _generate_sql(llm, prompt: str, temperature: float) -> str:
    out = llm(prompt, max_tokens=MAX_SQL_TOKENS, temperature=temperature, stop=_SQL_STOP)
    return out["choices"][0]["text"]


def question_to_sql(llm, question: str) -> str:
    """Returns exactly one SELECT statement ending in ';', nothing else.
    Raises ValueError if the model's reply contains no usable SELECT."""
    prompt = build_sql_prompt(question)
    sql, last_reply = None, ""
    # Greedy first; if no SELECT could be extracted, one retry with a little randomness.
    for temperature in (0.0, 0.3):
        last_reply = _generate_sql(llm, prompt, temperature)
        try:
            sql = extract_sql(last_reply)
            break
        except ValueError:
            continue
    if sql is None:
        raise ValueError("The model did not return a usable SELECT query. Reply was:\n" + last_reply)

    # Schema check (plain string processing): if the query uses a table or column that
    # isn't in prompt_file.txt, ask the model once more, naming the exact problem.
    problems = find_schema_problems(sql, load_schema())
    if problems:
        fix_prompt = build_sql_prompt(
            question
            + "\n\nA previous attempt was wrong: " + " ".join(problems)
            + " Use only the JOIN PATTERNS and columns listed in the schema."
        )
        try:
            fixed = extract_sql(_generate_sql(llm, fix_prompt, 0.0))
            if len(find_schema_problems(fixed, load_schema())) < len(problems):
                sql = fixed
        except ValueError:
            pass
    return sql


# --------------------------------------------------------------------------
# Schema check helpers (string processing only)
# --------------------------------------------------------------------------
_SQL_WORDS = {
    "on", "where", "join", "inner", "left", "right", "full", "outer", "cross", "group",
    "order", "limit", "having", "union", "as", "using", "natural", "offset", "and", "or",
}


def load_schema() -> dict:
    """{table: set(columns)} parsed from the CREATE TABLE lines in prompt_file.txt."""
    schema = {}
    if not PROMPT_FILE.exists():
        return schema
    for m in re.finditer(r"CREATE TABLE ([\w\"]+) \((.*)\);", PROMPT_FILE.read_text()):
        table = m.group(1).strip('"').lower()
        cols = set()
        for item in m.group(2).split(","):
            word = item.strip().split(" ")[0].strip('"').lower()
            if word and word not in ("primary", "foreign", "unique", "key"):
                cols.add(word)
        schema[table] = cols
    return schema


def find_schema_problems(sql: str, schema: dict) -> list:
    """List of human-readable problems: unknown tables, or alias.column that doesn't exist."""
    if not schema:
        return []
    problems, aliases = [], {}
    body = re.sub(r"'[^']*'", "''", sql)
    for m in re.finditer(r"\b(?:from|join)\s+(\w+)(?:\s+(?:as\s+)?(\w+))?", body, re.IGNORECASE):
        table = m.group(1).lower()
        if table not in schema:
            problems.append(f"Table {table} does not exist.")
            continue
        aliases[table] = table
        alias = (m.group(2) or "").lower()
        if alias and alias not in _SQL_WORDS:
            aliases[alias] = table
    for alias, col in re.findall(r"\b(\w+)\.(\w+)\b", body):
        table = aliases.get(alias.lower())
        if table and col.lower() not in schema[table]:
            problems.append(
                f"Column {col} is not in table {table} "
                f"(its columns are: {', '.join(sorted(schema[table]))})."
            )
    return list(dict.fromkeys(problems))


# --------------------------------------------------------------------------
# 3. Plain string processing: pull one SELECT out of the model's text
# --------------------------------------------------------------------------
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|merge|call)\b",
    re.IGNORECASE,
)


def _cut_at_first_semicolon(text: str) -> str:
    """Return text up to (not including) the first ';' that is not inside quotes."""
    in_single = in_double = False
    for i, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ";" and not in_single and not in_double:
            return text[:i]
    return text


def extract_sql(text: str) -> str:
    """Find the first SELECT (or WITH ... SELECT) in the text and return it as
    a single line ending in ';'. No LLM involved, just regex and splitting."""
    text = re.sub(r"<\|[^|>]*\|>", " ", text)              # chat tokens like <|end|>
    text = re.sub(r"```(?:sql|postgresql)?", " ", text, flags=re.IGNORECASE)  # code fences
    text = re.sub(r"--[^\n]*", " ", text)                   # SQL line comments

    start = re.search(r"\b(with|select)\b", text, re.IGNORECASE)
    if not start:
        raise ValueError("no SELECT found")
    sql = text[start.start():]

    cut = _cut_at_first_semicolon(sql)
    if cut == sql:
        # Model stopped without ';' -> stop at the first blank line (prose usually follows it).
        cut = re.split(r"\n\s*\n", sql, maxsplit=1)[0]
    sql = " ".join(cut.split())                              # one line, single spaces

    if not sql:
        raise ValueError("empty query")
    if sql.lower().startswith("with") and not re.search(r"\bselect\b", sql, re.IGNORECASE):
        raise ValueError("WITH clause without SELECT")
    without_strings = re.sub(r"'[^']*'", "''", sql)
    if _FORBIDDEN.search(without_strings):
        raise ValueError("query is not read-only")
    if sql.count("(") != sql.count(")"):
        raise ValueError("unbalanced parentheses (model was probably cut off)")
    return sql + ";"


# --------------------------------------------------------------------------
# 4. Second prompt: results -> plain-English answer
# --------------------------------------------------------------------------
ANSWER_SYSTEM = (
    "You answer questions about a mortgage application database (HMDA 2017, New Jersey). "
    "You are given the user's question, the SQL query that was run, and the query results. "
    "Answer the question in one or two plain-English sentences using ONLY the numbers in the results. "
    "Money columns ending in _000s are in thousands of dollars, so 250 means $250,000. "
    "If the results are empty, say no matching records were found. "
    "Do not explain the SQL and do not invent numbers."
)


def trim_results(results: str, max_rows: int = MAX_RESULT_ROWS) -> str:
    """Keep the header line and at most max_rows data rows, plus a '(N rows)' footer if present."""
    lines = [ln for ln in results.strip().splitlines() if ln.strip()]
    footer = []
    if lines and re.match(r"^\(\d+ rows?\)$", lines[-1].strip()):
        footer = [lines.pop()]
    if len(lines) > max_rows + 1:
        lines = lines[: max_rows + 1] + [f"... ({len(lines) - 1 - max_rows} more rows not shown)"]
    return "\n".join(lines + footer)


def build_answer_prompt(question: str, sql: str, results: str) -> str:
    return (
        "<|system|>" + ANSWER_SYSTEM + "<|end|>"
        "<|user|>Question: " + question.strip() + "\n\n"
        "SQL query that was run:\n" + sql.strip() + "\n\n"
        "Results:\n" + trim_results(results) + "\n\n"
        "Answer the question using these results.<|end|>"
        "<|assistant|>"
    )


def answer_from_results(llm, question: str, sql: str, results: str) -> str:
    """Returns a short plain-English answer based on the results."""
    if results.strip().upper().startswith("ERROR"):
        return "The query could not be run, so there is no answer. " + results.strip()
    out = llm(
        build_answer_prompt(question, sql, results),
        max_tokens=MAX_ANSWER_TOKENS,
        temperature=0.0,
        stop=["<|end|>", "<|user|>"],
    )
    return out["choices"][0]["text"].strip()
