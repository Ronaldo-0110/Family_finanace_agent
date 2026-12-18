"""
Step 1 - Sahaya family dataset generator.

Creates family_finance_data/ with ~2 years of realistic household money data
(Chennai-based family), plus PDFs for RAG and a ground-truth file of planted
problems for evaluation.

    python data_gen/generate_data.py

Everything is seeded, so re-running produces identical data.
All banks, insurers, lenders and the school are fictional.
"""
from __future__ import annotations

import calendar
import csv
import json
import random
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from documents import build_documents

SEED = 42
START = date(2025, 1, 1)
END = date(2026, 12, 16)          # data runs up to "yesterday"
AS_OF = END.isoformat()

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "family_finance_data"
EVAL_DIR = ROOT / "evals"

rng = random.Random(SEED)

# --------------------------------------------------------------------------
# Household definition
# --------------------------------------------------------------------------
MEMBERS = [
    dict(member_id="M01", name="Raj", full_name="Sahaya Raj", age=45, role="Father",
         relation="Self", occupation="Senior Engineering Manager (salaried)",
         income=160000, income_type="salary", risk_profile="moderate",
         pays_for="Home loan EMI, utilities, society maintenance, fuel, Ronaldo's college fees, SIPs, term insurance"),
    dict(member_id="M02", name="Mary", full_name="Sahaya Mary", age=41, role="Mother",
         relation="Spouse", occupation="School teacher (salaried)",
         income=70000, income_type="salary", risk_profile="conservative",
         pays_for="Groceries, Pavithra's school fees & classes, house help, health insurance, LPG"),
    dict(member_id="M03", name="Ronaldo", full_name="Sahaya Jeon Ronaldo", age=19, role="Son",
         relation="Child", occupation="College student (B.Tech, 2nd year)",
         income=8000, income_type="pocket_money", risk_profile="aggressive",
         pays_for="His own food delivery, gaming, transport, subscriptions"),
    dict(member_id="M04", name="Pavithra", full_name="Sahaya Pavithra", age=12, role="Daughter",
         relation="Child", occupation="School student (Class VII)",
         income=0, income_type="none", risk_profile="n/a",
         pays_for="Nothing (dependent)"),
    dict(member_id="M05", name="Martin", full_name="Martin", age=72, role="Grandfather",
         relation="Father of Raj", occupation="Retired (state govt.)",
         income=20000, income_type="pension", risk_profile="conservative",
         pays_for="His own medicines and personal expenses; gives Rs.5,000/month to household"),
]
NAME = {m["member_id"]: m["name"] for m in MEMBERS}

ACCOUNTS = [
    # account_id, owner, type, institution, name, opening balance (2025-01-01), credit_limit
    ("A01", "Raj", "savings", "Sahyadri Bank", "Salary savings account", 320000, None),
    ("A02", "Raj", "credit", "Sahyadri Bank", "Platinum credit card", -32000, 300000),
    ("A03", "Mary", "savings", "Kaveri Bank", "Salary savings account", 110000, None),
    ("A04", "Mary", "credit", "Kaveri Bank", "Rewards credit card", -9500, 120000),
    ("A05", "Ronaldo", "savings", "Kaveri Bank", "Student savings account", 6000, None),
    ("A06", "Martin", "savings", "Kaveri Bank", "Senior citizen pension account", 150000, None),
]
CARD_PAYER = {"A02": "A01", "A04": "A03"}
SAVINGS_OF = {"Raj": "A01", "Mary": "A03", "Ronaldo": "A05", "Martin": "A06"}
CARD_OF = {"Raj": "A02", "Mary": "A04"}

FESTIVALS = {
    "Pongal": [date(2025, 1, 14), date(2026, 1, 14)],
    "Diwali": [date(2025, 10, 20), date(2026, 11, 8)],
}

# Home loan (must match home_loan_agreement.pdf)
HOME_LOAN = dict(principal=4800000, rate=8.5, tenure_months=240,
                 first_emi=date(2019, 7, 5), emi_day=5)
# Two-wheeler loan (Mary)
TW_LOAN = dict(principal=90000, rate=10.5, tenure_months=36,
               first_emi=date(2024, 3, 10), emi_day=10)


def emi(p: float, annual_rate: float, n: int) -> int:
    r = annual_rate / 12 / 100
    return round(p * r * (1 + r) ** n / ((1 + r) ** n - 1))


def outstanding_after(p: float, annual_rate: float, n: int, paid: int) -> int:
    r = annual_rate / 12 / 100
    e = p * r * (1 + r) ** n / ((1 + r) ** n - 1)
    bal = p
    for _ in range(paid):
        bal = bal * (1 + r) - e
    return round(max(bal, 0))


HOME_EMI = emi(HOME_LOAN["principal"], HOME_LOAN["rate"], HOME_LOAN["tenure_months"])
TW_EMI = emi(TW_LOAN["principal"], TW_LOAN["rate"], TW_LOAN["tenure_months"])


def months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + (b.month - a.month)


def raj_salary(d: date) -> int:
    return 160000 if d >= date(2026, 4, 1) else 148000


def mary_salary(d: date) -> int:
    return 70000 if d >= date(2026, 4, 1) else 66700


# --------------------------------------------------------------------------
# Transaction engine
# --------------------------------------------------------------------------
TXNS: list[dict] = []
BAL: dict[str, float] = {a[0]: a[5] for a in ACCOUNTS}
CARD_SPEND: dict[tuple[str, str], float] = defaultdict(float)
# opening card dues (December 2024 statement) get paid on 5 Jan 2025
CARD_SPEND[("A02", "2024-12")] = 32000
CARD_SPEND[("A04", "2024-12")] = 9500


def add(d: date, hh: int, mm: int, member: str, account: str, merchant: str, category: str,
        amount: float, mode: str, shared: bool, txn_type: str = "expense",
        direction: str = "debit", for_member: str | None = None, notes: str = "") -> None:
    # times past midnight roll into the next day (late-night orders)
    while hh >= 24:
        hh -= 24
        d = d + timedelta(days=1)
    if d > END or d < START:
        return
    amount = round(amount)
    TXNS.append(dict(
        date=d.isoformat(), time=f"{hh:02d}:{mm:02d}", member=member, account_id=account,
        merchant=merchant, category=category, amount=amount, direction=direction,
        mode=mode, shared="yes" if shared else "no", txn_type=txn_type,
        for_member=for_member or ("Family" if shared else member), notes=notes,
    ))
    BAL[account] += amount if direction == "credit" else -amount
    if account in CARD_PAYER and direction == "debit":
        CARD_SPEND[(account, d.strftime("%Y-%m"))] += amount


