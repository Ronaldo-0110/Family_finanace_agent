"""
Sahaya Family Finance Agent - Streamlit app.

    .venv\\Scripts\\streamlit run app.py

Tabs: Chat (agent with a live tool trace) | Dashboard | Goals & loans | Alerts
"""
from __future__ import annotations

import hmac
import json
import os
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from agent.agent import DEFAULT_MODEL, FamilyFinanceAgent
from tools.llm_client import chat_models, provider
from tools.simulator import simulate_scenario
from tools.sql_tool import get_db

AS_OF = date(2026, 12, 16)
MODELS = [DEFAULT_MODEL] + [m for m in chat_models() if m != DEFAULT_MODEL]
EXAMPLES = [
    "How much did our family spend on food last month? Who spent the most?",
    "Can we buy a 15 lakh car next year without hurting Pavithra's education fund?",
    "Are we on track for the house down payment by 2028?",
    "What happens if Mom's job is lost for 6 months?",
    "Are Dad and Mom contributing fairly to household expenses relative to income?",
    "If Grandpa is hospitalised, are we covered? How much would we pay ourselves?",
    "Should we prepay the home loan or invest the idle bonus?",
    "Anything unusual in our spending this month?",
]

st.set_page_config(page_title="Sahaya Family Finance Agent", page_icon="🏠", layout="wide")


# ---------------------------------------------------------------- access gate
# When APP_PASSWORD is set (it is on Azure), visitors must enter it before the app runs,
# so strangers who find the public URL cannot spend the LLM budget.
def _require_password():
    expected = os.getenv("APP_PASSWORD")
    if not expected or st.session_state.get("authed"):
        return
    st.title("🏠 Sahaya Family Finance Agent")
    with st.form("login"):
        pw = st.text_input("Password", type="password")
        ok = st.form_submit_button("Enter")
    if ok and hmac.compare_digest(pw.encode(), expected.encode()):
        st.session_state.authed = True
        st.rerun()
    if ok:
        st.error("Wrong password.")
    st.stop()


_require_password()


# ---------------------------------------------------------------- data helpers
@st.cache_data(show_spinner=False)
def q(sql: str) -> pd.DataFrame:
    return get_db().con.cursor().execute(sql).df()


@st.cache_data(show_spinner=False)
def baseline() -> dict:
    return simulate_scenario([], 36)["baseline"]


def inr(x: float) -> str:
    """Indian-style short format: Rs.1.5 Cr / Rs.38.4 L / Rs.24,910."""
    if x is None or pd.isna(x):
        return "-"
    s = "-" if x < 0 else ""
    x = abs(float(x))
    if x >= 1e7:
        return f"{s}₹{x / 1e7:.2f} Cr"
    if x >= 1e5:
        return f"{s}₹{x / 1e5:.2f} L"
    n = f"{x:,.0f}"
    return f"{s}₹{n}"


def ask_agent(question: str):
    st.session_state.pending = question


# ---------------------------------------------------------------- session state
if "messages" not in st.session_state:
    st.session_state.messages = []
if "model" not in st.session_state:
    st.session_state.model = DEFAULT_MODEL

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("🏠 Sahaya Family")
    st.caption(f"Data as of {AS_OF:%d %b %Y} · Velachery, Chennai")
    members = q("SELECT name, full_name, age, role, monthly_income, income_type FROM members")
    icons = {"Father": "👨", "Mother": "👩", "Son": "🧑", "Daughter": "👧", "Grandfather": "👴"}
    for _, m in members.iterrows():
        inc = f"{inr(m.monthly_income)}/mo {m.income_type.replace('_', ' ')}" if m.monthly_income else "dependant"
        st.markdown(f"{icons.get(m.role, '•')} **{m.full_name}** ({m.age}) - {m.role}  \n"
                    f"<span style='color:gray;font-size:0.85em'>{inc}</span>", unsafe_allow_html=True)
    st.divider()
    model = st.selectbox(f"Model ({provider()})", MODELS, index=MODELS.index(st.session_state.model))
    if model != st.session_state.model or "agent" not in st.session_state:
        old = st.session_state.get("agent")
        st.session_state.agent = FamilyFinanceAgent(model=model)
        if old:
            st.session_state.agent.history = old.history
        st.session_state.model = model
    if st.button("🧹 New chat", width="stretch"):
        st.session_state.messages = []
        st.session_state.agent.reset()
        st.rerun()
    st.caption("Tools: SQL (DuckDB) · RAG over policy PDFs (Chroma) · calculator · what-if simulator · family memory")

