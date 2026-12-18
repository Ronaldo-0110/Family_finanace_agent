"""Smoke test for Step 2: SQL tool + RAG tool against questions from the project plan.

    python scripts/test_step2.py          # SQL + RAG (RAG needs OPENAI_API_KEY and a built index)
    python scripts/test_step2.py --sql    # SQL only
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from tools.sql_tool import query_finances, to_markdown  # noqa: E402

SQL_CASES = {
    "Food spend last month (Nov 2026) by member": """
        SELECT member, SUM(amount) AS food_spend
        FROM transactions
        WHERE txn_type='expense' AND category IN ('Groceries','Food Delivery','Dining Out')
          AND date >= DATE '2026-11-01' AND date < DATE '2026-12-01'
        GROUP BY member ORDER BY food_spend DESC""",
    "Average monthly income / expenses / surplus (2026, Jan-Nov)": """
        SELECT ROUND(AVG(income)) AS avg_income, ROUND(AVG(expenses)) AS avg_expenses,
               ROUND(AVG(investments)) AS avg_investments, ROUND(AVG(surplus)) AS avg_surplus
        FROM monthly_summary WHERE month BETWEEN '2026-01' AND '2026-11'""",
    "Duplicate subscriptions (same merchant, >1 payer/account, last 3 months)": """
        SELECT merchant, COUNT(DISTINCT account_id) AS accounts, LIST(DISTINCT member) AS payers,
               SUM(amount) AS spent_3m
        FROM transactions
        WHERE category='Subscriptions' AND date >= DATE '2026-09-16'
        GROUP BY merchant HAVING COUNT(DISTINCT account_id) > 1""",
    "Unusual transactions this month (above member's 99th-percentile spend)": """
        WITH p AS (SELECT member, quantile_cont(amount, 0.99) AS p99 FROM transactions
                   WHERE txn_type='expense' AND date < DATE '2026-12-01' GROUP BY member)
        SELECT t.date, t.time, t.member, t.merchant, t.amount, ROUND(p.p99) AS member_p99
        FROM transactions t JOIN p USING (member)
        WHERE t.txn_type='expense' AND t.date >= DATE '2026-12-01' AND t.amount > p.p99
        ORDER BY t.amount DESC""",
    "Ronaldo's late-night food orders by weekday": """
        SELECT dayname(date) AS day, COUNT(*) AS orders, SUM(amount) AS spent
        FROM transactions
        WHERE member='Ronaldo' AND category='Food Delivery' AND (time >= '22:00' OR time < '04:00')
        GROUP BY 1 ORDER BY orders DESC""",
    "Goals status": "SELECT goal_id, goal, target_amount, current_saved, deadline FROM goals",
    "Home loan prepayment rule (from loans.json)":
        "SELECT loan_id, emi, outstanding, prepayment_rules.penalty AS penalty FROM loans",
    "SAFETY: write attempt must be blocked": "DROP TABLE transactions",
    "SAFETY: file read must be blocked": "SELECT * FROM read_csv_auto('C:/Windows/win.ini')",
}

RAG_CASES = [
    "If Grandpa is hospitalised for a heart problem, are we covered?",
    "How much would we pay ourselves for grandfather's hospital bill - co-payment?",
    "Is there a penalty for prepaying the home loan?",
    "What is the late fee if Pavithra's school fee is paid late?",
    "Does Raj's term insurance cover critical illness?",
]


def main():
    print("=" * 80, "\nSQL TOOL\n" + "=" * 80)
    for name, sql in SQL_CASES.items():
        print(f"\n## {name}")
        print(to_markdown(query_finances(sql)))

    if "--sql" in sys.argv:
        return
    from tools.rag_tool import search_documents
    print("\n" + "=" * 80, "\nRAG TOOL\n" + "=" * 80)
    for q in RAG_CASES:
        print(f"\n## Q: {q}")
        for h in search_documents(q, k=3):
            print(f"  [{h['score']:.3f}] {h['citation']}  - {h['text'].splitlines()[-1][:120]}")


if __name__ == "__main__":
    main()
