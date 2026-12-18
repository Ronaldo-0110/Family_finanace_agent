"""
What-if simulator: simulate_scenario(changes, months).

Projects the household's monthly cash flow, emergency buffer, goals and loans from
January 2027, and always returns BASELINE vs SCENARIO so the agent can compare.

Household = Raj, Mary, Ronaldo (Pavithra is a dependant). Martin (grandfather) keeps
his own pension and savings; only his Rs.5,000/month contribution enters the
household. His own savings are reported separately as a backup.

Change types (each a dict, months as "YYYY-MM"):
  income_change   member, new_monthly | pct_change, start, months (None = permanent)
  retire          member, start, pension_monthly=0
  expense_change  monthly (+/-), start, months, label
  one_time        amount, month, label
  new_loan        principal, annual_rate_pct, tenure_months, start, down_payment=0, label
  pause_sip       goal_id (G1|G2|G5), start, months
  change_sip      goal_id, monthly, start
  loan_prepayment loan_id (L01|L02), amount, month          (reduces tenure)
  lumpsum_to_goal goal_id, amount, month
  bonus           amount (yearly April bonus override; 0 = no bonus)
"""
from __future__ import annotations

import threading
from copy import deepcopy
from datetime import date

from .sql_tool import FinanceDB, get_db

START = date(2027, 1, 1)

DEFAULTS = dict(salary_growth_pct=6.0, expense_inflation_pct=6.0, emergency_months_rule=6,
                emergency_fd_return_pct=7.1, annual_bonus=250000, bonus_to_goals_pct=50)


def _ym(d: date) -> str:
    return d.strftime("%Y-%m")


def _add_months(d: date, k: int) -> date:
    y, m = divmod(d.month - 1 + k, 12)
    return date(d.year + y, m + 1, 1)


def _idx(ym: str) -> int:
    y, m = map(int, ym.split("-"))
    return (y - START.year) * 12 + (m - START.month)


def _active(ch: dict, i: int, start_key: str = "start") -> bool:
    s = _idx(ch.get(start_key, _ym(START)))
    n = ch.get("months")
    return i >= s and (n is None or i < s + n)


def load_baseline(db: FinanceDB | None = None) -> dict:
    db = db or get_db()
    q = lambda s: db.con.cursor().execute(s).fetchall()  # noqa: E731
    last12 = "date >= DATE '2025-12-01' AND date < DATE '2026-12-01'"
    core = q(f"""SELECT SUM(amount)/12 FROM transactions WHERE txn_type='expense'
                 AND category <> 'Loan EMI' AND member <> 'Martin' AND {last12}""")[0][0]
    members = {n: inc for n, inc in q("SELECT name, monthly_income FROM members")}
    liquid = q("SELECT SUM(balance) FROM accounts WHERE account_id IN ('A01','A02','A03','A04','A05')")[0][0]
    martin = q("SELECT SUM(balance) FROM accounts WHERE owner='Martin'")[0][0]
    goals = {g: dict(target=t, deadline=dl, saved=s, sip=c, ret=r) for g, t, dl, s, c, r in q(
        "SELECT goal_id, target_amount, deadline, current_saved, monthly_contribution, assumed_return_pct FROM goals")}
    loans = {lid: dict(emi=e, outstanding=o, rate=r, label=t) for lid, e, o, r, t in q(
        "SELECT loan_id, emi, outstanding, rate_pct, loan_type FROM loans")}
    goals["G5"]["sip"] = 15000  # PPF from bank accounts (EPF is deducted from salary, not in cash flow)
    return dict(
        salaries={"Raj": members["Raj"], "Mary": members["Mary"]},
        martin_contribution=5000,
        core_monthly_expenses=round(core),
        liquid_cash=round(liquid), martin_savings_backup=round(martin),
        emergency_fd=goals["G3"]["saved"],
        goals={k: v for k, v in goals.items() if k in ("G1", "G2", "G5")},
        goal_targets={k: (v["target"], v["deadline"]) for k, v in goals.items()},
        loans=loans,
    )


