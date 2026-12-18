# Family Finance Agent - Sahaya Family

A chatbot that reasons over a whole household's money: who earns, who pays, shared goals, loans and policies.

## Build steps
| Step | What | Status |
|---|---|---|
| 1 | Data generator: 2 years of transactions, goals, loans, investments, PDFs, planted problems | done |
| 2 | SQL tool (DuckDB) + RAG pipeline over PDFs (chunking, embeddings, Chroma) | done |
| 3 | Agent: OpenAI function-calling loop, calculator, what-if simulator, memory | done |
| 4 | Streamlit UI, 50-question eval set, demo script | done |

## Run step 1
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python data_gen\generate_data.py
```
Output goes to `family_finance_data/`; the answer key for the planted problems is in `evals/ground_truth.json`
(kept outside the data folder so the agent can't read it).

The family: Sahaya Raj (father), Sahaya Mary (mother), Sahaya Jeon Ronaldo (son, 19), Sahaya Pavithra
(daughter, 12), Martin (grandfather, 72). All banks, insurers, the lender and the school are fictional.
Put API keys in `.env` (git-ignored).

## Run step 2
```
.venv\Scripts\python scripts\build_index.py      # embeds the PDFs into chroma_db/ (needs OPENAI_API_KEY)
.venv\Scripts\python scripts\test_step2.py       # smoke-tests both tools
```
- `tools/sql_tool.py` - `query_finances(sql)`: read-only DuckDB over the CSV/JSON files; file access is disabled after loading.
- `tools/rag_tool.py` - `search_documents(query, k, doc)`: one chunk per policy clause, OpenAI `text-embedding-3-small`, Chroma; returns cited clauses like `home_loan_agreement.pdf §7.1 (p.1)`.

## Run step 3 (the agent)
```
.venv\Scripts\python scripts\chat.py                         # interactive chat ('reset', 'exit')
.venv\Scripts\python scripts\chat.py -q "Can we buy a 15 lakh car next year?"
```
Model defaults to `gpt-5.5`; override with `OPENAI_MODEL=...` in `.env` or `--model`.

| Tool | File | Purpose |
|---|---|---|
| `query_finances(sql)` | tools/sql_tool.py | read-only DuckDB over the data |
| `search_documents(query, doc, k)` | tools/rag_tool.py | cited policy/loan/fee clauses |
| `calculate(operation, ...)` | tools/calculator.py | EMI, prepayment, SIP FV, required SIP, inflation, arithmetic |
| `simulate_scenario(changes, months)` | tools/simulator.py | month-by-month baseline vs what-if projection |
| `get_family_rules()` / `save_memory(note)` | tools/memory.py | household rules, past decisions, saved notes |

The loop lives in `agent/agent.py`: the model plans, calls tools (in parallel when independent), recovers from tool errors, and answers with a `Sources:` line. Each tool call is recorded in `AgentResult.steps` for the UI and evals.

## Run step 4 (app + evals)
```
.venv\Scripts\streamlit run app.py                   # http://localhost:8501
.venv\Scripts\python evals\build_eval_set.py         # regenerate the 50 questions + expected answers from the data
.venv\Scripts\python evals\run_evals.py --limit 8    # quick check
.venv\Scripts\python evals\run_evals.py              # full run (~50 agent calls; results in evals/results/)
```
- **App tabs:** chat with a live tool trace · dashboard (cash flow, categories, who pays, fairness, Ronaldo's
  ordering pattern) · goals and loans with projections · rule-based alerts with "Ask the agent" buttons.
- **Evals:** expected numbers are computed from the data and tools, so they stay correct if the data is regenerated.
  A question passes if every expected number appears (within tolerance), every keyword group matches, and,
  for open-ended questions, an LLM judge accepts the answer against a rubric.
- **Demo:** `docs/demo_script.md`.

## Eval results (gpt-5.5, 2026-12-17)
**47/50 passed (94%)** on the first full run; the expected tools were used on all 50; 4.1 tool calls and 16 s per question on average.
- Q04 failed only because the check wanted the weekday pattern, which the question didn't ask for. The check is now fixed, so it passes when re-scored.
- Q46 (idle money) is a real miss: the agent didn't point to the Rs.1.25L of bonus parked "to decide later" in family_rules.md.
- Q47 (life cover) is a partial miss: it correctly says Raj is under-insured but leaves out that loan-protection insurance was opted out (home_loan_agreement.pdf §6.2).
