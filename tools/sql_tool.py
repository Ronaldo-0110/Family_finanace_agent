"""
SQL tool: query_finances(sql) over the family's structured data (DuckDB, in memory).

Tables are loaded from family_finance_data/ once. Then external file access is
switched off and the configuration locked, so SQL written by the LLM can only
read these tables: it cannot open other files or change settings.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parent.parent / "family_finance_data"
MAX_ROWS = 200

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|create|alter|copy|attach|detach|install|load|pragma|set|"
    r"export|import|call|checkpoint|vacuum|reset)\b", re.IGNORECASE)

SCHEMA_NOTES = """
TABLES (DuckDB SQL; data as of 2026-12-16; amounts in Indian rupees)

transactions(txn_id, date DATE, time 'HH:MM', member, account_id, merchant, category, amount,
             direction 'debit'|'credit', mode, shared 'yes'|'no', txn_type, for_member, notes)
  - member = who paid (Raj, Mary, Ronaldo, Martin). for_member = who benefited (a name or 'Family').
  - txn_type: 'income' | 'expense' | 'investment' (SIPs, lumpsums) | 'transfer' (between family
    accounts, credit-card bill payments). Spending = txn_type='expense'. NEVER count transfers as
    spending: card purchases are already in the data as expenses.
  - Food spending = categories 'Groceries', 'Food Delivery', 'Dining Out'.
  - Other categories: Loan EMI, Utilities, Housing, Education, Insurance, Medical, Fuel, Transport,
    Shopping, Electronics, Festival, Gifts, Travel, Entertainment, Gaming, Subscriptions,
    Personal Care, Household Help, Household, Home Maintenance, Donations.
  - income categories: Salary, Pension, Bonus, Interest, Insurance Claim.
  - Late night = time >= '22:00' OR time < '04:00'.
members(member_id, name, full_name, age, role, relation, occupation, monthly_income, income_type,
        risk_profile, pays_for)
accounts(account_id, owner, type, institution, name, balance, credit_limit, as_of)
  - type: savings | credit (negative balance = amount owed) | FD | MF | PPF | Stocks | EPF | Gold
recurring(recurring_id, name, member, account_id, category, amount, frequency, due_day, due_month,
          start_date, end_date, shared, mode, merchant, notes)
investments(investment_id, account_id, member, asset_type, name, invested, current_value, gain_pct,
            monthly_sip, start_date, linked_goal, as_of)
goals(goal_id, goal, beneficiary, target_amount, deadline, priority, linked_accounts VARCHAR[],
      current_saved, monthly_contribution, assumed_return_pct, notes)
loans(loan_id, loan_type, borrower, co_borrower, lender, account_no, principal, rate_pct, rate_type,
      tenure_months, emi, emi_day, start_date, first_emi_date, end_date, emis_paid, emis_remaining,
      outstanding, paid_from_account, prepayment_rules STRUCT, tax_benefits, property)
  - e.g. SELECT prepayment_rules.penalty FROM loans

VIEWS
monthly_summary(month, income, expenses, investments, surplus)
  - month is TEXT 'YYYY-MM' (compare with strings, e.g. month >= '2026-07'). surplus = income - expenses - investments
""".strip()


class FinanceDB:
    def __init__(self, data_dir: Path = DATA):
        self.con = duckdb.connect(":memory:")
        d = data_dir.as_posix()
        self.con.execute(f"""
            CREATE TABLE transactions AS
              SELECT * REPLACE (CAST(date AS DATE) AS date, CAST(time AS VARCHAR) AS time)
              FROM read_csv_auto('{d}/transactions.csv', all_varchar=false, types={{'time':'VARCHAR'}});
            CREATE TABLE members     AS SELECT * FROM read_csv_auto('{d}/members.csv');
            CREATE TABLE accounts    AS SELECT * FROM read_csv_auto('{d}/accounts.csv');
            CREATE TABLE recurring   AS SELECT * FROM read_csv_auto('{d}/recurring.csv');
            CREATE TABLE investments AS SELECT * FROM read_csv_auto('{d}/investments.csv');
            CREATE TABLE goals       AS SELECT * FROM read_json_auto('{d}/goals.json');
            CREATE TABLE loans       AS SELECT * FROM read_json_auto('{d}/loans.json');
            CREATE VIEW monthly_summary AS
              SELECT strftime(date, '%Y-%m') AS month,
                     SUM(amount) FILTER (WHERE txn_type='income')     AS income,
                     SUM(amount) FILTER (WHERE txn_type='expense')    AS expenses,
                     SUM(amount) FILTER (WHERE txn_type='investment') AS investments,
                     COALESCE(SUM(amount) FILTER (WHERE txn_type='income'),0)
                       - COALESCE(SUM(amount) FILTER (WHERE txn_type='expense'),0)
                       - COALESCE(SUM(amount) FILTER (WHERE txn_type='investment'),0) AS surplus
              FROM transactions GROUP BY 1 ORDER BY 1;
        """)
        # Lock it down: no file/network access, no config changes from here on.
        self.con.execute("SET enable_external_access = false")
        self.con.execute("SET lock_configuration = true")

    def schema(self) -> str:
        return SCHEMA_NOTES

    def query(self, sql: str, max_rows: int = MAX_ROWS) -> dict:
        sql = sql.strip().rstrip(";").strip()
        if ";" in sql:
            return {"error": "Only one statement allowed."}
        if not re.match(r"^(select|with|describe|summarize)\b", sql, re.IGNORECASE):
            return {"error": "Only read-only SELECT / WITH queries are allowed."}
        if _FORBIDDEN.search(re.sub(r"'[^']*'", "''", sql)):  # ignore words inside string literals
            return {"error": "Query contains a forbidden keyword (write/config statements are blocked)."}
        try:
            cur = self.con.cursor()            # one cursor per query -> safe across threads
            cur.execute(sql)
            cols = [c[0] for c in cur.description]
            rows = cur.fetchmany(max_rows + 1)
        except duckdb.Error as e:
            return {"error": f"{type(e).__name__}: {e}", "hint": "Check table/column names in the schema."}
        truncated = len(rows) > max_rows
        rows = rows[:max_rows]
        return {"columns": cols, "rows": [[_jsonable(v) for v in r] for r in rows],
                "row_count": len(rows), "truncated": truncated, "sql": sql}


def _jsonable(v):
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, float):
        return round(v, 2)
    return v


def to_markdown(result: dict) -> str:
    if "error" in result:
        return f"ERROR: {result['error']}"
    head = "| " + " | ".join(result["columns"]) + " |"
    sep = "|" + "---|" * len(result["columns"])
    body = ["| " + " | ".join("" if v is None else str(v) for v in r) + " |" for r in result["rows"]]
    tail = [f"... truncated to {len(result['rows'])} rows"] if result["truncated"] else []
    return "\n".join([head, sep, *body, *tail])


_db: FinanceDB | None = None
_lock = threading.Lock()


def get_db() -> FinanceDB:
    global _db
    with _lock:
        if _db is None:
            _db = FinanceDB()
    return _db


def query_finances(sql: str) -> dict:
    """Tool entry point for the agent."""
    return get_db().query(sql)