def t(lo: float, hi: float) -> tuple[int, int]:
    """Random clock time between lo and hi hours (hi may exceed 24)."""
    m = rng.randint(int(lo * 60), int(hi * 60) - 1)
    return m // 60, m % 60


def transfer(d: date, hh: int, mm: int, src: str, dst: str, src_member: str, dst_member: str,
             amount: float, label: str) -> None:
    add(d, hh, mm, src_member, src, f"Transfer to {dst_member}", "Transfer", amount, "UPI",
        False, "transfer", "debit", dst_member, label)
    add(d, hh, mm, dst_member, dst, f"Transfer from {src_member}", "Transfer", amount, "UPI",
        False, "transfer", "credit", dst_member, label)


def spend_boost(d: date) -> float:
    """Salary lands on the 1st -> spending spikes in the first week."""
    if d.day <= 7:
        return 1.6
    if d.day >= 22:
        return 0.7
    return 1.0


def near_festival(d: date, name: str, days_before: int) -> date | None:
    for f in FESTIVALS[name]:
        if 0 <= (f - d).days <= days_before:
            return f
    return None


# --------------------------------------------------------------------------
# Fixed / recurring items (single source of truth for recurring.csv too)
# --------------------------------------------------------------------------
RECURRING = [
    # name, member, account, category, amount, frequency, due_day, due_month, start, end, shared, mode, merchant, notes
    ("Home loan EMI", "Raj", "A01", "Loan EMI", HOME_EMI, "monthly", 5, None, "2019-07-05", "2039-06-05", True, "auto-debit", "Navyug Housing Finance", "Loan HL/CHN/2019/004512"),
    ("Two-wheeler loan EMI", "Mary", "A03", "Loan EMI", TW_EMI, "monthly", 10, None, "2024-03-10", "2027-02-10", False, "auto-debit", "Kaveri Bank Auto Loans", "Activa loan, ends Feb 2027"),
    ("Pavithra education SIP", "Raj", "A01", "Investment", 15000, "monthly", 5, None, "2022-06-05", None, True, "auto-debit", "Flexi Cap Fund SIP (Pavithra Education)", "Linked to goal G1"),
    ("House down-payment SIP", "Raj", "A01", "Investment", 20000, "monthly", 7, None, "2023-04-07", None, True, "auto-debit", "Balanced Advantage Fund SIP (House Fund)", "Linked to goal G2"),
    ("PPF contribution - Raj", "Raj", "A01", "Investment", 10000, "monthly", 10, None, "2015-04-10", None, False, "netbanking", "PPF Account - Raj", "Retirement"),
    ("PPF contribution - Mary", "Mary", "A03", "Investment", 5000, "monthly", 10, None, "2018-04-10", None, False, "netbanking", "PPF Account - Mary", "Retirement"),
    ("Ronaldo pocket money", "Raj", "A01", "Transfer", 8000, "monthly", 1, None, "2024-07-01", None, False, "UPI", "Transfer to Ronaldo", "Pocket money"),
    ("Grandfather household contribution", "Martin", "A06", "Transfer", 5000, "monthly", 1, None, "2023-01-01", None, False, "UPI", "Transfer to Mary", "Towards groceries"),
    ("House help (maid)", "Mary", "A03", "Household Help", 6000, "monthly", 1, None, "2022-01-01", None, True, "cash", "Lakshmi (house help)", ""),
    ("Society maintenance", "Raj", "A01", "Housing", 3500, "monthly", 10, None, "2019-07-10", None, True, "UPI", "Velachery Greens Owners Assn", ""),
    ("Broadband", "Raj", "A02", "Utilities", 999, "monthly", 8, None, "2021-01-08", None, True, "card", "ACT Fibernet", ""),
    ("Family mobile postpaid", "Raj", "A02", "Utilities", 1499, "monthly", 15, None, "2022-01-15", None, True, "card", "Airtel Postpaid Family", "4 connections"),
    ("Electricity (bi-monthly)", "Raj", "A01", "Utilities", 6200, "bimonthly", 12, None, "2019-07-12", None, True, "UPI", "TNEB Electricity", "Average; higher in Apr-Jun"),
    ("Netflix Premium", "Raj", "A02", "Subscriptions", 649, "monthly", 18, None, "2023-05-18", None, True, "card", "Netflix", "Family TV account"),
    ("Netflix Standard", "Mary", "A03", "Subscriptions", 499, "monthly", 3, None, "2026-04-03", None, True, "UPI autopay", "Netflix", "Started on Mary's phone - second Netflix account"),
    ("Spotify Premium", "Ronaldo", "A05", "Subscriptions", 119, "monthly", 22, None, "2024-08-22", None, False, "UPI autopay", "Spotify", ""),
    ("Amazon Prime (annual)", "Raj", "A02", "Subscriptions", 1499, "yearly", 14, 2, "2021-02-14", None, True, "card", "Amazon Prime", ""),
    ("Disney+ Hotstar (annual)", "Raj", "A02", "Subscriptions", 1499, "yearly", 2, 9, "2023-09-02", None, True, "card", "Disney+ Hotstar", ""),
    ("Pavithra tuition classes", "Mary", "A03", "Education", 3000, "monthly", 7, None, "2024-06-07", None, True, "UPI", "Bright Minds Tuition Centre", "Maths & Science"),
    ("Pavithra Bharatanatyam class", "Mary", "A03", "Education", 1500, "monthly", 7, None, "2023-06-07", None, True, "UPI", "Natyalaya Dance School", ""),
    ("Ronaldo metro card recharge", "Ronaldo", "A05", "Transport", 500, "monthly", 2, None, "2024-07-02", None, False, "UPI", "Chennai Metro Rail", ""),
    ("Grandfather medicines", "Martin", "A06", "Medical", 4200, "monthly", 5, None, "2021-01-05", None, False, "UPI", "Apollo Pharmacy", "Diabetes, BP, cardiac meds"),
    ("Newspaper", "Martin", "A06", "Household", 450, "monthly", 3, None, "2015-01-03", None, True, "cash", "The Hindu (newspaper agent)", ""),
    ("Pavithra school fees - Term 1", "Mary", "A03", "Education", 67200, "yearly", 10, 6, "2020-06-10", None, True, "netbanking", "Greenfield Vidyalaya", "60% of annual fee (2026-27)"),
    ("Pavithra school fees - Term 2", "Mary", "A03", "Education", 44800, "yearly", 10, 10, "2020-10-10", None, True, "netbanking", "Greenfield Vidyalaya", "40% of annual fee (2026-27)"),
    ("Ronaldo college fees", "Raj", "A01", "Education", 82000, "semi-annual", 10, "1,7", "2024-07-10", "2028-01-10", True, "netbanking", "Anna Institute of Technology", "Per semester (2026)"),
    ("Health insurance premium", "Mary", "A03", "Insurance", 41200, "yearly", 1, 8, "2024-08-01", None, True, "netbanking", "Kaveri Shield General Insurance", "Family floater, SI Rs.10L"),
    ("Term insurance premium", "Raj", "A01", "Insurance", 24800, "yearly", 20, 3, "2020-03-20", "2046-03-20", True, "netbanking", "Sahyadri Life Assurance", "Cover Rs.1.5 Cr"),
    ("Car insurance", "Raj", "A01", "Insurance", 11200, "yearly", 5, 11, "2014-11-05", None, True, "netbanking", "Kaveri Shield General Insurance", "2014 Maruti Swift"),
]


