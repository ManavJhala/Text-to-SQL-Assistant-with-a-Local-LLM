#!/usr/bin/env python3
"""ilab_script.py - runs ONE SELECT query on the class PostgreSQL server
and prints the result as a readable table.

Usage:  python3 ilab_script.py "SELECT * FROM agency;"
        echo "SELECT 1;" | python3 ilab_script.py      (reads stdin if no argument)
"""
import sys

import pandas as pd
import psycopg2

DB_HOST = "postgres.cs.rutgers.edu"   # from \conninfo
# No dbname/user given: PostgreSQL defaults both to the logged-in iLab NetID,
# so the script uses whoever runs it (vk555 for our demo).
MAX_ROWS = 50                          # rows printed (keeps the LLM prompt small)


def get_query():
    if len(sys.argv) > 1:
        return sys.argv[1]
    return sys.stdin.read()


def check_select(sql):
    """Return a cleaned query, or raise ValueError if it is not one SELECT."""
    q = sql.strip().rstrip(";").strip()
    if not q:
        raise ValueError("no query given")
    if ";" in q:
        raise ValueError("only one statement is allowed")
    first = q.split(None, 1)[0].lower()
    if first not in ("select", "with"):
        raise ValueError("only SELECT queries are allowed")
    return q


def main():
    try:
        query = check_select(get_query())
    except ValueError as e:
        print(f"ERROR: {e}")
        sys.exit(1)

    try:
        # No password here: the class server logs you in with your iLab
        # login (GSSAPI/Kerberos), or from ~/.pgpass if that is set up.
        conn = psycopg2.connect(host=DB_HOST)
        conn.set_session(readonly=True)          # nothing can be changed
        with conn.cursor() as cur:
            cur.execute("SET statement_timeout = '30s'")
            cur.execute(query)
            columns = [d[0] for d in cur.description]
            rows = cur.fetchmany(MAX_ROWS)
            total = cur.rowcount
        conn.close()
    except psycopg2.Error as e:
        print(f"ERROR: {str(e).strip()}")
        sys.exit(1)

    df = pd.DataFrame(rows, columns=columns)
    if df.empty:
        print("(no rows)")
    else:
        print(df.to_string(index=False))
        if total > MAX_ROWS:
            print(f"... showing first {MAX_ROWS} rows")
    print(f"({total} rows)")


if __name__ == "__main__":
    main()