tab_chat, tab_dash, tab_goals, tab_alerts = st.tabs(["💬 Ask the agent", "📊 Dashboard", "🎯 Goals & loans", "🚨 Alerts"])


# ---------------------------------------------------------------- chat
def render_steps(steps: list[dict]):
    for i, s in enumerate(steps, 1):
        st.markdown(f"**{i}. `{s['tool']}`** · {s['seconds']}s")
        args = s["args"]
        if s["tool"] == "query_finances":
            st.code(args.get("sql", ""), language="sql")
        else:
            st.code(json.dumps(args, indent=1, ensure_ascii=False), language="json")
        res = s["result"]
        if isinstance(res, dict) and "rows" in res:
            st.dataframe(pd.DataFrame(res["rows"], columns=res["columns"]), hide_index=True,
                         width="stretch", height=min(35 * (len(res["rows"]) + 1) + 3, 250))
        elif isinstance(res, list):  # RAG hits
            for h in res:
                st.markdown(f"- **{h['citation']}** (score {h['score']}): {h['text'].splitlines()[-1][:220]}")
        else:
            txt = json.dumps(res, ensure_ascii=False, default=str)
            st.caption(txt[:600] + ("…" if len(txt) > 600 else ""))


def step_to_dict(step) -> dict:
    return dict(tool=step.tool, args=step.args, result=step.result, seconds=step.seconds)