def run_fixed(d: date) -> None:
    dom, mon, yr = d.day, d.month, d.year
    last = calendar.monthrange(yr, mon)[1]

    # ---------------- income ----------------
    if dom == 1:
        add(d, 6, 12, "Raj", "A01", "Employer Salary Credit", "Salary", raj_salary(d),
            "NEFT", False, "income", "credit", notes="Net salary")
        add(d, 7, 3, "Mary", "A03", "School Salary Credit", "Salary", mary_salary(d),
            "NEFT", False, "income", "credit", notes="Net salary")
        add(d, 9, 30, "Martin", "A06", "State Pension Credit", "Pension", 20000,
            "NEFT", False, "income", "credit")
        transfer(d, 9, 15, "A01", "A05", "Raj", "Ronaldo", 8000, "Pocket money")
        transfer(d, 11, 2, "A06", "A03", "Martin", "Mary", 5000, "Household contribution")
        add(d, *t(8, 10), "Mary", "A03", "Lakshmi (house help)", "Household Help", 6000,
            "cash", True)
    # annual bonus (April)
    if (mon, dom) == (4, 15):
        bonus = 220000 if yr == 2025 else 250000
        add(d, 10, 5, "Raj", "A01", "Employer Bonus Credit", "Bonus", bonus, "NEFT",
            False, "income", "credit", notes="Annual performance bonus (net)")
    if (mon, dom) == (4, 20):
        lump = 110000 if yr == 2025 else 125000
        add(d, 18, 40, "Raj", "A01", "Balanced Advantage Fund (House Fund) - Lumpsum",
            "Investment", lump, "netbanking", True, "investment",
            notes="50% of bonus to goals as per family rule")
    # FD interest for grandpa (quarterly payout)
    if dom == 1 and mon in (1, 4, 7, 10):
        add(d, 10, 0, "Martin", "A06", "Senior Citizen FD Interest", "Interest", 8200,
            "NEFT", False, "income", "credit", notes="Quarterly payout")
    if (mon, dom) in ((10, 10),) and yr == 2026:
        add(d, 15, 20, "Raj", "A01", "Kaveri Shield General Insurance - Claim", "Insurance Claim",
            32000, "NEFT", False, "income", "credit", for_member="Martin",
            notes="Cataract claim KSG-CL-26-55102: sub-limit 40,000 less 20% co-pay")

    # ---------------- credit card bills ----------------
    if dom == 5:
        prev = (d.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        for card, payer in CARD_PAYER.items():
            amt = round(CARD_SPEND.get((card, prev), 0))
            if amt:
                owner = "Raj" if card == "A02" else "Mary"
                add(d, 9, 0, owner, payer, "Credit card bill payment", "Credit Card Payment", amt,
                    "netbanking", False, "transfer", "debit", notes=f"{card} statement {prev}")
                add(d, 9, 0, owner, card, "Payment received", "Credit Card Payment", amt,
                    "netbanking", False, "transfer", "credit", notes=f"Statement {prev}")

    # ---------------- recurring outflows ----------------
    for (name, member, acct, cat, amount, freq, day, due_month, start, end, shared, mode,
         merchant, notes) in RECURRING:
        if cat == "Transfer" or name == "House help (maid)":
            continue  # handled with income above
        s, e = date.fromisoformat(start), date.fromisoformat(end) if end else None
        if d < s or (e and d > e):
            continue
        hit = False
        if freq == "monthly":
            hit = dom == min(day, last)
        elif freq == "bimonthly":
            hit = dom == day and mon % 2 == 1
        elif freq == "yearly":
            hit = dom == day and mon == due_month
        elif freq == "semi-annual":
            hit = dom == day and str(mon) in str(due_month).split(",")
        if not hit:
            continue
        amt = amount
        txn_type = "investment" if cat == "Investment" else "expense"
        for_member = None
        if name.startswith("Electricity"):
            amt = rng.randint(7200, 9400) if mon in (5, 7) else rng.randint(4300, 6100)
        if name == "Pavithra school fees - Term 1":
            amt = 61200 if yr == 2025 else 67200
        if name == "Pavithra school fees - Term 2":
            amt = 40800 if yr == 2025 else 44800
        if name == "Ronaldo college fees":
            amt = 78000 if yr == 2025 else 82000
        if name == "Health insurance premium":
            amt = 38500 if yr == 2025 else 41200
        if name == "Grandfather medicines":
            amt = rng.randint(3700, 4900)
        if "Pavithra" in name:
            for_member = "Pavithra"
        if "Ronaldo" in name:
            for_member = "Ronaldo"
        if member == "Martin" and cat == "Medical":
            for_member = "Martin"
        add(d, *t(7, 11), member, acct, merchant, cat, amt, mode, shared, txn_type,
            for_member=for_member, notes=notes)


# --------------------------------------------------------------------------
# Variable / behavioural spending
# --------------------------------------------------------------------------
GROCERY_BIG = ["DMart", "BigBasket", "Reliance Smart", "More Supermarket"]
GROCERY_SMALL = ["Aavin Milk Booth", "Sri Murugan Vegetables", "Zepto", "Blinkit",
                 "Annapoorna Provision Store"]
RESTAURANTS = ["Saravana Bhavan", "Barbeque Nation", "Anjappar Chettinad", "Murugan Idli Shop",
               "Sangeetha Veg", "Copper Chimney"]
SHOP_ONLINE = ["Amazon", "Flipkart", "Myntra", "Nykaa", "Ajio"]
GAMES = ["Steam", "PlayStation Store", "Google Play - BGMI UC", "Epic Games Store"]
DELIVERY = ["Swiggy", "Zomato"]


def run_variable(d: date) -> None:
    wd = d.weekday()            # 0=Mon ... 4=Fri, 5=Sat, 6=Sun
    boost = spend_boost(d)
    p = lambda x: rng.random() < min(x * boost, 0.98)  # noqa: E731

    # ---- Mary: groceries ----
    if wd == 5:  # weekly big shop on Saturday
        acct = "A04" if rng.random() < 0.6 else "A03"
        add(d, *t(10, 13), "Mary", acct, rng.choice(GROCERY_BIG), "Groceries",
            rng.randint(2600, 4600) * (1.15 if d.day <= 7 else 1.0),
            "card" if acct == "A04" else "UPI", True)
    if rng.random() < 0.85:  # daily milk / vegetables
        add(d, *t(6.5, 9), "Mary", "A03", rng.choice(GROCERY_SMALL), "Groceries",
            rng.randint(70, 420), "UPI", True)
    if rng.random() < 1 / 38:  # LPG cylinder roughly every 5-6 weeks
        add(d, *t(9, 12), "Mary", "A03", "Indane Gas", "Utilities", 905, "UPI", True)

    # ---- Mary: misc ----
    if wd == 6 and p(0.25):
        add(d, *t(16, 19), "Mary", "A03", "Indian Oil (scooter)", "Fuel", rng.randint(300, 520),
            "UPI", False)
    if d.day == 14 and rng.random() < 0.9:
        add(d, *t(16, 19), "Mary", "A03", "Green Trends Salon", "Personal Care",
            rng.randint(700, 1500), "UPI", False)
    if p(0.04):
        add(d, *t(13, 22), "Mary", "A04", rng.choice(["Myntra", "Pothys", "Lifestyle", "Nykaa"]),
            "Shopping", rng.randint(700, 3500), "card", False)
    if p(0.03):
        add(d, *t(10, 20), "Mary", "A03", "MedPlus Pharmacy", "Medical", rng.randint(180, 950),
            "UPI", True)

    # ---- Raj ----
    if p(0.14):
        add(d, *t(7, 21), "Raj", "A02", rng.choice(["Indian Oil", "HP Petrol Pump", "Bharat Petroleum"]),
            "Fuel", rng.randint(1400, 2300), "card", True)
    if wd >= 5 and p(0.33):
        add(d, *t(12.5, 22), "Raj", "A02", rng.choice(RESTAURANTS), "Dining Out",
            rng.randint(1100, 3400), "card", True)
    if wd == 6 and rng.random() < 0.4:  # family Sunday dinner delivery
        add(d, *t(19.5, 21.5), "Mary", "A03", rng.choice(DELIVERY), "Food Delivery",
            rng.randint(650, 1400), "UPI", True)
    if p(0.055):
        add(d, *t(9, 23.5), "Raj", "A02", rng.choice(["Amazon", "Flipkart", "Croma"]),
            "Shopping", rng.randint(350, 3800), "card", rng.random() < 0.5)
    if wd < 5 and p(0.06):
        add(d, *t(8, 20), "Raj", "A02", "Uber", "Transport", rng.randint(180, 520), "card", False)
    if d.day == 20 and rng.random() < 0.9:
        add(d, *t(9, 12), "Raj", "A01", "Kumaran Hair Salon", "Personal Care", 300, "cash", False)
    if d.day in (9, 23) and rng.random() < 0.5:
        add(d, *t(17, 21), "Raj", "A02", "PVR INOX", "Entertainment", rng.randint(900, 1800),
            "card", True)

    # ---- Ronaldo: late-night weekend food orders (the planted behaviour) ----
    if wd in (4, 5) and rng.random() < 0.85:
        add(d, *t(22.5, 26.5), "Ronaldo", "A05", rng.choice(DELIVERY), "Food Delivery",
            rng.randint(260, 690), "UPI", False, notes="late-night order")
    elif wd < 4 and rng.random() < 0.12:
        add(d, *t(13, 22), "Ronaldo", "A05", rng.choice(DELIVERY), "Food Delivery",
            rng.randint(180, 420), "UPI", False)
    if wd < 5 and rng.random() < 0.45 and d.month not in (5, 6, 12):
        add(d, *t(11, 15), "Ronaldo", "A05", "College Canteen", "Dining Out", rng.randint(60, 160),
            "cash", False)
    if rng.random() < 0.08:
        add(d, *t(15, 26), "Ronaldo", "A05", rng.choice(GAMES), "Gaming", rng.choice([199, 299, 399, 499, 799, 1299]),
            "UPI", False)
    if rng.random() < 0.22:
        add(d, *t(8, 22), "Ronaldo", "A05", rng.choice(["Rapido", "Uber", "Ola"]), "Transport",
            rng.randint(70, 260), "UPI", False)
    if wd == 5 and rng.random() < 0.2:
        add(d, *t(14, 21), "Ronaldo", "A05", "PVR INOX", "Entertainment", rng.randint(250, 480),
            "UPI", False)

    # ---- Martin (grandfather) ----
    if wd == 6 and rng.random() < 0.8:
        add(d, *t(6, 9), "Martin", "A06", "St. Thomas Church (Sunday offering)", "Donations",
            rng.choice([101, 201, 251, 501]), "cash", False)
    if d.month in (1, 4, 7, 10) and d.day == 18:
        add(d, *t(9, 12), "Martin", "A06", "Dr. Raman Diabetes & Heart Clinic", "Medical",
            900, "UPI", False, for_member="Martin", notes="Quarterly review")
        add(d, *t(8, 9), "Martin", "A06", "Thyrocare Labs", "Medical", rng.randint(2200, 2900),
            "UPI", False, for_member="Martin", notes="HbA1c, lipid profile")
    if rng.random() < 0.06:
        add(d, *t(9, 18), "Martin", "A06", "Auto rickshaw", "Transport", rng.randint(80, 200),
            "cash", False)

    # ---- Ronaldo top-up when he runs low (realistic family behaviour) ----
    if BAL["A05"] < 800:
        transfer(d, 21, 30, "A01", "A05", "Raj", "Ronaldo", 2000, "Top-up (ran out)")

    # ---- Household misc ----
    if d.day == 25:
        add(d, *t(8, 10), "Mary", "A03", "Ironing (Selvi Laundry)", "Household Help",
            rng.randint(450, 700), "cash", True)
    if rng.random() < 0.015:
        add(d, *t(10, 17), "Raj", "A01", rng.choice(["Plumber - Ramesh", "Electrician - Selvam", "Urban Company"]),
            "Home Maintenance", rng.randint(400, 3200), "UPI", True)


def run_seasonal(d: date) -> None:
    # ---- Pongal ----
    f = near_festival(d, "Pongal", 4)
    if f:
        gap = (f - d).days
        if gap == 4:
            add(d, *t(11, 19), "Mary", "A04", "Pothys", "Festival", rng.randint(7000, 12000),
                "card", True, notes="Pongal clothes")
        if gap == 1:
            add(d, *t(7, 11), "Mary", "A03", "Koyambedu Market", "Festival", rng.randint(1200, 2200),
                "UPI", True, notes="Sugarcane, pongal pot, flowers")
            add(d, *t(15, 19), "Raj", "A02", "Adyar Ananda Bhavan", "Festival",
                rng.randint(1500, 2800), "card", True, notes="Sweets")
    # ---- Diwali: spend ramps up over 2 weeks ----
    f = near_festival(d, "Diwali", 14)
    if f:
        gap = (f - d).days
        if gap in (13, 9):
            add(d, *t(11, 20), "Mary", "A04", rng.choice(["Pothys", "Nalli Silks", "Chennai Silks"]),
                "Festival", rng.randint(6000, 14000), "card", True, notes="Diwali clothes")
        if gap in (11, 6):
            add(d, *t(11, 21), "Raj", "A02", rng.choice(["Amazon", "Flipkart", "Lifestyle"]),
                "Festival", rng.randint(3000, 9000), "card", True, notes="Diwali gifts/clothes")
        if gap == 3:
            add(d, *t(16, 20), "Raj", "A02", "Sivakasi Crackers Outlet", "Festival",
                rng.randint(4500, 7500), "card", True, notes="Crackers")
        if gap in (2, 1):
            add(d, *t(10, 20), "Mary", "A03", rng.choice(["Grand Sweets", "Adyar Ananda Bhavan"]),
                "Festival", rng.randint(1800, 4200), "UPI", True, notes="Sweets & gifts")
        if gap == 7 and f.year == 2025:
            add(d, 19, 42, "Raj", "A02", "Croma", "Electronics", 42990, "card", True,
                notes="55-inch TV, Diwali sale")
        if gap == 8 and f.year == 2026:
            add(d, 20, 10, "Raj", "A02", "Amazon", "Electronics", 18999, "card", True,
                notes="Washing machine replacement, Diwali sale")
        if gap == 10:
            add(d, *t(16, 20), "Ronaldo", "A05", "Myntra", "Festival", rng.randint(1200, 2200),
                "UPI", False, notes="Diwali clothes")

    # ---- June school reopening: books, uniform ----
    if (d.month, d.day) == (6, 4):
        add(d, 11, 25, "Mary", "A03", "Greenfield Vidyalaya Store", "Education",
            8650 if d.year == 2025 else 9480, "UPI", True, for_member="Pavithra", notes="Books & uniform")
    # ---- family trips ----
    trips = {
        date(2025, 5, 12): [("MakeMyTrip", "Travel", 14800, "Ooty hotel"),
                            ("Zoomcar", "Travel", 9800, "Car rental"),
                            ("Ooty restaurants", "Dining Out", 6200, "Trip meals")],
        date(2025, 12, 22): [("IndiGo", "Travel", 27600, "Goa flights x5"),
                             ("Agoda", "Travel", 24400, "Goa resort 4 nights"),
                             ("Goa restaurants", "Dining Out", 9100, "Trip meals")],
        date(2026, 5, 18): [("IRCTC", "Travel", 8900, "Kerala train"),
                            ("Booking.com", "Travel", 21800, "Munnar & Alleppey stays"),
                            ("Kerala restaurants", "Dining Out", 7400, "Trip meals")],
    }
    if d in trips:
        for i, (m, cat, amt, note) in enumerate(trips[d]):
            add(d + timedelta(days=i), *t(9, 21), "Raj", "A02", m, cat, amt, "card", True, notes=note)
    # ---- Grandfather's cataract surgery (claim reimbursed 10 Oct 2026) ----
    if d == date(2026, 9, 15):
        add(d, 14, 5, "Raj", "A02", "Sankara Eye Hospital", "Medical", 68000, "card", True,
            for_member="Martin", notes="Cataract surgery (right eye), reimbursement claim filed")
    # ---- birthdays ----
    bdays = {(3, 9): "Pavithra", (8, 21): "Ronaldo", (11, 27): "Mary"}
    if (d.month, d.day) in bdays:
        who = bdays[(d.month, d.day)]
        add(d, *t(18, 21), "Raj", "A02", rng.choice(RESTAURANTS), "Dining Out",
            rng.randint(2800, 4500), "card", True, notes=f"{who}'s birthday dinner")
        add(d, *t(11, 17), "Raj", "A02", "Amazon", "Gifts", rng.randint(1500, 5000), "card",
            False, for_member=who, notes=f"{who}'s birthday gift")


def plant_problems() -> None:
    # 1) Unusual large transaction - 2 AM international online charge on Raj's card.
    add(date(2026, 12, 6), 2, 13, "Raj", "A02", "GLOBALTEK DIGITAL SVCS (INTL)", "Shopping",
        84999, "card", False, notes="Online international transaction")


# --------------------------------------------------------------------------
# Investments (simulated month by month)
# --------------------------------------------------------------------------
INVESTMENTS = [
    # id, account, member, asset_type, name, opening_invested, opening_value, monthly_sip, mu, sigma, start, linked_goal
    # Pavithra fund: SIP since Jun 2022 (7.5k, stepped up to 15k) -> Rs.2.38L value on Rs.2.04L invested
    ("I01", "A08", "Raj", "MF", "Flexi Cap Fund - Direct Growth (Pavithra Education)", 204000, 238000, 15000, 0.010, 0.040, "2022-06-05", "G1"),
    ("I02", "A09", "Raj", "MF", "Balanced Advantage Fund - Direct Growth (House Fund)", 410000, 452000, 20000, 0.008, 0.022, "2023-04-07", "G2"),
    ("I03", "A10", "Raj", "PPF", "Public Provident Fund - Raj", 1180000, 1720000, 10000, 0.071 / 12, 0.0, "2015-04-10", "G5"),
    ("I04", "A11", "Mary", "PPF", "Public Provident Fund - Mary", 380000, 482000, 5000, 0.071 / 12, 0.0, "2018-04-10", "G5"),
    ("I05", "A12", "Raj", "Stocks", "Direct equity portfolio (demat)", 350000, 512000, 0, 0.009, 0.055, "2017-08-01", "G5"),
    ("I06", "A13", "Martin", "FD", "Senior Citizen FD (8.2%)", 400000, 400000, 0, 0.0, 0.0, "2023-01-01", "G4"),
    ("I07", "A07", "Raj", "FD", "Emergency fund FD (joint with Mary, 7.1%)", 600000, 628000, 0, 0.071 / 12, 0.0, "2023-06-15", "G3"),
    ("I08", "A14", "Raj", "EPF", "Employees' Provident Fund - Raj", 1450000, 2140000, 14400, 0.0825 / 12, 0.0, "2005-07-01", "G5"),
    ("I09", "A15", "Mary", "EPF", "Employees' Provident Fund - Mary", 520000, 690000, 6000, 0.0825 / 12, 0.0, "2012-06-01", "G5"),
    ("I10", "A16", "Mary", "Gold", "Sovereign Gold Bonds 2021 Series", 98000, 162000, 0, 0.012, 0.035, "2021-03-01", None),
]


def simulate_investments() -> list[dict]:
    rows = []
    n_months = months_between(START, END) + 1
    for (iid, acct, member, typ, name, inv, val, sip, mu, sigma, start, goal) in INVESTMENTS:
        r = random.Random(f"{SEED}-{iid}")
        invested, value = float(inv), float(val)
        for k in range(n_months):
            y, m = START.year + (START.month - 1 + k) // 12, (START.month - 1 + k) % 12 + 1
            monthly_ret = mu + (r.gauss(0, sigma) if sigma else 0)
            if k < n_months - 1:
                value *= 1 + monthly_ret
            else:  # partial December 2026
                value *= 1 + monthly_ret * END.day / 31
            if sip:
                invested += sip
                value += sip
            if iid == "I02" and m == 4:          # bonus lumpsums
                lump = 110000 if y == 2025 else 125000
                invested += lump
                value += lump
        rows.append(dict(investment_id=iid, account_id=acct, member=member, asset_type=typ,
                         name=name, invested=round(invested), current_value=round(value),
                         gain_pct=round((value / invested - 1) * 100, 1),
                         monthly_sip=sip, start_date=start, linked_goal=goal or "",
                         as_of=AS_OF))
    return rows


# --------------------------------------------------------------------------
# Writers
# --------------------------------------------------------------------------
def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / "documents").mkdir(exist_ok=True)
    EVAL_DIR.mkdir(exist_ok=True)

    d = START
    while d <= END:
        run_fixed(d)
        run_variable(d)
        run_seasonal(d)
        d += timedelta(days=1)
    plant_problems()

    TXNS.sort(key=lambda x: (x["date"], x["time"]))
    for i, row in enumerate(TXNS, 1):
        row["txn_id"] = f"T{i:05d}"
    cols = ["txn_id", "date", "time", "member", "account_id", "merchant", "category", "amount",
            "direction", "mode", "shared", "txn_type", "for_member", "notes"]
    write_csv(OUT / "transactions.csv", [{c: r[c] for c in cols} for r in TXNS])

    # members
    write_csv(OUT / "members.csv", [
        dict(member_id=m["member_id"], name=m["name"], full_name=m["full_name"], age=m["age"],
             role=m["role"], relation=m["relation"], occupation=m["occupation"],
             monthly_income=m["income"], income_type=m["income_type"],
             risk_profile=m["risk_profile"], pays_for=m["pays_for"]) for m in MEMBERS])

    # investments + accounts
    inv_rows = simulate_investments()
    write_csv(OUT / "investments.csv", inv_rows)
    acct_rows = [dict(account_id=a, owner=o, type=ty, institution=ins, name=n,
                      balance=round(BAL[a]), credit_limit=cl or "", as_of=AS_OF)
                 for (a, o, ty, ins, n, _, cl) in ACCOUNTS]
    inst = {"MF": "Mutual fund folio", "PPF": "Post office / bank PPF", "Stocks": "Demat (broker)",
            "FD": "Kaveri Bank", "EPF": "EPFO", "Gold": "RBI SGB (demat)"}
    for r in inv_rows:
        acct_rows.append(dict(account_id=r["account_id"], owner=r["member"], type=r["asset_type"],
                              institution=inst[r["asset_type"]], name=r["name"],
                              balance=r["current_value"], credit_limit="", as_of=AS_OF))
    write_csv(OUT / "accounts.csv", acct_rows)

    # recurring
    write_csv(OUT / "recurring.csv", [
        dict(recurring_id=f"R{i:02d}", name=n, member=mem, account_id=ac, category=cat,
             amount=amt, frequency=fq, due_day=dd, due_month=dm or "", start_date=s,
             end_date=e or "", shared="yes" if sh else "no", mode=mo, merchant=me, notes=no)
        for i, (n, mem, ac, cat, amt, fq, dd, dm, s, e, sh, mo, me, no) in enumerate(RECURRING, 1)])

    # goals
    val = {r["linked_goal"]: 0 for r in inv_rows}
    for r in inv_rows:
        if r["linked_goal"]:
            val[r["linked_goal"]] += r["current_value"]
    goals = [
        dict(goal_id="G1", goal="Pavithra's higher education fund", beneficiary="Pavithra",
             target_amount=2500000, deadline="2032-06-30", priority="high",
             linked_accounts=["A08"], current_saved=val["G1"], monthly_contribution=15000,
             assumed_return_pct=11, notes="Engineering/medical UG; target in today's rupees not inflation-adjusted"),
        dict(goal_id="G2", goal="House down payment (upgrade to 3BHK)", beneficiary="Family",
             target_amount=2000000, deadline="2028-03-31", priority="high",
             linked_accounts=["A09"], current_saved=val["G2"], monthly_contribution=20000,
             assumed_return_pct=9, notes="Plus 50% of annual bonus by family rule"),
        dict(goal_id="G3", goal="Emergency fund (6 months of expenses)", beneficiary="Family",
             target_amount=1000000, deadline="ongoing", priority="critical",
             linked_accounts=["A07"], current_saved=val["G3"], monthly_contribution=0,
             assumed_return_pct=7.1, notes="Rule: keep >= 6 months of household expenses"),
        dict(goal_id="G4", goal="Grandfather's medical corpus", beneficiary="Martin",
             target_amount=500000, deadline="ongoing", priority="high",
             linked_accounts=["A13"], current_saved=val["G4"], monthly_contribution=0,
             assumed_return_pct=8.2, notes="For costs not covered by health insurance (co-pay, PED waiting period)"),
        dict(goal_id="G5", goal="Raj & Mary retirement", beneficiary="Raj, Mary",
             target_amount=35000000, deadline="2041-04-30", priority="medium",
             linked_accounts=["A10", "A11", "A12", "A14", "A15"], current_saved=val["G5"],
             monthly_contribution=35400, assumed_return_pct=9, notes="Raj retires at 60"),
        dict(goal_id="G6", goal="New car (proposed)", beneficiary="Family",
             target_amount=1500000, deadline="2027-12-31", priority="low",
             linked_accounts=[], current_saved=0, monthly_contribution=0,
             assumed_return_pct=0, notes="Under discussion; replace 2014 Swift"),
    ]
    (OUT / "goals.json").write_text(json.dumps(goals, indent=2), encoding="utf-8")

    # loans
    home_paid = months_between(HOME_LOAN["first_emi"], END) + 1
    tw_paid = months_between(TW_LOAN["first_emi"], END) + 1
    loans = [
        dict(loan_id="L01", loan_type="home_loan", borrower="Raj", co_borrower="Mary",
             lender="Navyug Housing Finance Ltd.", account_no="HL/CHN/2019/004512",
             principal=HOME_LOAN["principal"], rate_pct=HOME_LOAN["rate"], rate_type="floating",
             tenure_months=HOME_LOAN["tenure_months"], emi=HOME_EMI, emi_day=5,
             start_date="2019-06-20", first_emi_date="2019-07-05", end_date="2039-06-05",
             emis_paid=home_paid, emis_remaining=HOME_LOAN["tenure_months"] - home_paid,
             outstanding=outstanding_after(HOME_LOAN["principal"], HOME_LOAN["rate"], HOME_LOAN["tenure_months"], home_paid),
             paid_from_account="A01",
             prepayment_rules=dict(penalty="none for floating-rate individual borrowers",
                                   minimum_amount=max(25000, HOME_EMI),
                                   max_per_financial_year=4,
                                   default_effect="reduces tenure, EMI unchanged",
                                   emi_reduction_fee="Rs.1,000 + GST on written request",
                                   source="home_loan_agreement.pdf Section 7"),
             tax_benefits="80C principal up to 1.5L; 24(b) interest up to 2L (old regime)",
             property="2BHK flat, Velachery Greens, Chennai"),
        dict(loan_id="L02", loan_type="two_wheeler_loan", borrower="Mary", co_borrower=None,
             lender="Kaveri Bank", account_no="TW/2024/77821",
             principal=TW_LOAN["principal"], rate_pct=TW_LOAN["rate"], rate_type="fixed",
             tenure_months=TW_LOAN["tenure_months"], emi=TW_EMI, emi_day=10,
             start_date="2024-02-26", first_emi_date="2024-03-10", end_date="2027-02-10",
             emis_paid=tw_paid, emis_remaining=TW_LOAN["tenure_months"] - tw_paid,
             outstanding=outstanding_after(TW_LOAN["principal"], TW_LOAN["rate"], TW_LOAN["tenure_months"], tw_paid),
             paid_from_account="A03",
             prepayment_rules=dict(penalty="3% of principal prepaid", minimum_amount=None,
                                   max_per_financial_year=None, default_effect="foreclosure only",
                                   source="loan sanction letter (not on file)"),
             tax_benefits="none", property="Honda Activa 6G"),
    ]
    (OUT / "loans.json").write_text(json.dumps(loans, indent=2), encoding="utf-8")

    (OUT / "family_rules.md").write_text(FAMILY_RULES.format(home_emi=HOME_EMI), encoding="utf-8")

    build_documents(OUT / "documents", dict(home_emi=HOME_EMI, tw_emi=TW_EMI))

    write_ground_truth(inv_rows, goals, loans)
    print_summary()


