"""
database_llm.py - CS336 Project 3
Ask questions about the HMDA 2017 NJ mortgage database in plain English.

Flow for each question:
  question -> local LLM writes SQL -> extract one SELECT -> SSH to iLab
  -> ilab_script.py runs it on PostgreSQL -> table comes back -> LLM explains it

Files it needs in the same folder:
  ilab_ssh.py (Person A), llm_part.py + prompt_file.txt (Person B)

Run:
  python database_llm.py          (real run: iLab login + local LLM)
  python database_llm.py --demo   (placeholder functions; no iLab or model needed)

Type exactly "exit" to quit.
"""

import getpass
import sys


# =====================================================================
# Teammates' code lives in its own files, next to this one:
#   Person A: ilab_ssh.py   -> connect_ilab(), run_ilab_query()
#             (runs ilab_script.py on iLab over SSH with paramiko)
#   Person B: llm_part.py   -> load_llm(), question_to_sql(), answer_from_results()
#             (Phi-4-mini 3.8B with llama-cpp-python; uses prompt_file.txt)
# They are imported inside main(), so --demo works without paramiko or the model.
# =====================================================================


# =====================================================================
# Placeholders used by --demo, so the loop can be tested without
# iLab or the model.
# =====================================================================
def _demo_connect_ilab(username, password):
    return None


def _demo_run_ilab_query(client, sql):
    return " count\n-------\n 349563\n(1 rows)"


def _demo_load_llm():
    return None


def _demo_question_to_sql(llm, question):
    return "SELECT COUNT(*) FROM application;"


def _demo_answer_from_results(llm, question, sql, results):
    return "There are 349,563 loan applications in the database."


# =====================================================================
# PERSON C: main program
# =====================================================================
def print_block(title: str, text: str) -> None:
    print(f"\n--- {title} " + "-" * max(0, 60 - len(title)))
    print(text.strip("\n") if text and text.strip() else "(nothing returned)")


def main() -> None:
    demo = "--demo" in sys.argv
    if demo:
        connect, run_query = _demo_connect_ilab, _demo_run_ilab_query
        load, to_sql, explain = _demo_load_llm, _demo_question_to_sql, _demo_answer_from_results
        print("DEMO MODE: placeholder functions, no iLab or LLM is used.")
    else:
        try:
            from ilab_ssh import connect_ilab, run_ilab_query                     # Person A
            from llm_part import load_llm, question_to_sql, answer_from_results   # Person B
        except ImportError as e:
            print(f"Missing a package or file: {e}")
            print("Install the packages in the README, and keep ilab_ssh.py, llm_part.py and")
            print("prompt_file.txt in the same folder as database_llm.py.")
            return
        connect, run_query = connect_ilab, run_ilab_query
        load, to_sql, explain = load_llm, question_to_sql, answer_from_results

    print("HMDA 2017 NJ mortgage database - ask a question in plain English.")

    # 1. Log in to iLab. The password is read with getpass, so it never shows.
    if demo:
        username, password = "demo", ""
    else:
        try:
            username = input("iLab NetID: ").strip()
            password = getpass.getpass("iLab password: ")
        except (EOFError, KeyboardInterrupt):
            print("\nLogin cancelled.")
            return
    try:
        client = connect(username, password)
    except Exception as e:
        print(f"Could not connect to iLab: {e}")
        return
    finally:
        password = None  # don't keep the password around

    # 2. Load the model once (this can take a little while).
    print("Loading the language model (the first run downloads about 2.5 GB)...")
    try:
        llm = load()
    except Exception as e:
        print(f"Could not load the model: {e}")
        if client is not None:
            client.close()
        return
    print('Ready. Type a question, or "exit" to quit.')

    # 3. Question loop. It ends only on the exact string "exit".
    try:
        while True:
            try:
                question = input("\nQuestion: ")
            except EOFError:
                break
            if question == "exit":
                break
            if not question.strip():
                continue

            try:
                sql = to_sql(llm, question)
                if not sql or not sql.strip():
                    print("The model did not produce a SQL query. Try rewording the question.")
                    continue
                print_block("SQL query", sql)

                results = run_query(client, sql)
                print_block("Results from iLab", results)
                if results.strip().startswith("ERROR"):
                    print("\nThe database rejected that query. Try rewording the question.")
                    continue

                answer = explain(llm, question, sql, results)
                print_block("Answer", answer)
            except KeyboardInterrupt:
                print("\n(Question cancelled.)")
            except Exception as e:
                # One bad question should never crash the program.
                print(f"\nSomething went wrong with that question: {e}")
    finally:
        if client is not None:
            client.close()
        print("\nGoodbye.")


if __name__ == "__main__":
    main()
