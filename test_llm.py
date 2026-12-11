"""
Person B test script: runs the 5 team test questions through question_to_sql()
and prints the SQL for each, then checks answer_from_results() on a sample table.

Usage:
    python3 test_llm.py              # all 5 questions + answer test
    python3 test_llm.py "Your own question here"
"""

import sys
import time

from llm_part import load_llm, question_to_sql, answer_from_results

TEST_QUESTIONS = [
    "How many mortgages have a loan value greater than the applicant income?",
    "What is the average income of owner occupied applications?",
    "What is the most common loan denial reason?",
    "How many applications were denied in each county?",
    "Which agency received the most applications?",
]

SAMPLE_SQL = (
    "SELECT dr.denial_reason_name, COUNT(*) AS n FROM application_denial_reason adr "
    "JOIN denial_reason dr ON adr.denial_reason = dr.denial_reason "
    "GROUP BY dr.denial_reason_name ORDER BY n DESC LIMIT 1;"
)
SAMPLE_RESULTS = """denial_reason_name     n
Debt-to-income ratio  9876
(1 rows)"""   # made-up numbers, only to check the wording of the answer


def main():
    questions = sys.argv[1:] or TEST_QUESTIONS
    t = time.time()
    llm = load_llm()
    print(f"Model loaded in {time.time() - t:.1f}s\n")

    for i, q in enumerate(questions, 1):
        t = time.time()
        try:
            sql = question_to_sql(llm, q)
        except ValueError as e:
            sql = f"FAILED: {e}"
        print(f"[{i}] {q}\n    {sql}\n    ({time.time() - t:.1f}s)\n")

    if not sys.argv[1:]:
        print("Answer test (sample results, made-up numbers):")
        print("   ", answer_from_results(llm, TEST_QUESTIONS[2], SAMPLE_SQL, SAMPLE_RESULTS))


if __name__ == "__main__":
    main()