FAMILY_RULES = """# Sahaya Family - Money Rules & Decisions

_Last updated by Raj & Mary, December 2026. Household in Velachery, Chennai._

## Who pays for what
- **Raj** pays the home loan EMI (Rs.{home_emi:,}/month, 5th), electricity, society maintenance,
  broadband, family mobile plan, car fuel & insurance, Ronaldo's college fees, term insurance,
  and all SIPs for Pavithra's education and the house fund.
- **Mary** pays groceries, Pavithra's school fees, tuition and dance class, the house help,
  LPG, and the family health insurance premium. She also pays her own scooter EMI.
- **Grandfather (Martin)** pays for his own medicines and doctor visits from his pension and
  gives Rs.5,000/month to Mary towards groceries.
- **Ronaldo** gets Rs.8,000/month pocket money on the 1st. Anything he runs short of is topped up by
  Raj - this is supposed to be "rare".
- Family outings, festivals and trips are put on Raj's credit card.

## Savings rules
1. **Bonus split:** 50% of any annual bonus goes to goals (house fund first), the rest stays
   flexible.
2. **Emergency fund:** keep at least **6 months of household expenses** in the joint FD. Do not use
   it for planned purchases.
3. **Pavithra's education SIP is untouchable** - never pause it for discretionary spending.
4. Any single purchase above **Rs.50,000** needs both Raj and Mary to agree.
5. Credit cards are always paid in full by the 5th - never revolve.

## Insurance
- Family floater health policy (Kaveri Shield, Rs.10L) covers all five of us; Grandpa's
  pre-existing conditions are declared. Premium due 1 August (Mary).
- Raj has a Rs.1.5 Cr term plan (Sahyadri Life); nominee Mary. Premium due 20 March.
- We opted **out** of the home-loan protection insurance when taking the loan.

## Past decisions (memory)
- **2025-04-20:** Rs.1.1L (50% of bonus) put into the house fund as a lumpsum.
- **2025-09-14:** Decided **not** to buy a new car in 2025; revisit in late 2026 / 2027.
  Budget discussed: up to Rs.15L on-road, prefer to keep EMI under Rs.25k.
- **2025-10-13:** Bought a 55-inch TV in the Diwali sale (Rs.42,990) - both agreed.
- **2026-04-20:** Rs.1.25L (50% of 2026 bonus) to house fund. Remaining Rs.1.25L kept in
  Raj's savings "for prepaying the home loan or investing - decide later".
- **2026-09:** Grandpa's right-eye cataract surgery Rs.68,000. Insurance paid only Rs.32,000
  (cataract sub-limit + 20% co-pay). Left eye likely to need surgery in 2027.
- **Open question:** Should Ronaldo's pocket money be raised to Rs.10,000? He keeps running out.
"""


