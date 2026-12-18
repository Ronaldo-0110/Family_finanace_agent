"""
Unstructured documents for the RAG tool.

Each document is a list of numbered sections so the agent can cite clauses
("home_loan_agreement.pdf Section 7.1"). All organisations are fictional and
every page is marked as a synthetic sample.
"""
from __future__ import annotations

from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

FOOTER = "SAMPLE DOCUMENT - synthetic data for the Family Finance Agent demo. All organisations are fictional."


class Doc(FPDF):
    def __init__(self, org: str):
        super().__init__(format="A4")
        self.org = org
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(18, 16, 18)

    def header(self):
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(90, 90, 90)
        self.cell(0, 6, self.org, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(180, 180, 180)
        self.line(18, self.get_y(), 192, self.get_y())
        self.ln(3)
        self.set_text_color(0, 0, 0)

    def footer(self):
        self.set_y(-13)
        self.set_font("Helvetica", "I", 7)
        self.set_text_color(120, 120, 120)
        self.cell(0, 5, f"{FOOTER}   Page {self.page_no()}", align="C")

    # --- helpers ---
    def title_block(self, title: str, subtitle: str):
        self.set_font("Helvetica", "B", 15)
        self.multi_cell(0, 8, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font("Helvetica", "", 10)
        self.set_text_color(70, 70, 70)
        self.multi_cell(0, 5, subtitle, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_text_color(0, 0, 0)
        self.ln(3)

    def kv_table(self, rows: list[tuple[str, str]]):
        self.set_font("Helvetica", "", 9.5)
        for k, v in rows:
            self.set_font("Helvetica", "B", 9.5)
            self.cell(62, 6, k, border=1)
            self.set_font("Helvetica", "", 9.5)
            self.multi_cell(0, 6, v, border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(3)

    def section(self, heading: str, clauses: list[str]):
        self.set_font("Helvetica", "B", 11)
        self.set_fill_color(235, 240, 245)
        self.multi_cell(0, 7, heading, fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(1)
        self.set_font("Helvetica", "", 9.5)
        for c in clauses:
            self.multi_cell(0, 5, c, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.ln(1.2)
        self.ln(2)


def render(path: Path, org: str, title: str, subtitle: str,
           table: list[tuple[str, str]], sections: list[tuple[str, list[str]]]) -> None:
    pdf = Doc(org)
    pdf.add_page()
    pdf.title_block(title, subtitle)
    if table:
        pdf.kv_table(table)
    for h, cl in sections:
        pdf.section(h, cl)
    pdf.output(str(path))


# --------------------------------------------------------------------------
def health_policy(out: Path):
    render(
        out / "health_policy_family_floater.pdf",
        "Kaveri Shield General Insurance Co. Ltd.",
        "Family Floater Health Plan - Policy Schedule & Wordings",
        "Policy No. KSG/HF/2024/118745  |  Renewal policy period: 01-Aug-2026 to 31-Jul-2027",
        [
            ("Proposer", "Sahaya Mary"),
            ("First inception date", "01-Aug-2024 (continuous coverage since then)"),
            ("Sum Insured (floater)", "Rs.10,00,000 shared by all insured persons"),
            ("Cumulative bonus", "Rs.1,00,000 (earned for claim-free year 2024-25)"),
            ("Annual premium", "Rs.41,200 incl. GST (2026-27); Rs.38,500 (2025-26)"),
            ("Insured persons", "Sahaya Raj (45), Sahaya Mary (41), Sahaya Jeon Ronaldo (19), Sahaya Pavithra (12), "
                                "Martin (72, father of proposer's spouse)"),
            ("Declared pre-existing diseases",
             "Martin: Type 2 Diabetes Mellitus (since 2014), Hypertension (since 2016), "
             "Coronary Artery Disease - angioplasty with one stent (2021). Others: none declared."),
            ("Network hospitals", "Cashless at 7,200+ network hospitals incl. Sankara Eye Hospital, "
                                  "MIOT, Kauvery Hospital (Chennai)"),
        ],
        [
            ("Section 1 - Definitions", [
                "1.1 Hospitalisation means admission in a hospital for a minimum of 24 consecutive in-patient care "
                "hours, except for day-care procedures listed in Annexure II.",
                "1.2 Pre-existing Disease (PED) means any condition, ailment, injury or disease that was diagnosed by a "
                "physician, or for which medical advice or treatment was received, within 48 months prior to the first "
                "policy inception.",
                "1.3 Policy year means a period of 12 months beginning on the policy start date or renewal date.",
            ]),
            ("Section 2 - What is covered", [
                "2.1 In-patient hospitalisation expenses (room, nursing, ICU, surgeon, anaesthetist, medicines, "
                "diagnostics, implants) up to the Sum Insured plus cumulative bonus.",
                "2.2 Pre-hospitalisation medical expenses for 30 days and post-hospitalisation expenses for 60 days.",
                "2.3 Day-care procedures (e.g. cataract, dialysis, chemotherapy) as per Annexure II.",
                "2.4 Road ambulance up to Rs.2,000 per hospitalisation.",
                "2.5 AYUSH in-patient treatment up to 25% of Sum Insured.",
                "2.6 Annual preventive health check-up up to Rs.1,500 per adult insured, once per policy year.",
            ]),
            ("Section 3 - Room rent and ICU limits", [
                "3.1 Room rent, boarding and nursing are payable up to 1% of the Sum Insured per day, i.e. "
                "Rs.10,000 per day.",
                "3.2 ICU charges are payable up to 2% of the Sum Insured per day, i.e. Rs.20,000 per day.",
                "3.3 Proportionate deduction: if the insured person occupies a room with rent higher than the "
                "eligible limit, all associated medical expenses (except pharmacy, consumables, implants and "
                "diagnostics) shall be paid in the same proportion as the eligible room rent bears to the actual "
                "room rent.",
            ]),
            ("Section 4 - Co-payment", [
                "4.1 A co-payment of 20% shall apply to every admissible claim in respect of an insured person aged "
                "61 years or above on the date of first inception or renewal. The insured person bears 20% and the "
                "Company pays 80% of the admissible amount.",
                "4.2 Co-payment is applied after sub-limits and proportionate deductions. In the current policy "
                "period co-payment applies to Martin.",
            ]),
            ("Section 5 - Waiting periods", [
                "5.1 Initial waiting period: expenses for any illness contracted within 30 days of first inception "
                "are excluded, except hospitalisation due to accident.",
                "5.2 Specific diseases - 24 months: cataract, benign prostatic hypertrophy, hernia, hydrocele, "
                "joint replacement (unless due to accident), kidney/gall stones, sinusitis, varicose veins. These "
                "are covered only after 24 months of continuous coverage (i.e. from 01-Aug-2026 for this policy).",
                "5.3 Pre-existing diseases - 36 months: expenses related to any declared pre-existing disease and "
                "its direct complications are excluded until 36 months of continuous coverage have elapsed since "
                "first inception. For this policy, the declared conditions of Martin - diabetes, "
                "hypertension and coronary artery disease - including complications such as heart attack, "
                "angioplasty/bypass, stroke, and diabetic kidney or eye complications, are covered only on or after "
                "01-Aug-2027.",
                "5.4 Hospitalisation of Martin for conditions unrelated to the declared PEDs (e.g. "
                "accident, infection, fracture, dengue) is covered subject to Sections 3, 4 and 6.",
            ]),
            ("Section 6 - Sub-limits", [
                "6.1 Cataract surgery: up to Rs.40,000 per eye per policy year (including lens).",
                "6.2 Knee replacement: up to Rs.1,50,000 per knee.",
                "6.3 Modern treatments (robotic surgery, immunotherapy, stem cell therapy): up to 50% of Sum Insured.",
                "6.4 Sub-limits apply before co-payment.",
            ]),
            ("Section 7 - Permanent exclusions", [
                "7.1 Out-patient consultations, OPD medicines and diagnostics not followed by hospitalisation.",
                "7.2 Dental treatment, spectacles, contact lenses and hearing aids unless arising from accident "
                "requiring hospitalisation.",
                "7.3 Cosmetic or plastic surgery, obesity/weight-control treatment, infertility treatment.",
                "7.4 Self-inflicted injury, substance abuse, hazardous adventure sports, war and nuclear perils.",
                "7.5 Non-medical items such as toiletries, admission kits, attendant charges (Annexure I).",
            ]),
            ("Section 8 - Claims", [
                "8.1 Cashless: intimate the Company at least 48 hours before a planned admission, or within 24 hours "
                "of an emergency admission, through the network hospital desk.",
                "8.2 Reimbursement: submit claim documents within 30 days of discharge. Payment within 30 days of "
                "receipt of the last necessary document.",
                "8.3 Claim history: Claim KSG-CL-26-55102 (Sep 2026) - cataract surgery, right eye, Martin. "
                "Billed Rs.68,000; admissible Rs.40,000 (sub-limit 6.1); less 20% co-pay (Section 4) = "
                "Rs.32,000 paid on 10-Oct-2026.",
            ]),
            ("Section 9 - Renewal, bonus and portability", [
                "9.1 The policy is renewable for life. A grace period of 30 days is allowed for renewal; no coverage "
                "is available during the grace period, and waiting periods are preserved only if renewed within it.",
                "9.2 Cumulative bonus of 10% of Sum Insured is added for every claim-free year (max 50%). It reduces "
                "by 10% in the year following a claim.",
                "9.3 Free-look period of 30 days applies to new policies only.",
            ]),
            ("Section 10 - Grievance redressal", [
                "10.1 Contact the grievance cell at the registered office; if unresolved in 15 days, the insured may "
                "approach the Insurance Ombudsman.",
            ]),
        ])


def term_policy(out: Path):
    render(
        out / "term_insurance_raj.pdf",
        "Sahyadri Life Assurance Ltd.",
        "iSecure Term Plan - Policy Document",
        "Policy No. SLA/TRM/2020/3390127  |  Non-linked, non-participating pure risk plan",
        [
            ("Life assured", "Sahaya Raj, male, non-smoker, age at entry 39"),
            ("Commencement date", "20-Mar-2020"),
            ("Sum assured (death benefit)", "Rs.1,50,00,000 (level)"),
            ("Policy term / cover till", "26 years / 20-Mar-2046 (age 65)"),
            ("Premium paying term", "Regular pay, 26 years"),
            ("Annual premium", "Rs.24,800 incl. GST, due 20 March every year"),
            ("Rider", "Accidental Death Benefit rider: additional Rs.25,00,000"),
            ("Nominee", "Sahaya Mary (spouse), 100%"),
        ],
        [
            ("Section 1 - Death benefit", [
                "1.1 On death of the life assured during the policy term, the sum assured of Rs.1,50,00,000 is paid "
                "to the nominee as a lump sum, and the policy terminates.",
                "1.2 The death benefit shall not be less than 105% of total premiums paid up to the date of death.",
                "1.3 No maturity or survival benefit is payable. There is no return of premium.",
            ]),
            ("Section 2 - Accidental death benefit rider", [
                "2.1 If death occurs solely due to an accident within 180 days of the accident, an additional "
                "Rs.25,00,000 is payable.",
                "2.2 Rider exclusions: death under the influence of alcohol or drugs, participation in hazardous "
                "sports, aviation other than as a fare-paying passenger, criminal acts, war.",
            ]),
            ("Section 3 - What is NOT covered", [
                "3.1 Suicide within 12 months of commencement or revival: 80% of premiums paid is refunded.",
                "3.2 This plan does not cover critical illness, disability income, or hospitalisation. No critical "
                "illness or waiver-of-premium rider has been opted.",
            ]),
            ("Section 4 - Premium, grace period and revival", [
                "4.1 Grace period of 30 days for annual mode. Cover continues during the grace period.",
                "4.2 If premium is unpaid after grace, the policy lapses and may be revived within 5 years subject "
                "to underwriting and payment of arrears with interest.",
            ]),
            ("Section 5 - Claims", [
                "5.1 Documents: claim form, death certificate, policy document, nominee KYC and bank details, "
                "medical/police records as applicable.",
                "5.2 Claims are settled within 30 days of receipt of all documents. Policies in force for 3 years "
                "or more cannot be repudiated on grounds of misstatement (Section 45, Insurance Act).",
            ]),
            ("Section 6 - Tax", [
                "6.1 Premiums are eligible for deduction under Section 80C (old tax regime), within the overall "
                "Rs.1.5 lakh limit. Death benefit is exempt under Section 10(10D).",
            ]),
            ("Section 7 - Increasing cover", [
                "7.1 This policy does not offer a life-stage increase option. Additional cover requires a new "
                "policy with fresh underwriting at the then-current age.",
            ]),
        ])


def home_loan(out: Path, emi: int):
    render(
        out / "home_loan_agreement.pdf",
        "Navyug Housing Finance Ltd.",
        "Home Loan Agreement - Key Terms",
        "Loan Account HL/CHN/2019/004512  |  Executed at Chennai on 12-Jun-2019",
        [
            ("Borrower", "Sahaya Raj"),
            ("Co-borrower", "Sahaya Mary"),
            ("Property", "Flat 3B, Velachery Greens, Velachery, Chennai 600042 (2BHK, 1,080 sq ft)"),
            ("Loan amount", "Rs.48,00,000 sanctioned and fully disbursed on 20-Jun-2019"),
            ("Interest", "Floating; currently 8.50% p.a."),
            ("EMI", f"Rs.{emi:,} on the 5th of every month by NACH from Sahyadri Bank"),
            ("Tenure", "240 months; first EMI 05-Jul-2019, last EMI 05-Jun-2039"),
        ],
        [
            ("Section 1 - Parties and purpose", [
                "1.1 The Lender agrees to lend and the Borrowers jointly and severally agree to repay the loan for "
                "purchase of the residential property described in the schedule.",
            ]),
            ("Section 2 - Disbursement", [
                "2.1 The loan was disbursed directly to the builder in one tranche on 20-Jun-2019.",
            ]),
            ("Section 3 - Interest", [
                "3.1 Interest is floating and linked to the Navyug Prime Lending Rate (NPLR). The applicable rate is "
                "NPLR minus 6.25%, currently 8.50% per annum, computed on a monthly reducing balance.",
                "3.2 The rate resets quarterly on 1 January, 1 April, 1 July and 1 October in line with NPLR changes.",
            ]),
            ("Section 4 - Repayment", [
                f"4.1 The loan is repayable in 240 equated monthly instalments of Rs.{emi:,}, due on the 5th of each "
                "month.",
                "4.2 Upon a rate change, the Lender shall by default keep the EMI unchanged and adjust the tenure, "
                "provided the revised tenure does not extend beyond the borrower attaining 70 years of age.",
            ]),
            ("Section 5 - Security", [
                "5.1 The loan is secured by an equitable mortgage of the property by deposit of title deeds.",
            ]),
            ("Section 6 - Insurance", [
                "6.1 The Borrower shall keep the property insured against fire and natural calamities.",
                "6.2 The Borrower was offered a loan protection (credit life) insurance cover and has opted out of "
                "it. In the event of death of the Borrower, the outstanding loan remains payable by the co-borrower "
                "or legal heirs.",
            ]),
            ("Section 7 - Prepayment and part-payment", [
                "7.1 No prepayment charges or penalties shall be levied on floating-rate loans to individual "
                "borrowers for part or full prepayment, from any source of funds.",
                f"7.2 A part-prepayment shall be at least Rs.25,000 or one EMI (Rs.{emi:,}), whichever is higher. A "
                "maximum of four part-prepayments are allowed in a financial year.",
                "7.3 By default, a part-prepayment reduces the remaining tenure while the EMI stays unchanged. The "
                "Borrower may instead request a reduction in EMI by written request, subject to a processing fee "
                "of Rs.1,000 plus GST.",
                "7.4 If the loan is converted to a fixed rate, a prepayment charge of 2% of the amount prepaid applies "
                "unless the prepayment is made from the Borrower's own funds.",
                "7.5 Part-prepayments made before the 25th of a month are reflected in the next EMI's interest "
                "computation.",
            ]),
            ("Section 8 - Foreclosure", [
                "8.1 The Borrower may close the loan at any time by paying the outstanding principal plus accrued "
                "interest. Original title documents will be returned within 30 days of closure.",
            ]),
            ("Section 9 - Default", [
                "9.1 Penal charges of 2% per month apply on overdue amounts. A cheque/NACH bounce attracts Rs.750 "
                "plus GST per instance.",
                "9.2 Three consecutive missed EMIs may result in the loan being classified as non-performing and "
                "recovery under the SARFAESI Act.",
            ]),
            ("Section 10 - Tax certificates", [
                "10.1 The Lender will issue provisional and final interest certificates every financial year. Under "
                "the old tax regime, principal repayment is eligible under Section 80C (within Rs.1.5 lakh) and "
                "interest under Section 24(b) up to Rs.2 lakh for a self-occupied property. Prepayment of principal "
                "also counts under Section 80C within the same limit.",
            ]),
        ])


def school_fees(out: Path):
    render(
        out / "school_fee_structure.pdf",
        "Greenfield Vidyalaya (CBSE), Adyar, Chennai",
        "Fee Structure - Academic Year 2026-27",
        "Circular GV/ACC/2026/04 dated 15-Mar-2026  |  Applicable to Classes VI-VIII",
        [
            ("Tuition fee (annual)", "Rs.78,000"),
            ("Development fee (annual)", "Rs.12,000"),
            ("Transport fee - Zone 2 (annual)", "Rs.18,000"),
            ("Activity & lab fee (annual)", "Rs.4,000"),
            ("TOTAL annual fee - Class VII", "Rs.1,12,000 (2025-26, Class VI: Rs.1,02,000)"),
            ("Term 1 instalment (60%)", "Rs.67,200 due 10 June 2026"),
            ("Term 2 instalment (40%)", "Rs.44,800 due 10 October 2026"),
        ],
        [
            ("Section 1 - Payment schedule", [
                "1.1 Fees are payable in two instalments: Term 1 (60%) by 10 June and Term 2 (40%) by 10 October.",
                "1.2 Payment by net banking or at the school accounts office. Cash is not accepted above Rs.20,000.",
            ]),
            ("Section 2 - Late fee", [
                "2.1 A grace period of 15 days is allowed. Thereafter a late fee of Rs.100 per day applies, subject "
                "to a maximum of Rs.5,000 per instalment.",
                "2.2 Report cards and hall tickets may be withheld if fees remain unpaid at the end of the term.",
            ]),
            ("Section 3 - Items not included", [
                "3.1 Text books, note books and uniforms are purchased separately from the school store in June "
                "(approx. Rs.9,000-10,000 for Class VII).",
                "3.2 Excursions, optional clubs and summer camps are charged separately.",
                "3.3 Board examination fee of approx. Rs.2,500 is payable in Class X and Class XII.",
            ]),
            ("Section 4 - Fee revision", [
                "4.1 Fees are reviewed annually by the Fee Committee. Parents should plan for an annual increase of "
                "up to 10%.",
                "4.2 Indicative annual fees: Class VIII (2027-28) Rs.1,23,000; Class IX Rs.1,35,000; Class X "
                "Rs.1,48,000; Class XI-XII (Science) Rs.1,78,000 per year including lab charges.",
            ]),
            ("Section 5 - Refunds and withdrawal", [
                "5.1 Tuition fee is refundable pro-rata only if withdrawal notice is given before 31 July. "
                "Development fee is non-refundable.",
                "5.2 Transport fee is refundable for full unused terms only.",
            ]),
            ("Section 6 - Concessions", [
                "6.1 A 10% tuition fee concession is available for the second child studying in the school. "
                "Concessions for wards of school staff are as per the staff policy.",
            ]),
        ])


def build_documents(out: Path, facts: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    health_policy(out)
    term_policy(out)
    home_loan(out, facts["home_emi"])
    school_fees(out)
