"""
Builds prompt_file.txt = prompt_rules.txt + a compact copy of every CREATE TABLE
statement in the SQL script(s) you give it.

Usage:
    python3 build_prompt_file.py step3.sql
    python3 build_prompt_file.py generate.sql step3.sql --skip preliminary

It keeps column names, types, PRIMARY KEY and REFERENCES (so the model knows
how to join), and drops comments, NOT NULL, DEFAULT and CHECK clauses to save
tokens. Re-run it whenever step3.sql or prompt_rules.txt changes.
"""

import argparse
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent

CREATE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w\.\"]+)\s*\((.*?)\)\s*;",
    re.IGNORECASE | re.DOTALL,
)


def split_top_level(body: str):
    """Split a CREATE TABLE body on commas that are not inside parentheses."""
    parts, depth, cur = [], 0, []
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return parts


def remove_check(text: str) -> str:
    """Remove CHECK (...) including nested parentheses."""
    while True:
        m = re.search(r"\bCHECK\s*\(", text, re.IGNORECASE)
        if not m:
            return text
        i, depth = m.end(), 1
        while i < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[i], 0)
            i += 1
        text = text[: m.start()] + text[i:]


def compact_column(item: str) -> str:
    item = remove_check(item)
    item = re.sub(r"\bCONSTRAINT\s+\w+\s*", "", item, flags=re.IGNORECASE)
    item = re.sub(r"\bNOT\s+NULL\b", "", item, flags=re.IGNORECASE)
    item = re.sub(r"\bNULL\b", "", item, flags=re.IGNORECASE)
    item = re.sub(r"\bDEFAULT\s+('[^']*'|\S+)", "", item, flags=re.IGNORECASE)
    item = re.sub(r"\bDOUBLE\s+PRECISION\b", "FLOAT", item, flags=re.IGNORECASE)
    item = re.sub(r"\bCHARACTER\s+VARYING\b", "VARCHAR", item, flags=re.IGNORECASE)
    return " ".join(item.split())


def compact_tables(sql_text: str, skip: set):
    sql_text = re.sub(r"--[^\n]*", "", sql_text)                 # line comments
    sql_text = re.sub(r"/\*.*?\*/", "", sql_text, flags=re.S)    # block comments
    tables = []
    for name, body in CREATE_RE.findall(sql_text):
        if name.strip('"').lower() in skip:
            continue
        cols = [compact_column(c) for c in split_top_level(body)]
        # drop table-level UNIQUE / CHECK constraints (long, and not needed to write queries)
        cols = [c for c in cols if c and not re.match(r"(UNIQUE|CHECK|EXCLUDE)\b", c, re.I)]
        if cols:
            tables.append(f"CREATE TABLE {name} ({', '.join(cols)});")
    return tables


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sql_files", nargs="+", help="e.g. step3.sql (and generate.sql if it has tables you need)")
    ap.add_argument("--skip", nargs="*", default=["preliminary", "preliminary_staging"],
                    help="table names to leave out (raw import tables the model should not query)")
    ap.add_argument("--rules", default=str(HERE / "prompt_rules.txt"))
    ap.add_argument("--samples", default=str(HERE / "sample_rows.sql"),
                    help="optional file of a few sample INSERT rows to append")
    ap.add_argument("--out", default=str(HERE / "prompt_file.txt"))
    args = ap.parse_args()

    skip = {s.lower() for s in args.skip}
    tables = []
    for f in args.sql_files:
        tables += compact_tables(Path(f).read_text(errors="replace"), skip)

    parts = [Path(args.rules).read_text().strip(), "", "SCHEMA:"] + tables
    if Path(args.samples).exists():
        parts += ["", "SAMPLE ROWS:", Path(args.samples).read_text().strip()]
    text = "\n".join(parts) + "\n"
    Path(args.out).write_text(text)

    approx_tokens = len(text) // 4
    print(f"Wrote {args.out}: {len(tables)} tables, {len(text)} chars, about {approx_tokens} tokens")
    if approx_tokens > 2800:
        print("WARNING: over ~2,800 tokens. With n_ctx=4096 that leaves little room "
              "for the question and answer. Trim prompt_rules.txt or --skip unused tables.")


if __name__ == "__main__":
    main()