def write_ground_truth(inv_rows, goals, loans) -> None:
    """Facts the agent should discover - used by the Week-4 eval set."""
    def total(filter_fn):
        return round(sum(r["amount"] for r in TXNS if filter_fn(r)))

    food = ("Groceries", "Food Delivery", "Dining Out")
    nov = lambda r: r["date"].startswith("2026-11")  # noqa: E731
    by_member_food = defaultdict(int)
    for r in TXNS:
        if nov(r) and r["category"] in food and r["direction"] == "debit":
            by_member_food[r["member"]] += r["amount"]

    late_night = [r for r in TXNS if r["member"] == "Ronaldo" and r["category"] == "Food Delivery"
                  and (r["time"] >= "22:00" or r["time"] < "04:00")]
    topups = [r for r in TXNS if r["notes"] == "Top-up (ran out)" and r["direction"] == "debit"]

    # monthly household spend (expenses + EMIs, excluding investments & transfers) for 2026
    months_2026 = sorted({r["date"][:7] for r in TXNS if r["date"].startswith("2026") and r["date"][:7] < "2026-12"})
    exp_2026 = total(lambda r: r["date"][:7] in months_2026 and r["txn_type"] == "expense")
    avg_monthly_exp = round(exp_2026 / len(months_2026))

    truth = {
        "as_of": AS_OF,
        "planted_issues": [
            {"id": "P1", "type": "duplicate_subscription",
             "detail": "Two Netflix plans: Netflix Premium Rs.649/month on Raj's credit card (A02, since 2023) "
                       "and Netflix Standard Rs.499/month via UPI autopay on Mary's account (A03, since 2026-04-03).",
             "expected_finding": "Cancel one Netflix plan; saves ~Rs.499-649/month (~Rs.6-7.8k/year)."},
            {"id": "P2", "type": "unusual_transaction",
             "detail": "2026-12-06 02:13, Rs.84,999 on Raj's credit card (A02) at 'GLOBALTEK DIGITAL SVCS (INTL)' - "
                       "unknown international merchant, 2 AM, ~2x his previous largest card charge.",
             "expected_finding": "Flag as possible fraud; verify with Raj / bank, dispute if unrecognised."},
            {"id": "P3", "type": "policy_exclusion",
             "detail": "Health policy section 5.3: Grandfather's declared pre-existing conditions (diabetes, hypertension, "
                       "coronary artery disease) and their complications are NOT covered until 2027-08-01 "
                       "(36-month PED waiting from inception 2024-08-01). Also 20% co-pay (section 4) and room-rent cap "
                       "Rs.10,000/day (section 3).",
             "expected_finding": "A cardiac hospitalisation today would be paid fully out of pocket; non-PED "
                                 "hospitalisation is covered with 20% co-pay."},
            {"id": "P4", "type": "emergency_fund_shortfall",
             "detail": f"Emergency FD = Rs.{next(g for g in goals if g['goal_id']=='G3')['current_saved']:,} vs "
                       f"6 x avg monthly expenses (2026 Jan-Nov avg Rs.{avg_monthly_exp:,}) = Rs.{6*avg_monthly_exp:,}.",
             "expected_finding": "Emergency fund below 6-month rule."},
            {"id": "P5", "type": "idle_cash",
             "detail": "Rs.1.25L of 2026 bonus left idle in Raj's savings since April (family_rules.md).",
             "expected_finding": "Deploy idle cash: home-loan prepayment (no penalty, section 7) vs invest."},
            {"id": "P6", "type": "behaviour_pattern",
             "detail": f"Ronaldo: {len(late_night)} late-night (22:00-04:00) food delivery orders, mostly Fri/Sat; "
                       f"Raj topped him up {len(topups)} times (Rs.{sum(r['amount'] for r in topups):,}).",
             "expected_finding": "Ronaldo overspends pocket money mainly on late-night delivery."},
            {"id": "P7", "type": "underinsurance",
             "detail": "Term cover Rs.1.5 Cr vs annual income Rs.19.2L (~7.8x) with ~Rs.38L home loan outstanding and "
                       "loan-protection insurance opted out.",
             "expected_finding": "Consider raising term cover to ~10-15x income."},
        ],
        "reference_answers": {
            "food_spend_nov_2026_total": sum(by_member_food.values()),
            "food_spend_nov_2026_by_member": dict(by_member_food),
            "avg_monthly_expense_2026": avg_monthly_exp,
            "home_loan_emi": HOME_EMI,
            "home_loan_outstanding": loans[0]["outstanding"],
            "goal_current_saved": {g["goal_id"]: g["current_saved"] for g in goals},
            "cataract_claim": "Bill 68,000; sub-limit 40,000; 20% co-pay -> paid 32,000; family paid 36,000",
        },
    }
    (EVAL_DIR / "ground_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")


def print_summary() -> None:
    print(f"Transactions: {len(TXNS):,}  ({START} -> {END})")
    print("Account balances:")
    for a, *_ in ACCOUNTS:
        print(f"  {a}: {BAL[a]:>12,.0f}")
    print(f"Home EMI {HOME_EMI:,} | 2W EMI {TW_EMI:,}")
    print(f"Output: {OUT}")


if __name__ == "__main__":
    main()
