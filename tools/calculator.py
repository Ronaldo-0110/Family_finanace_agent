"""
Calculator tool: deterministic finance math so the LLM never does arithmetic in its head.

calculate(operation, **params) - operations:
  emi                 principal, annual_rate_pct, months
  loan_amortization   principal, annual_rate_pct, months, months_paid          -> outstanding, interest paid
  loan_prepayment     outstanding, annual_rate_pct, emi, prepayment, mode=('reduce_tenure'|'reduce_emi')
  sip_future_value    monthly_amount, annual_return_pct, months, current_value=0
  required_sip        target, annual_return_pct, months, current_value=0
  lumpsum_future_value amount, annual_return_pct, years
  inflation_adjust    amount, inflation_pct, years                             -> future cost
  ratio               numerator, denominator                                   -> ratio / percent
  arithmetic          expression (numbers and + - * / ( ) only)
"""
from __future__ import annotations

import ast
import operator as op
import math


def _r(x: float) -> float:
    return round(x, 2) if abs(x) < 100 else round(x)


def emi(principal: float, annual_rate_pct: float, months: int) -> dict:
    r = annual_rate_pct / 1200
    e = principal / months if r == 0 else principal * r * (1 + r) ** months / ((1 + r) ** months - 1)
    return {"emi": _r(e), "total_paid": _r(e * months), "total_interest": _r(e * months - principal)}


def loan_amortization(principal: float, annual_rate_pct: float, months: int, months_paid: int) -> dict:
    r = annual_rate_pct / 1200
    e = emi(principal, annual_rate_pct, months)["emi"]
    bal, interest = principal, 0.0
    for _ in range(int(months_paid)):
        i = bal * r
        interest += i
        bal = bal + i - e
    return {"emi": e, "outstanding": _r(max(bal, 0)), "interest_paid_so_far": _r(interest),
            "months_remaining": int(months - months_paid)}


def _months_to_close(bal: float, r: float, e: float) -> tuple[int, float]:
    n, interest = 0, 0.0
    while bal > 0.5 and n < 1200:
        i = bal * r
        interest += i
        bal = bal + i - e
        n += 1
    return n, interest


def loan_prepayment(outstanding: float, annual_rate_pct: float, emi: float, prepayment: float,
                    mode: str = "reduce_tenure") -> dict:
    r = annual_rate_pct / 1200
    n0, int0 = _months_to_close(outstanding, r, emi)
    new_bal = outstanding - prepayment
    if mode == "reduce_emi":
        e1 = new_bal * r * (1 + r) ** n0 / ((1 + r) ** n0 - 1)
        n1, int1 = _months_to_close(new_bal, r, e1)
        return {"mode": mode, "old_emi": _r(emi), "new_emi": _r(e1), "emi_saving_per_month": _r(emi - e1),
                "months_remaining": n0, "interest_without_prepay": _r(int0),
                "interest_with_prepay": _r(int1), "interest_saved": _r(int0 - int1)}
    n1, int1 = _months_to_close(new_bal, r, emi)
    return {"mode": mode, "emi": _r(emi), "months_remaining_before": n0, "months_remaining_after": n1,
            "months_saved": n0 - n1, "interest_without_prepay": _r(int0),
            "interest_with_prepay": _r(int1), "interest_saved": _r(int0 - int1),
            "effective_return_pct": annual_rate_pct,
            "note": "Prepayment 'earns' the loan rate risk-free; compare with expected post-tax investment return."}


def sip_future_value(monthly_amount: float, annual_return_pct: float, months: int,
                     current_value: float = 0) -> dict:
    r = annual_return_pct / 1200
    fv_cur = current_value * (1 + r) ** months
    fv_sip = monthly_amount * months if r == 0 else monthly_amount * ((1 + r) ** months - 1) / r * (1 + r)
    invested = monthly_amount * months
    return {"future_value": _r(fv_cur + fv_sip), "from_current_value": _r(fv_cur),
            "from_sip": _r(fv_sip), "total_new_investment": _r(invested)}


def required_sip(target: float, annual_return_pct: float, months: int, current_value: float = 0) -> dict:
    r = annual_return_pct / 1200
    gap = target - current_value * (1 + r) ** months
    if gap <= 0:
        return {"required_monthly_sip": 0, "note": "Current value alone is projected to reach the target."}
    sip = gap / months if r == 0 else gap * r / (((1 + r) ** months - 1) * (1 + r))
    return {"required_monthly_sip": _r(sip), "gap_after_growth_of_current": _r(gap)}


def lumpsum_future_value(amount: float, annual_return_pct: float, years: float) -> dict:
    return {"future_value": _r(amount * (1 + annual_return_pct / 100) ** years)}


def inflation_adjust(amount: float, inflation_pct: float, years: float) -> dict:
    f = (1 + inflation_pct / 100) ** years
    return {"future_cost": _r(amount * f), "todays_value_of_amount_then": _r(amount / f)}


def ratio(numerator: float, denominator: float) -> dict:
    return {"ratio": round(numerator / denominator, 4), "percent": round(100 * numerator / denominator, 2)}


_OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv,
        ast.Pow: op.pow, ast.USub: op.neg, ast.UAdd: op.pos}


def arithmetic(expression: str) -> dict:
    """One expression, or several separated by ';' or newlines (returns each result)."""
    parts = [p.strip() for p in expression.replace("\n", ";").split(";") if p.strip()]
    if len(parts) > 1:
        return {"results": {p: arithmetic(p)["result"] for p in parts}}

    def ev(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError("only numbers and + - * / ** ( ) are allowed")
    v = ev(ast.parse(expression.replace(",", ""), mode="eval").body)
    return {"result": _r(v) if not math.isinf(v) else v}


OPERATIONS = {f.__name__: f for f in (emi, loan_amortization, loan_prepayment, sip_future_value,
                                       required_sip, lumpsum_future_value, inflation_adjust, ratio,
                                       arithmetic)}


def calculate(operation: str, **params) -> dict:
    """Tool entry point."""
    if operation not in OPERATIONS:
        return {"error": f"unknown operation '{operation}'", "available": list(OPERATIONS)}
    params = {k: v for k, v in params.items() if v is not None}
    try:
        return {"operation": operation, "inputs": params, "result": OPERATIONS[operation](**params)}
    except (TypeError, ValueError, ZeroDivisionError, SyntaxError) as e:
        return {"error": f"{type(e).__name__}: {e}", "operation": operation, "inputs": params}
