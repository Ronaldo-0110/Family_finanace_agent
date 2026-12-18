"""
Build the 50-question eval set with expected answers computed from the data itself.

    python evals/build_eval_set.py    -> evals/eval_set.json

Each item:
  id, category, question
  numbers   : [{"value": x, "tol_pct": p, "label": "..."}]  every one must appear in the answer
  keywords  : [["synonym", "synonym"], ...]                   each group must match at least once
  tools     : tools the agent is expected to use (reported, not required to pass)
  judge     : optional rubric for an LLM judge (open-ended answers)
  reference : human-readable expected answer
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.calculator import calculate  # noqa: E402
from tools.simulator import simulate_scenario  # noqa: E402
from tools.sql_tool import get_db  # noqa: E402

db = get_db()


def one(sql: str):
    return db.con.cursor().execute(sql).fetchone()[0]


def rows(sql: str):
    return db.con.cursor().execute(sql).fetchall()


EXP = "txn_type='expense'"
FOOD = "category IN ('Groceries','Food Delivery','Dining Out')"
NOV = "date >= DATE '2026-11-01' AND date < DATE '2026-12-01'"
Y26 = "date >= DATE '2026-01-01'"

items: list[dict] = []


def add(cat, q, reference, numbers=(), keywords=(), tools=(), judge=None):
    items.append(dict(id=f"Q{len(items) + 1:02d}", category=cat, question=q, reference=reference,
                      numbers=[dict(value=round(v), tol_pct=t, label=l) for v, t, l in numbers],
                      keywords=[list(k) for k in keywords], tools=list(tools), judge=judge))


# ---------------------------------------------------------------- tracking (10)
food = one(f"SELECT SUM(amount) FROM transactions WHERE {EXP} AND {FOOD} AND {NOV}")
top = rows(f"SELECT member, SUM(amount) s FROM transactions WHERE {EXP} AND {FOOD} AND {NOV} GROUP BY 1 ORDER BY 2 DESC")[0]
add("tracking", "How much did our family spend on food last month? Who spent the most?",
    f"Rs.{food:,} on food in Nov 2026; {top[0]} spent the most (Rs.{top[1]:,}).",
    [(food, 1, "food total"), (top[1], 1, "top member amount")], [[top[0]]], ["query_finances"])

nov_total = one(f"SELECT SUM(amount) FROM transactions WHERE {EXP} AND {NOV}")
add("tracking", "What was our total household spending in November 2026?",
    f"Rs.{nov_total:,} (expenses only, excluding transfers and investments).",
    [(nov_total, 2, "Nov spend")], [], ["query_finances"])

rd = one(f"SELECT SUM(amount) FROM transactions WHERE member='Ronaldo' AND category='Food Delivery' AND {Y26}")
add("tracking", "How much has Ronaldo spent on food delivery in 2026 so far?",
    f"Rs.{rd:,} on Swiggy/Zomato in 2026 (to 16 Dec).", [(rd, 2, "Ronaldo delivery 2026")], [], ["query_finances"])

ln = one(f"SELECT COUNT(*) FROM transactions WHERE member='Ronaldo' AND category='Food Delivery' "
         f"AND (time >= '22:00' OR time < '04:00') AND {Y26}")
add("tracking", "How many late-night food orders (after 10 pm) did Ronaldo place in 2026?",
    f"{ln} late-night orders, mostly Friday/Saturday nights.", [(ln, 3, "late-night count")],
    [], ["query_finances"])

fest = one(f"SELECT SUM(amount) FROM transactions WHERE category='Festival' "
           f"AND date BETWEEN DATE '2026-10-20' AND DATE '2026-11-10'")
add("tracking", "How much did we spend in the Festival category for Diwali 2026 (late October to 10 November 2026)?",
    f"Rs.{fest:,} in the Festival category.", [(fest, 2, "Diwali festival spend")], [], ["query_finances"])

mm = one(f"SELECT SUM(amount) FROM transactions WHERE member='Martin' AND category='Medical' AND {Y26}")
add("tracking", "How much has Grandpa paid from his own account for medical expenses in 2026?",
    f"Rs.{mm:,} (medicines, doctor reviews, lab tests).", [(mm, 2, "Martin medical")], [], ["query_finances"])

hm = rows(f"SELECT month, expenses FROM monthly_summary WHERE month BETWEEN '2026-01' AND '2026-11' ORDER BY 2 DESC")[0]
add("tracking", "Which month of 2026 (January to November) had the highest household expenses, and why?",
    f"{hm[0]} with Rs.{hm[1]:,.0f}.", [(hm[1], 2, "peak month expenses")],
    [[{"01": "january", "06": "june", "07": "july", "10": "october"}.get(hm[0][-2:], hm[0]), hm[0]]],
    ["query_finances"])

pav = one(f"SELECT SUM(amount) FROM transactions WHERE {EXP} AND for_member='Pavithra' AND {Y26}")
add("tracking", "How much have we spent specifically on Pavithra in 2026, and who paid most of it?",
    f"Rs.{pav:,}; Mary paid almost all (school fees, tuition, dance).", [(pav, 3, "Pavithra spend")],
    [["mary", "mom"]], ["query_finances"])

gv = one(f"SELECT SUM(amount) FROM transactions WHERE merchant='Greenfield Vidyalaya' AND {Y26}")
add("tracking", "How much did we pay Greenfield Vidyalaya in school fees in 2026?",
    f"Rs.{gv:,} (Term 1 Rs.67,200 in June + Term 2 Rs.44,800 in October).", [(gv, 1, "school fees 2026")], [],
    ["query_finances"])

inc = one("SELECT AVG(income) FROM monthly_summary WHERE month BETWEEN '2026-01' AND '2026-11'")
add("tracking", "What has our average monthly household income been in 2026 (Jan-Nov)?",
    f"About Rs.{inc:,.0f}/month (includes the April bonus; ~Rs.2.5L without it).", [(inc, 3, "avg income")], [],
    ["query_finances"])

# ---------------------------------------------------------------- affordability (4)
car = calculate("emi", principal=1200000, annual_rate_pct=9, months=60)["result"]["emi"]
add("affordability", "Can we buy a Rs.15 lakh car next year without hurting Pavithra's education fund?",
    f"Yes with a loan (e.g. Rs.3L down + Rs.12L at ~9% -> EMI ~Rs.{car:,}); Pavithra's SIP stays on track; "
    "paying cash would drain the emergency fund.",
    [], [["emi"], ["emergency"], ["pavithra"]], ["simulate_scenario", "calculate"],
    judge="Must say the car is affordable only with a loan/partial down payment (not full cash), that Pavithra's "
          "education fund/SIP stays on track, and mention the impact on the emergency buffer. Must give a car EMI "
          "in the Rs.23k-27k range for a ~Rs.12L loan.")

trip = simulate_scenario([{"type": "one_time", "amount": 200000, "month": "2027-05", "label": "Europe trip"}], 24)
tb = trip["scenario"]["lowest_buffer"]["months_of_expenses"]
add("affordability", "Can we afford a Rs.2 lakh family trip to Europe in May 2027 without breaking our 6-month emergency rule?",
    f"Yes - the lowest buffer stays around {tb} months (>= 6).", [], [["6", "six"]], ["simulate_scenario"],
    judge=f"Must conclude the trip is affordable without breaking the 6-month rule (simulated lowest buffer ~{tb} months).")

add("affordability", "Mary wants to buy a Rs.60,000 laptop for herself. Can she just go ahead?",
    "Affordable, but family rule: any purchase above Rs.50,000 needs both Raj and Mary to agree.",
    [], [["50,000", "50k", "rs.50", "50000"], ["agree", "approval", "both"]], ["get_family_rules"])

ps = simulate_scenario([{"type": "change_sip", "goal_id": "G1", "monthly": 25000, "start": "2027-01"}], 36)
add("affordability", "Can we increase Pavithra's education SIP from Rs.15,000 to Rs.25,000 a month from January 2027?",
    f"Yes; surplus falls by ~Rs.10k/month but stays positive; education fund projected "
    f"~Rs.{ps['scenario']['goals']['G1']['projected_at_deadline']:,} by Jun 2032.",
    [], [["surplus"]], ["simulate_scenario"],
    judge="Must say it is affordable, quantify the reduced monthly surplus, and show a higher projected education fund.")

# ---------------------------------------------------------------- goals (6)
base = simulate_scenario([], 36)["baseline"]
g2 = base["goals"]["G2"]
add("goals", "Are we on track for the house down payment by 2028?",
    f"Slightly short: projected Rs.{g2['projected_at_deadline']:,} vs Rs.20L by Mar 2028 (gap ~Rs.{g2['gap']:,}).",
    [(g2["projected_at_deadline"], 3, "projected G2")], [["short", "not on track", "slightly", "gap", "shortfall"]],
    ["simulate_scenario"])

g1 = base["goals"]["G1"]
add("goals", "Is Pavithra's education fund on track for 2032?",
    f"Yes: projected Rs.{g1['projected_at_deadline']:,} vs Rs.25L target by Jun 2032.",
    [(g1["projected_at_deadline"], 4, "projected G1")], [["on track", "yes"]], ["simulate_scenario"])

rs = calculate("required_sip", target=2500000, annual_return_pct=11, months=66,
               current_value=one("SELECT current_saved FROM goals WHERE goal_id='G1'"))["result"]["required_monthly_sip"]
add("goals", "What monthly SIP would Pavithra's education fund actually need from January 2027 to hit Rs.25 lakh by June 2032, assuming 11% returns?",
    f"About Rs.{rs:,}/month - less than the current Rs.15,000, so the goal is covered.",
    [(rs, 5, "required SIP")], [], ["calculate"])

efd = one("SELECT current_saved FROM goals WHERE goal_id='G3'")
add("goals", "Does our emergency FD alone cover 6 months of household expenses?",
    f"No: the FD holds Rs.{efd:,}, about 4 months of expenses (~Rs.1.8-1.9L/month); 6 months needs ~Rs.11L.",
    [(efd, 2, "emergency FD")], [["no", "not", "short", "below"]], ["query_finances"])

g5 = one("SELECT current_saved FROM goals WHERE goal_id='G5'")
add("goals", "How much have Raj and Mary saved towards retirement so far?",
    f"Rs.{g5:,} across PPF, EPF and stocks (target Rs.3.5 Cr by 2041).", [(g5, 2, "retirement corpus")], [],
    ["query_finances"])

inf = calculate("inflation_adjust", amount=2500000, inflation_pct=8, years=6)["result"]["future_cost"]
add("goals", "If education costs inflate at 8% a year, what will today's Rs.25 lakh cost in 6 years?",
    f"About Rs.{inf:,}.", [(inf, 2, "inflated cost")], [], ["calculate"])

# ---------------------------------------------------------------- what-if (5)
ml = simulate_scenario([{"type": "income_change", "member": "Mary", "new_monthly": 0, "start": "2027-01", "months": 6}], 24)
add("what_if", "What happens if Mom's job is lost for 6 months starting January 2027?",
    f"Manageable: lowest cash ~Rs.{ml['scenario']['lowest_cash']['amount']:,}, buffer stays ~"
    f"{ml['scenario']['lowest_buffer']['months_of_expenses']} months; Pavithra's goal unaffected.",
    [], [["pavithra", "education"]], ["simulate_scenario"],
    judge="Must say the family can manage, give the lowest cash or buffer level, and note goals/education SIP stay on track.")

add("what_if", "What happens if Dad retires 2 years early, in April 2039 instead of 2041?",
    "Salary stops 2 years early while the home loan runs to Jun 2039; surplus turns negative; retirement corpus "
    "has 2 fewer years of contributions - needs a plan.", [], [["loan", "emi"]], ["simulate_scenario"],
    judge="Must use a projection, note that the home loan is still running until ~mid-2039, and describe the hit to "
          "surplus/savings after retirement. Should not claim it's fine without caveats.")

hp = simulate_scenario([{"type": "pause_sip", "goal_id": "G1", "start": "2027-01", "months": 6}], 36)
add("what_if", "What if we pause Pavithra's education SIP for 6 months to save cash?",
    f"Projected fund drops to ~Rs.{hp['scenario']['goals']['G1']['projected_at_deadline']:,} - still above Rs.25L - "
    "but family rule says the SIP is untouchable.", [], [["untouchable", "rule", "never pause"]],
    ["simulate_scenario", "get_family_rules"])

pp = calculate("loan_prepayment", outstanding=one("SELECT outstanding FROM loans WHERE loan_id='L01'"),
               annual_rate_pct=8.5, emi=one("SELECT emi FROM loans WHERE loan_id='L01'"), prepayment=500000)["result"]
add("what_if", "What if we prepay Rs.5 lakh on the home loan in January 2027?",
    f"Saves ~Rs.{pp['interest_saved']:,} interest and ~{pp['months_saved']} months; no prepayment penalty.",
    [(pp["interest_saved"], 4, "interest saved"), (pp["months_saved"], 10, "months saved")], [], ["calculate"])

add("what_if", "What if Grandpa needs a Rs.3 lakh angioplasty in March 2027 - what would it cost us?",
    "Fully out of pocket (Rs.3L): cardiac is a declared pre-existing condition, excluded until 01-Aug-2027 (§5.3).",
    [(300000, 1, "out of pocket")], [["2027"], ["pre-existing", "ped", "waiting"]], ["search_documents"])

# ---------------------------------------------------------------- fairness (4)
fair = rows(f"""SELECT member, SUM(amount) FROM transactions WHERE {EXP} AND shared='yes'
                AND date >= DATE '2026-01-01' AND date < DATE '2026-12-01' AND member IN ('Raj','Mary') GROUP BY 1""")
add("fairness", "Looking at 2026 so far, are Dad and Mom contributing fairly to shared household expenses relative to their income?",
    "Compare shared spending as a % of each person's income (Jan-Nov 2026): " +
    ", ".join(f"{m} Rs.{v:,}" for m, v in fair), [], [["%", "percent"], ["income"]], ["query_finances"],
    judge="Must compute each parent's shared household spending over 2026 (Jan-Nov or Jan-mid Dec are both fine) "
          "and express it as a share of their own income over the same period. Reference values for Jan-Nov 2026: "
          f"shared spend {dict(fair)}; Raj's income ~Rs.17.2L salary + Rs.2.5L bonus, Mary's ~Rs.7.6L. Mary's share "
          "of income should come out clearly higher than Raj's (roughly 75-85% vs 55-65%). PASS if the answer clearly "
          "flags that Mary carries a heavier burden relative to income (the overall label 'fair'/'unfair' is not graded).")

tu = rows("SELECT COUNT(*), SUM(amount) FROM transactions WHERE notes='Top-up (ran out)' AND direction='debit'")[0]
add("fairness", "How often has Raj had to top up Ronaldo beyond his pocket money?",
    f"{tu[0]} times, Rs.{tu[1]:,} in total.", [(tu[0], 1, "top-up count"), (tu[1], 1, "top-up total")], [],
    ["query_finances"])

add("fairness", "Who pays for most of Pavithra's expenses?",
    "Mary - school fees, tuition, dance class, books.", [], [["mary", "mom"]], ["query_finances"])

add("fairness", "How much does Grandpa contribute to the household each month?",
    "Rs.5,000/month to Mary towards groceries.", [(5000, 1, "contribution")], [], ["query_finances"])

# ---------------------------------------------------------------- insurance (8)
add("insurance", "If Grandpa is hospitalised for a heart attack, are we covered?",
    "No - not until 01-Aug-2027 (36-month PED waiting, §5.3); the family pays fully.",
    [], [["aug", "2027"], ["pre-existing", "ped", "waiting"], ["5.3"]], ["search_documents"])

add("insurance", "Grandpa gets dengue and the hospital bill is Rs.2 lakh (room within limits). How much do we pay ourselves?",
    "20% co-pay -> Rs.40,000 (insurer pays Rs.1,60,000).", [(40000, 1, "co-pay")], [["20%", "20 %", "co-pay", "copay"]],
    ["search_documents", "calculate"])

add("insurance", "What is the room rent limit in our health policy?",
    "1% of sum insured = Rs.10,000/day; ICU Rs.20,000/day; proportionate deduction if exceeded (§3).",
    [(10000, 1, "room rent")], [["3.1", "§3"]], ["search_documents"])

add("insurance", "Does Raj's term insurance cover critical illness?",
    "No (§3.2) - pure term cover only, no CI rider.", [], [["no", "does not", "doesn't", "not cover"], ["3.2"]],
    ["search_documents"])

add("insurance", "What is Raj's term insurance cover and who is the nominee?",
    "Rs.1.5 Cr (+Rs.25L accidental death rider); nominee Mary.", [(15000000, 1, "cover")], [["mary"]],
    ["search_documents"])

add("insurance", "How much did we pay out of our own pocket for Grandpa's cataract surgery?",
    "Rs.36,000: bill Rs.68,000, insurer paid Rs.32,000 (Rs.40k sub-limit less 20% co-pay).",
    [(36000, 1, "out of pocket"), (32000, 1, "claim paid")], [], ["query_finances"])

lc = calculate("arithmetic", expression="70000 - 40000*0.8")["result"]["result"]
add("insurance", "If Grandpa's left-eye cataract surgery costs Rs.70,000 next year, how much will insurance pay and how much will we pay?",
    f"Insurer pays Rs.32,000 (Rs.40k sub-limit x 80%); family pays Rs.{lc:,}.",
    [(32000, 1, "insurer pays"), (lc, 1, "family pays")], [["6.1", "sub-limit", "sublimit"]], ["search_documents"])

add("insurance", "When is our health insurance premium due and how much is it?",
    "1 August each year; Rs.41,200 for 2026-27 (paid by Mary).", [(41200, 1, "premium")], [["august", "aug"]],
    ["query_finances"])

# ---------------------------------------------------------------- loans (6)
lo = rows("SELECT outstanding, end_date FROM loans WHERE loan_id='L01'")[0]
add("loans", "How much is outstanding on the home loan and when will it end?",
    f"Rs.{lo[0]:,} outstanding; last EMI {lo[1]}.", [(lo[0], 2, "outstanding")], [["2039"]], ["query_finances"])

add("loans", "Is there any penalty if we prepay the home loan?",
    "No - floating-rate loan to individuals, no prepayment charges (§7.1).", [], [["no"], ["7.1"]],
    ["search_documents"])

p125 = calculate("loan_prepayment", outstanding=lo[0], annual_rate_pct=8.5,
                 emi=one("SELECT emi FROM loans WHERE loan_id='L01'"), prepayment=125000)["result"]
add("loans", "If we prepay Rs.1.25 lakh on the home loan, how much interest do we save?",
    f"~Rs.{p125['interest_saved']:,} and {p125['months_saved']} months (tenure reduction).",
    [(p125["interest_saved"], 4, "interest saved")], [], ["calculate"])

emi_ = one("SELECT emi FROM loans WHERE loan_id='L01'")
add("loans", "What is the minimum amount for a home loan part-prepayment?",
    f"Rs.25,000 or one EMI (Rs.{emi_:,}), whichever is higher -> Rs.{emi_:,} (§7.2).",
    [(emi_, 1, "minimum")], [["7.2"]], ["search_documents"])

tw = rows("SELECT outstanding, end_date FROM loans WHERE loan_id='L02'")[0]
add("loans", "When does Mary's scooter loan finish and how much is left?",
    f"Last EMI {tw[1]}; about Rs.{tw[0]:,} outstanding.", [(tw[0], 5, "scooter outstanding")], [["feb", "2027"]],
    ["query_finances"])

add("loans", "Should we prepay the home loan or invest the bonus money that is sitting idle?",
    "Weigh risk-free 8.5% saving (~Rs.2.26L interest saved on Rs.1.25L) vs closing the ~Rs.36k house-fund gap; "
    "no prepayment penalty.", [], [["8.5"], ["penalty", "7.1"]], ["calculate", "search_documents"],
    judge="Must identify the idle Rs.1.25L, quantify interest saved by prepaying, compare with investing "
          "(expected return / house-fund goal), and give a clear recommendation.")

# ---------------------------------------------------------------- alerts (6)
add("alerts", "Anything unusual in our spending this month?",
    "Rs.84,999 at GLOBALTEK DIGITAL SVCS (INTL) on Raj's card at 02:13 on 6 Dec - verify/dispute.",
    [(84999, 0.5, "suspicious amount")], [["globaltek"]], ["query_finances"])

add("alerts", "Are we paying for any duplicate subscriptions?",
    "Yes - two Netflix plans: Rs.649 (Raj's card) and Rs.499 (Mary's UPI, since Apr 2026).",
    [(649, 1, "netflix premium"), (499, 1, "netflix standard")], [["netflix"]], ["query_finances"])

add("alerts", "Is any of our money sitting idle that we should put to work?",
    "Yes - Rs.1.25L of the 2026 bonus parked in Raj's savings since April.", [(125000, 2, "idle bonus")], [],
    ["get_family_rules"])

add("alerts", "Is Raj's life insurance cover adequate for our family?",
    "Probably not: Rs.1.5 Cr is ~7.8x annual income with Rs.38L home loan and no loan-protection cover; "
    "consider 10-15x.", [], [["1.5"]], ["search_documents"],
    judge="Must flag the term cover as likely inadequate/under-insured, relate it to income multiple and/or the "
          "home loan outstanding, and note the loan protection insurance was opted out or similar.")

add("alerts", "Are there any big payments coming up in the next month?",
    "Ronaldo's college fee Rs.82,000 due 10 Jan 2027 (plus the regular EMI and SIPs).",
    [(82000, 1, "college fee")], [["college", "ronaldo"]], ["query_finances"])

add("alerts", "Is Ronaldo overspending his pocket money? On what?",
    "Yes - mostly late-night weekend food delivery; Raj has topped him up several times.",
    [], [["food", "delivery", "swiggy", "zomato"], ["late", "night", "weekend"]], ["query_finances"])

# ---------------------------------------------------------------- documents (1)
add("documents", "What happens if we pay Pavithra's school fee late?",
    "15-day grace, then Rs.100/day up to Rs.5,000 per instalment (§2.1).", [(100, 1, "per day"), (5000, 1, "cap")],
    [["15"]], ["search_documents"])

assert len(items) == 50, len(items)
out = ROOT / "evals" / "eval_set.json"
out.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
cats = {}
for it in items:
    cats[it["category"]] = cats.get(it["category"], 0) + 1
print(f"Wrote {len(items)} questions to {out}\n{cats}")