def _run(base: dict, changes: list[dict], months: int, a: dict) -> dict:
    b = deepcopy(base)
    goals, loans = b["goals"], b["loans"]
    sips = {g: v["sip"] for g, v in goals.items()}
    cash, efd = float(b["liquid_cash"]), float(b["emergency_fd"])
    deadlines = {g: _idx(goals[g]["deadline"][:7]) for g in ("G1", "G2")}
    for g in ("G1", "G2"):
        goals[g]["at_deadline"] = None
    loan_payoff = {lid: None for lid in loans}
    bonus_amt = a["annual_bonus"]
    for ch in changes:
        if ch["type"] == "bonus":
            bonus_amt = ch.get("amount", 0)
        if ch["type"] == "new_loan":
            lid = ch.setdefault("label", f"new_loan_{len(loans)}")
            r = ch["annual_rate_pct"] / 1200
            n = ch["tenure_months"]
            e = ch["principal"] * r * (1 + r) ** n / ((1 + r) ** n - 1) if r else ch["principal"] / n
            loans[lid] = dict(emi=round(e), outstanding=0.0, rate=ch["annual_rate_pct"], label=lid,
                              start_idx=_idx(ch["start"]), principal=ch["principal"])
            loan_payoff[lid] = None

    horizon = max(months, max(deadlines.values()) + 1)
    rows, drawn = [], 0.0
    for i in range(horizon):
        d = _add_months(START, i)
        yrs = (d.year - START.year) + (1 if d.month >= 4 else 0)   # hikes each April
        income = 0.0
        for who, sal in b["salaries"].items():
            amt = sal * (1 + a["salary_growth_pct"] / 100) ** yrs
            for ch in changes:
                if ch.get("member") != who:
                    continue
                if ch["type"] == "income_change" and _active(ch, i):
                    amt = ch["new_monthly"] if "new_monthly" in ch else amt * (1 + ch["pct_change"] / 100)
                if ch["type"] == "retire" and i >= _idx(ch["start"]):
                    amt = ch.get("pension_monthly", 0)
            income += amt
        income += b["martin_contribution"]
        retired_raj = any(c["type"] == "retire" and c.get("member") == "Raj" and i >= _idx(c["start"]) for c in changes)
        bonus = bonus_amt * (1 + a["salary_growth_pct"] / 100) ** (d.year - 2026) if d.month == 4 and not retired_raj else 0
        income += bonus

        infl = (1 + a["expense_inflation_pct"] / 100) ** (i / 12)
        expenses = b["core_monthly_expenses"] * infl
        one_time = 0.0
        for ch in changes:
            if ch["type"] == "expense_change" and _active(ch, i):
                expenses += ch["monthly"]
            if ch["type"] == "one_time" and _idx(ch["month"]) == i:
                one_time += ch["amount"]
            if ch["type"] == "new_loan" and _idx(ch["start"]) == i:
                one_time += ch.get("down_payment", 0)
                loans[ch.get("label", "")]["outstanding"] = float(ch["principal"])

        # loans
        emi_total, prepay = 0.0, 0.0
        for lid, ln in loans.items():
            for ch in changes:
                if ch["type"] == "loan_prepayment" and ch["loan_id"] == lid and _idx(ch["month"]) == i:
                    amt = min(ch["amount"], ln["outstanding"])
                    ln["outstanding"] -= amt
                    prepay += amt
            if ln["outstanding"] > 0.5:
                interest = ln["outstanding"] * ln["rate"] / 1200
                pay = min(ln["emi"], ln["outstanding"] + interest)
                ln["outstanding"] += interest - pay
                emi_total += pay
                if ln["outstanding"] <= 0.5 and loan_payoff[lid] is None:
                    loan_payoff[lid] = _ym(d)

        # SIPs and goals
        invest = 0.0
        for g, gv in goals.items():
            sip = sips[g]
            for ch in changes:
                if ch.get("goal_id") != g:
                    continue
                if ch["type"] == "change_sip" and i >= _idx(ch["start"]):
                    sip = ch["monthly"]
                if ch["type"] == "pause_sip" and _active(ch, i):
                    sip = 0
                if ch["type"] == "lumpsum_to_goal" and _idx(ch["month"]) == i:
                    gv["saved"] += ch["amount"]
                    one_time += ch["amount"]
            if g in deadlines and i > deadlines[g]:
                sip = 0                      # goal reached its date - money is used
            gv["saved"] = gv["saved"] * (1 + gv["ret"] / 1200) + sip
            invest += sip
            if g in deadlines and i == deadlines[g]:
                gv["at_deadline"] = gv["saved"]
        if bonus and "G2" in deadlines and i <= deadlines["G2"]:
            to_goal = bonus * a["bonus_to_goals_pct"] / 100
            goals["G2"]["saved"] += to_goal
            invest += to_goal

        surplus = income - expenses - emi_total - invest - one_time - prepay
        cash += surplus
        efd *= 1 + a["emergency_fd_return_pct"] / 1200
        if cash < 0:                          # dip into the emergency FD
            efd += cash
            drawn += -cash
            cash = 0.0
        monthly_need = expenses + emi_total
        rows.append(dict(month=_ym(d), income=income, expenses=expenses, emis=emi_total,
                         investments=invest, one_time=one_time + prepay, surplus=surplus,
                         cash=cash, emergency_fd=efd,
                         buffer_months=(cash + efd) / monthly_need,
                         fd_only_months=efd / monthly_need,
                         G1=goals["G1"]["saved"], G2=goals["G2"]["saved"],
                         home_loan=loans["L01"]["outstanding"]))

    win = rows[:months]
    below = [r["month"] for r in win if r["buffer_months"] < a["emergency_months_rule"]]
    worst = min(win, key=lambda r: r["buffer_months"])
    low_cash = min(win, key=lambda r: r["cash"])
    rnd = lambda x: round(x) if x is not None else None  # noqa: E731
    goal_out = {}
    for g in ("G1", "G2"):
        tgt, dl = b["goal_targets"][g]
        proj = goals[g]["at_deadline"]
        goal_out[g] = dict(target=tgt, deadline=dl, projected_at_deadline=rnd(proj),
                           gap=rnd(tgt - proj) if proj is not None else None,
                           on_track=proj is not None and proj >= tgt)
    return dict(
        avg_monthly_surplus_first_12m=round(sum(r["surplus"] for r in rows[:12]) / 12),
        avg_monthly_emis_first_12m=round(sum(r["emis"] for r in rows[:12]) / 12),
        lowest_cash=dict(month=low_cash["month"], amount=round(low_cash["cash"])),
        emergency_fd_drawn=round(drawn),
        months_buffer_below_rule=len(below),
        buffer_below_rule_months=(f"{below[0]} .. {below[-1]}" if below else None),
        lowest_buffer=dict(month=worst["month"], months_of_expenses=round(worst["buffer_months"], 1),
                           fd_only_months=round(worst["fd_only_months"], 1)),
        goals=goal_out,
        loan_payoff={k: v for k, v in loan_payoff.items()},
        year_end_snapshots=[{k: (round(v, 1) if k.endswith("months") else rnd(v) if isinstance(v, float) else v)
                             for k, v in r.items() if k in ("month", "cash", "emergency_fd", "buffer_months",
                                                            "G1", "G2", "home_loan", "surplus")}
                            for r in win if r["month"].endswith("-12") or r is win[-1]],
    )


