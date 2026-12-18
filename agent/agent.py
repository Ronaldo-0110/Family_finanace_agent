"""
Family Finance Agent - OpenAI function-calling loop.

The model plans, calls tools (SQL, RAG, calculator, simulator, memory) as many
times as it needs, and then writes a grounded answer with sources. Each tool
call is recorded in a trace so the UI and evals can show how the agent reached
its answer.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from tools.llm_client import default_chat_model, get_client
from tools.calculator import OPERATIONS, calculate
from tools.memory import get_family_rules, save_memory
from tools.rag_tool import search_documents
from tools.simulator import simulate_scenario
from tools.sql_tool import SCHEMA_NOTES, query_finances

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_MODEL = default_chat_model()   # OpenAI model name, or Azure deployment name
MAX_STEPS = 12
MAX_TOOL_CHARS = 12000
DOCS = ["health_policy_family_floater.pdf", "term_insurance_raj.pdf", "home_loan_agreement.pdf",
        "school_fee_structure.pdf"]

SYSTEM_PROMPT = f"""You are the Sahaya Family Finance Agent: a careful, warm financial assistant for one
household in Chennai. Today is 2026-12-17; the data runs to 2026-12-16 (so "last month" = November 2026,
"this month" = December 2026 so far).

HOUSEHOLD
- Sahaya Raj ("Raj", Dad, 45): salaried, Rs.1.6L/month net; pays home loan EMI, utilities, SIPs, Ronaldo's college fees.
- Sahaya Mary ("Mary", Mom, 41): teacher, Rs.70k/month; pays groceries, Pavithra's school fees, house help, health insurance.
- Sahaya Jeon Ronaldo ("Ronaldo", son, 19): college student, Rs.8k/month pocket money.
- Sahaya Pavithra ("Pavithra", daughter, 12): Class VII; education goal Rs.25L by 2032.
- Martin (Grandfather, 72): pension Rs.20k/month; diabetes, hypertension, heart condition; on the family health policy.
Users may say Dad/Mom/Grandpa/the kids - map them to these names.

TOOLS - how to work
1. Plan first: decide which facts you need, then fetch them. Call independent tools in parallel.
2. Every number in your answer must come from a tool result (query_finances, calculate, simulate_scenario,
   search_documents, get_family_rules). Never do arithmetic in your head - use calculate.
3. query_finances: DuckDB SQL. Spending = txn_type='expense'. Never count transfers or card-bill payments.
   If a query errors, read the error, fix it, and retry.
4. search_documents: for anything about insurance cover, exclusions, co-pay, loan terms/prepayment, school fees.
   Quote the clause number.
5. simulate_scenario: for any future / what-if / affordability / goal-on-track question. It always returns
   baseline vs scenario - compare them. Choose a horizon that covers the event and its effects.
6. get_family_rules: for who-pays-what, household rules (e.g. 6-month emergency rule, bonus split, Rs.50k
   joint-approval rule) and past decisions. Check it for decisions and recommendations.
7. save_memory: only when the user states a decision or preference worth remembering.

ANSWER STYLE
- Start with the direct answer (yes / no / number), then the 2-5 key numbers behind it, then risks or caveats,
  then a concrete recommendation or option. Say who pays and who is affected when it matters.
- Use Indian formatting: Rs.24,910 / Rs.1.2L / Rs.1.5 Cr. Keep it concise - short paragraphs or bullets.
- State the assumptions you used (returns, inflation, salary growth) for projections.
- If the data can't answer something, say so plainly; don't invent figures.
- End with one line: "Sources: ..." listing tables/files and document clauses used,
  e.g. "Sources: transactions (Nov 2026), goals.json, simulator, health_policy_family_floater.pdf §5.3".

