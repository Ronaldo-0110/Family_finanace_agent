# Demo video script - Sahaya Family Finance Agent (~3 minutes)

Setup before recording: `.venv\Scripts\streamlit run app.py`, open http://localhost:8501, click **New chat**,
browser zoom 110%. Run each question once beforehand so you know roughly what the answers say.

---

### 0:00 - Hook (Dashboard tab)
> "Most finance apps track one person. But a household has several earners, shared bills, and goals that
> belong to everyone. This is an AI agent that understands a whole family's money."

Show the sidebar: five family members, their incomes and roles.
Scroll the **Dashboard**: income vs expenses (point at the January, June and Diwali spikes), the "who pays"
chart, and the fairness table (Mary spends ~77% of her income on shared costs vs Raj's ~55%).

### 0:30 - Tracking (Chat tab)
Click **"How much did our family spend on food last month? Who spent the most?"**
> "It writes SQL against two years of transactions." Expand **How I worked this out** and show the query.

### 0:50 - Affordability: the multi-step one
Click **"Can we buy a 15 lakh car next year without hurting Pavithra's education fund?"**
While it runs, narrate the live status: *querying finances -> checking family rules -> calculating EMI ->
simulating scenarios*.
> "It compared paying cash with taking a loan, ran both through a month-by-month simulation, and checked the
> family's own rule that Pavithra's education SIP is untouchable."

### 1:40 - Insurance: structured + unstructured data
Click **"If Grandpa is hospitalised, are we covered?"**
> "Now it's reading the actual policy PDF." Point at the citation **§5.3**: heart conditions are excluded
> until August 2027, plus a 20% co-pay. "Most people discover this in the hospital."

### 2:10 - Alerts tab
Show the cards: the Rs.84,999 international charge at 2 AM, the duplicate Netflix, the emergency fund below
6 months. Click **Ask the agent** on the unusual transaction and switch to the chat to show the explanation.

### 2:35 - What-if
Type: **"What if Mom's job is lost for 6 months?"**
> "It projects cash flow and goals month by month, so the family can plan instead of panicking."

### 2:55 - Close
> "SQL over the data, RAG over the documents, a calculator, a what-if simulator and family memory, all
> orchestrated by an LLM. It's scored on a 50-question eval set built from problems planted in the data."
Show `evals/results/*_summary.md` briefly.