_BASE: dict | None = None
_BASE_LOCK = threading.Lock()


def simulate_scenario(changes: list[dict] | None = None, months: int = 36,
                      assumptions: dict | None = None) -> dict:
    """Tool entry point."""
    global _BASE
    with _BASE_LOCK:
        if _BASE is None:
            _BASE = load_baseline()
    a = {**DEFAULTS, **(assumptions or {})}
    months = max(1, min(int(months), 240))
    changes = deepcopy(changes or [])
    known = {"income_change", "retire", "expense_change", "one_time", "new_loan", "pause_sip",
             "change_sip", "loan_prepayment", "lumpsum_to_goal", "bonus"}
    bad = [c for c in changes if c.get("type") not in known]
    if bad:
        return {"error": f"unknown change type(s): {bad}", "allowed": sorted(known)}
    try:
        baseline = _run(_BASE, [], months, a)
        scenario = _run(_BASE, changes, months, a)
    except (KeyError, ValueError, TypeError) as e:
        return {"error": f"bad change spec: {type(e).__name__}: {e}"}
    return {
        "starting_point": {k: _BASE[k] for k in ("salaries", "core_monthly_expenses", "liquid_cash",
                                                  "emergency_fd", "martin_savings_backup")},
        "assumptions": a, "projection_start": _ym(START), "months": months, "changes": changes,
        "notes": ["surplus = income - expenses - EMIs - SIPs/goal contributions - one-time outflows "
                  "(down payments, prepayments, lumpsums)",
                  "buffer_months = (liquid cash + emergency FD) / monthly expenses incl. EMIs; "
                  "fd_only_months uses the emergency FD alone",
                  "Martin's own savings are not counted; shown as martin_savings_backup"],
        "baseline": baseline, "scenario": scenario,
    }