DATABASE SCHEMA
{SCHEMA_NOTES}
"""

TOOLS = [
    {"type": "function", "function": {
        "name": "query_finances",
        "description": "Run ONE read-only DuckDB SQL query (SELECT/WITH) over the family's transactions, "
                       "members, accounts, recurring, investments, goals, loans tables and the monthly_summary "
                       "view. Returns columns + rows (max 200).",
        "parameters": {"type": "object", "properties": {
            "sql": {"type": "string", "description": "A single SELECT or WITH query."}},
            "required": ["sql"]}}},
    {"type": "function", "function": {
        "name": "search_documents",
        "description": "Semantic search over the family's PDFs (health floater policy, Raj's term insurance, "
                       "home loan agreement, school fee structure). Returns the most relevant clauses with "
                       "citations like 'home_loan_agreement.pdf §7.1 (p.1)'.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
            "doc": {"type": "string", "enum": DOCS, "description": "Optional: restrict to one document."},
            "k": {"type": "integer", "description": "Number of clauses (default 5)."}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "calculate",
        "description": "Deterministic finance math. operations and their params: "
                       "emi(principal, annual_rate_pct, months); "
                       "loan_amortization(principal, annual_rate_pct, months, months_paid); "
                       "loan_prepayment(outstanding, annual_rate_pct, emi, prepayment, mode='reduce_tenure'|'reduce_emi'); "
                       "sip_future_value(monthly_amount, annual_return_pct, months, current_value); "
                       "required_sip(target, annual_return_pct, months, current_value); "
                       "lumpsum_future_value(amount, annual_return_pct, years); "
                       "inflation_adjust(amount, inflation_pct, years); ratio(numerator, denominator); "
                       "arithmetic(expression) - several expressions may be separated by ';' to compute them in one call.",
        "parameters": {"type": "object", "properties": {
            "operation": {"type": "string", "enum": list(OPERATIONS)},
            **{p: {"type": "number"} for p in (
                "principal", "annual_rate_pct", "months", "months_paid", "outstanding", "emi", "prepayment",
                "monthly_amount", "annual_return_pct", "current_value", "target", "amount", "years",
                "inflation_pct", "numerator", "denominator")},
            "mode": {"type": "string", "enum": ["reduce_tenure", "reduce_emi"]},
            "expression": {"type": "string"}},
            "required": ["operation"]}}},
    {"type": "function", "function": {
        "name": "simulate_scenario",
        "description": (
            "Project household cash flow, emergency buffer, goals (G1 Pavithra education, G2 house down payment) "
            "and loans month by month from 2027-01. Returns BASELINE vs SCENARIO. Months are 'YYYY-MM'. "
            "Change types: "
            "{type:'income_change', member:'Raj'|'Mary', new_monthly|pct_change, start, months(optional)}; "
            "{type:'retire', member, start, pension_monthly}; "
            "{type:'expense_change', monthly, start, months, label}; "
            "{type:'one_time', amount, month, label}; "
            "{type:'new_loan', principal, annual_rate_pct, tenure_months, start, down_payment, label}; "
            "{type:'pause_sip', goal_id:'G1'|'G2'|'G5', start, months}; {type:'change_sip', goal_id, monthly, start}; "
            "{type:'loan_prepayment', loan_id:'L01'|'L02', amount, month}; "
            "{type:'lumpsum_to_goal', goal_id, amount, month}; {type:'bonus', amount}. "
            "Default assumptions: salary growth 6%/yr, expense inflation 6%/yr, Rs.2.5L April bonus (50% to G2), "
            "goal-specific returns."),
        "parameters": {"type": "object", "properties": {
            "changes": {"type": "array", "items": {"type": "object"},
                        "description": "List of change objects (empty list = baseline only)."},
            "months": {"type": "integer", "description": "Horizon in months (1-240, default 36)."},
            "assumptions": {"type": "object", "description": "Optional overrides: salary_growth_pct, "
                            "expense_inflation_pct, annual_bonus, bonus_to_goals_pct, emergency_months_rule."}},
            "required": ["changes"]}}},
    {"type": "function", "function": {
        "name": "get_family_rules",
        "description": "Household money rules (who pays what, bonus split, emergency-fund rule, approval rules), "
                       "insurance notes, past decisions, and notes saved in earlier chats.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "save_memory",
        "description": "Save a decision or preference the family states, for future chats.",
        "parameters": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}}},
]


def _dispatch(name: str, args: dict):
    if name == "query_finances":
        return query_finances(args["sql"])
    if name == "search_documents":
        return search_documents(args["query"], k=int(args.get("k") or 5), doc=args.get("doc"))
    if name == "calculate":
        args = dict(args)
        op = args.pop("operation")
        for k in ("months", "months_paid"):
            if k in args and args[k] is not None:
                args[k] = int(args[k])
        return calculate(op, **args)
    if name == "simulate_scenario":
        return simulate_scenario(args.get("changes") or [], int(args.get("months") or 36),
                                 args.get("assumptions"))
    if name == "get_family_rules":
        return get_family_rules()
    if name == "save_memory":
        return save_memory(args["note"])
    return {"error": f"unknown tool {name}"}


@dataclass
class Step:
    tool: str
    args: dict
    result: object
    seconds: float


@dataclass
class AgentResult:
    answer: str
    steps: list[Step] = field(default_factory=list)
    model: str = ""
    usage: dict = field(default_factory=dict)


class FamilyFinanceAgent:
    def __init__(self, model: str = DEFAULT_MODEL):
        self.client = get_client()
        self.model = model
        self.history: list[dict] = []          # conversation memory within a session

    def reset(self):
        self.history = []

    def ask(self, question: str, on_step=None) -> AgentResult:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, *self.history,
                    {"role": "user", "content": question}]
        steps: list[Step] = []
        usage = {"prompt_tokens": 0, "completion_tokens": 0}
        for _ in range(MAX_STEPS):
            resp = self.client.chat.completions.create(model=self.model, messages=messages, tools=TOOLS)
            if resp.usage:
                usage["prompt_tokens"] += resp.usage.prompt_tokens
                usage["completion_tokens"] += resp.usage.completion_tokens
            msg = resp.choices[0].message
            if not msg.tool_calls:
                answer = msg.content or ""
                self.history += [{"role": "user", "content": question},
                                 {"role": "assistant", "content": answer}]
                return AgentResult(answer, steps, self.model, usage)
            messages.append(msg.model_dump(exclude_none=True))
            for call in msg.tool_calls:
                t0 = time.time()
                try:
                    args = json.loads(call.function.arguments or "{}")
                    result = _dispatch(call.function.name, args)
                except Exception as e:  # tool errors go back to the model so it can recover
                    args, result = {"raw": call.function.arguments}, {"error": f"{type(e).__name__}: {e}"}
                step = Step(call.function.name, args, result, round(time.time() - t0, 2))
                steps.append(step)
                if on_step:
                    on_step(step)
                content = json.dumps(result, ensure_ascii=False, default=str)
                if len(content) > MAX_TOOL_CHARS:
                    content = content[:MAX_TOOL_CHARS] + "... [truncated]"
                messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
        return AgentResult("I couldn't finish within the tool-step limit. Try a narrower question.",
                           steps, self.model, usage)