with tab_chat:
    if not st.session_state.messages:
        st.markdown("#### Ask anything about the family's money")
        st.caption("The agent plans, queries the data, reads the policy documents, runs calculations and what-if "
                   "simulations, and cites its sources. Try one:")
        cols = st.columns(2)
        for i, ex in enumerate(EXAMPLES):
            cols[i % 2].button(ex, key=f"ex{i}", on_click=ask_agent, args=(ex,), width="stretch")

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"], avatar="🧑‍💼" if msg["role"] == "user" else "🤖"):
            st.markdown(msg["content"])
            if msg.get("steps"):
                with st.expander(f"🔧 How I worked this out - {len(msg['steps'])} tool calls · "
                                 f"{msg['meta']}"):
                    render_steps(msg["steps"])

    prompt = st.session_state.pop("pending", None)
    typed = st.chat_input("Ask about spending, goals, loans, insurance, what-ifs…")
    prompt = typed or prompt
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user", avatar="🧑‍💼"):
            st.markdown(prompt)
        with st.chat_message("assistant", avatar="🤖"):
            status = st.status("Planning…", expanded=True)
            labels = {"query_finances": "🗄️ Querying finances", "search_documents": "📄 Reading documents",
                      "calculate": "🧮 Calculating", "simulate_scenario": "📈 Simulating scenario",
                      "get_family_rules": "📒 Checking family rules", "save_memory": "💾 Saving to memory"}

            def on_step(step):
                detail = step.args.get("sql") or step.args.get("query") or step.args.get("operation") or ""
                detail = " ".join(str(detail).split())[:110]
                status.write(f"{labels.get(step.tool, step.tool)} · `{detail}`")
                status.update(label=f"{labels.get(step.tool, step.tool)}…")

            try:
                res = st.session_state.agent.ask(prompt, on_step=on_step)
                status.update(label=f"Done - {len(res.steps)} tool calls", state="complete", expanded=False)
                meta = (f"{res.model} · {res.usage.get('prompt_tokens', 0):,} in / "
                        f"{res.usage.get('completion_tokens', 0):,} out tokens")
                st.markdown(res.answer)
                steps = [step_to_dict(s) for s in res.steps]
                st.session_state.messages.append(
                    {"role": "assistant", "content": res.answer, "steps": steps, "meta": meta})
                st.rerun()
            except Exception as e:
                status.update(label="Error", state="error")
                st.error(f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------- dashboard
with tab_dash:
    ms = q("SELECT * FROM monthly_summary WHERE month < '2026-12'")
    y26 = ms[ms.month >= "2026-01"]
    avg_inc, avg_exp, avg_inv = y26.income.mean(), y26.expenses.mean(), y26.investments.mean()
    efd = q("SELECT current_saved FROM goals WHERE goal_id='G3'").iloc[0, 0]
    c = st.columns(6)
    c[0].metric("Avg monthly income (2026)", inr(avg_inc), help="Includes Raj's April bonus")
    c[1].metric("Avg monthly expenses", inr(avg_exp))
    c[2].metric("Avg invested / month", inr(avg_inv))
    c[3].metric("Avg surplus / month", inr(avg_inc - avg_exp - avg_inv))
    c[4].metric("Savings rate", f"{100 * (avg_inc - avg_exp) / avg_inc:.0f}%")
    c[5].metric("Emergency FD cover", f"{efd / avg_exp:.1f} months", delta=f"{efd / avg_exp - 6:.1f} vs 6-month rule",
                delta_color="normal")

    st.markdown("##### Income vs expenses vs investments")
    long = ms.melt("month", ["income", "expenses", "investments"], "type", "amount")
    st.altair_chart(alt.Chart(long).mark_line(point=True).encode(
        x=alt.X("month:N", title=None), y=alt.Y("amount:Q", title="₹"),
        color=alt.Color("type:N", scale=alt.Scale(range=["#2a9d8f", "#e76f51", "#457b9d"])),
        tooltip=["month", "type", alt.Tooltip("amount:Q", format=",.0f")]).properties(height=280),
        width="stretch")
    st.caption("Spikes: January (Pongal + Ronaldo's college fee), June (school fees), October/November (Diwali, "
               "school Term 2), April income jump = bonus.")

    left, right = st.columns(2)
    with left:
        st.markdown("##### Last month (Nov 2026) by category")
        cat = q("""SELECT category, SUM(amount) amount FROM transactions WHERE txn_type='expense'
                   AND date >= DATE '2026-11-01' AND date < DATE '2026-12-01' GROUP BY 1 ORDER BY 2 DESC""")
        st.altair_chart(alt.Chart(cat).mark_bar(color="#457b9d").encode(
            x=alt.X("amount:Q", title="₹"), y=alt.Y("category:N", sort="-x", title=None),
            tooltip=["category", alt.Tooltip("amount:Q", format=",.0f")]).properties(height=380),
            width="stretch")
    with right:
        st.markdown("##### Who pays (2026) - shared vs personal")
        who = q("""SELECT member, CASE WHEN shared='yes' THEN 'shared household' ELSE 'personal' END AS kind,
                   SUM(amount) amount FROM transactions WHERE txn_type='expense' AND date >= DATE '2026-01-01'
                   GROUP BY 1, 2""")
        st.altair_chart(alt.Chart(who).mark_bar().encode(
            x=alt.X("amount:Q", title="₹"), y=alt.Y("member:N", sort="-x", title=None),
            color=alt.Color("kind:N", scale=alt.Scale(range=["#f4a261", "#2a9d8f"])),
            tooltip=["member", "kind", alt.Tooltip("amount:Q", format=",.0f")]).properties(height=200),
            width="stretch")
        st.markdown("##### Fairness - shared spending as % of own income (2026)")
        fair = q("""WITH inc AS (SELECT member, SUM(amount) income FROM transactions
                                 WHERE txn_type='income' AND date >= DATE '2026-01-01' GROUP BY 1),
                         sh AS (SELECT member, SUM(amount) shared FROM transactions WHERE txn_type='expense'
                                AND shared='yes' AND date >= DATE '2026-01-01' GROUP BY 1)
                    SELECT member, income, shared, ROUND(100*shared/income, 1) AS pct_of_income
                    FROM inc JOIN sh USING (member) WHERE member IN ('Raj','Mary') ORDER BY member DESC""")
        fair_disp = fair.assign(income=fair.income.map(inr), shared=fair.shared.map(inr),
                                pct_of_income=fair.pct_of_income.map(lambda v: f"{v:.0f}%"))
        st.dataframe(fair_disp, hide_index=True, width="stretch")

    st.markdown("##### Ronaldo's food delivery - when does he order?")
    rn = q("""SELECT dayname(date) AS day, CASE WHEN time >= '22:00' OR time < '04:00' THEN 'late night (10pm-4am)'
              ELSE 'daytime' END AS slot, COUNT(*) AS orders FROM transactions
              WHERE member='Ronaldo' AND category='Food Delivery' GROUP BY 1, 2""")
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    st.altair_chart(alt.Chart(rn).mark_bar().encode(
        x=alt.X("day:N", sort=days, title=None), y=alt.Y("orders:Q"),
        color=alt.Color("slot:N", scale=alt.Scale(range=["#adb5bd", "#6a4c93"])),
        tooltip=["day", "slot", "orders"]).properties(height=220), width="stretch")


# ---------------------------------------------------------------- goals & loans
with tab_goals:
    goals = q("SELECT * FROM goals")
    proj = baseline()["goals"]
    for _, g in goals.iterrows():
        pct = min(g.current_saved / g.target_amount, 1.0) if g.target_amount else 0
        a, b = st.columns([3, 2])
        with a:
            st.markdown(f"**{g.goal}** · {g.priority} priority · due {g.deadline}")
            st.progress(pct, text=f"{inr(g.current_saved)} of {inr(g.target_amount)} ({pct:.0%})")
        with b:
            if g.goal_id in proj:
                p = proj[g.goal_id]
                badge = "🟢 On track" if p["on_track"] else "🟠 Short"
                st.markdown(f"{badge} - projected **{inr(p['projected_at_deadline'])}** by deadline "
                            f"({'surplus' if p['gap'] < 0 else 'gap'} {inr(abs(p['gap']))})")
            elif g.goal_id == "G3":
                need = 6 * avg_exp
                st.markdown(f"{'🟢' if g.current_saved >= need else '🔴'} 6-month rule needs **{inr(need)}** "
                            f"(have {g.current_saved / avg_exp:.1f} months)")
            else:
                st.caption(g.notes)
    st.caption("Projections: simulator baseline (6% salary growth, 6% inflation, goal-specific returns, "
               "50% of April bonus to the house fund).")
    st.divider()
    l, r = st.columns(2)
    with l:
        st.markdown("##### Loans")
        loans = q("""SELECT loan_type, borrower, lender, rate_pct, emi, outstanding, emis_remaining, end_date
                     FROM loans""")
        st.dataframe(loans.assign(emi=loans.emi.map(inr), outstanding=loans.outstanding.map(inr)),
                     hide_index=True, width="stretch")
        st.markdown("##### Accounts")
        acc = q("SELECT account_id, owner, type, name, balance FROM accounts ORDER BY type, owner")
        st.dataframe(acc.assign(balance=acc.balance.map(inr)), hide_index=True, width="stretch", height=300)
    with r:
        st.markdown("##### Investments")
        inv = q("""SELECT member, asset_type, name, invested, current_value, gain_pct, monthly_sip, linked_goal
                   FROM investments ORDER BY current_value DESC""")
        st.dataframe(inv.assign(invested=inv.invested.map(inr), current_value=inv.current_value.map(inr)),
                     hide_index=True, width="stretch")
        alloc = q("SELECT asset_type, SUM(current_value) value FROM investments GROUP BY 1")
        st.altair_chart(alt.Chart(alloc).mark_arc(innerRadius=60).encode(
            theta="value:Q", color=alt.Color("asset_type:N", title="Asset"),
            tooltip=["asset_type", alt.Tooltip("value:Q", format=",.0f")]).properties(height=260),
            width="stretch")


# ---------------------------------------------------------------- alerts
def next_due(row) -> date | None:
    start = AS_OF + timedelta(days=1)
    for k in range(0, 400):
        d = start + timedelta(days=k)
        if d.day != int(row.due_day):
            continue
        f = row.frequency
        if f == "monthly" or (f == "bimonthly" and d.month % 2 == 1):
            return d
        if f == "yearly" and str(d.month) == str(row.due_month):
            return d
        if f == "semi-annual" and str(d.month) in str(row.due_month).split(","):
            return d
    return None


with tab_alerts:
    st.caption("Rule-based checks over the data. Click 'Ask the agent' to get a full explanation, then open the "
               "💬 tab.")
    alerts = []
    unusual = q("""WITH p AS (SELECT member, quantile_cont(amount, 0.99) p99 FROM transactions
                    WHERE txn_type='expense' AND date < DATE '2026-12-01' GROUP BY member)
                   SELECT t.date, t.time, t.member, t.merchant, t.amount FROM transactions t JOIN p USING (member)
                   WHERE t.txn_type='expense' AND t.date >= DATE '2026-12-01' AND t.amount > p.p99""")
    for _, u in unusual.iterrows():
        alerts.append(("🔴", "Unusual transaction",
                       f"{inr(u.amount)} at **{u.merchant}** on {u.member}'s account, {u.date:%d %b} {u.time} - "
                       "far above normal spending. Verify / dispute.",
                       "Anything unusual in our spending this month?"))
    dup = q("""SELECT merchant, LIST(DISTINCT member) payers, COUNT(DISTINCT account_id) n FROM transactions
               WHERE category='Subscriptions' AND date >= DATE '2026-09-16' GROUP BY 1 HAVING n > 1""")
    for _, d in dup.iterrows():
        alerts.append(("🟠", "Duplicate subscription",
                       f"**{d.merchant}** is being paid from {d.n} accounts ({', '.join(d.payers)}).",
                       "Are we paying for any duplicate subscriptions?"))
    if efd < 6 * avg_exp:
        alerts.append(("🟠", "Emergency fund below rule",
                       f"Emergency FD {inr(efd)} = {efd / avg_exp:.1f} months of expenses; rule is 6 months "
                       f"({inr(6 * avg_exp)}).", "Does our emergency FD alone cover 6 months of household expenses?"))
    ped_days = (date(2027, 8, 1) - AS_OF).days
    alerts.append(("🟠", "Insurance gap - Grandpa",
                   f"Martin's heart/diabetes/BP conditions are excluded for another **{ped_days} days** "
                   "(until 01-Aug-2027, policy §5.3); 20% co-pay applies to all his claims.",
                   "If Grandpa is hospitalised, are we covered? How much would we pay ourselves?"))
    alerts.append(("🟡", "Idle cash", "₹1.25 L of the 2026 bonus has been parked in Raj's savings since April.",
                   "Should we prepay the home loan or invest the idle bonus?"))
    late = q("""SELECT COUNT(*) n, SUM(amount) s FROM transactions WHERE member='Ronaldo' AND category='Food Delivery'
                AND (time >= '22:00' OR time < '04:00') AND date >= DATE '2026-11-01' AND date < DATE '2026-12-01'""").iloc[0]
    alerts.append(("🟡", "Ronaldo's late-night orders",
                   f"{int(late.n)} late-night food orders last month ({inr(late.s)}), out of ₹8,000 pocket money.",
                   "Is Ronaldo overspending his pocket money? On what?"))

    for i, (icon, title, text, question) in enumerate(alerts):
        with st.container(border=True):
            a, b = st.columns([5, 1])
            a.markdown(f"{icon} **{title}**  \n{text}")
            b.button("Ask the agent", key=f"al{i}", on_click=ask_agent, args=(question,), width="stretch")

    st.markdown("##### Upcoming payments (next 45 days)")
    rec = q("SELECT name, member, amount, frequency, due_day, due_month, end_date FROM recurring")
    rec["next_due"] = rec.apply(next_due, axis=1)
    rec = rec[rec.next_due.notna() & (rec.next_due <= AS_OF + timedelta(days=45))]
    rec = rec[(rec.end_date.isna()) | (rec.end_date.astype(str) >= str(AS_OF)) | (rec.end_date.astype(str) == "")]
    rec = rec.sort_values("next_due")
    st.dataframe(rec.assign(amount=rec.amount.map(inr))[["next_due", "name", "member", "amount", "frequency"]],
                 hide_index=True, width="stretch")
