"""
Run the agent on the eval set and score it.

    python evals/run_evals.py                    # all 50, 4 in parallel
    python evals/run_evals.py --limit 8          # quick smoke run
    python evals/run_evals.py --ids Q01 Q30      # specific questions
    python evals/run_evals.py --category alerts --workers 2 --model gpt-4.1

Scoring per question (deterministic first, LLM judge only for open-ended items):
  numbers  - each expected number must appear in the answer (within tol_pct); handles
             "Rs.34,947", "34.9k", "1.2L", "1.5 Cr", "₹3,84,081".
  keywords - each synonym group must match at least once (case-insensitive).
  judge    - for items with a rubric, an LLM grades the answer against it (PASS/FAIL + reason).
  pass     = all three pass. Tool usage is reported but not required.

Writes evals/results/<timestamp>.jsonl and a markdown summary next to it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from openai import OpenAI  # noqa: E402

from agent.agent import DEFAULT_MODEL, FamilyFinanceAgent  # noqa: E402

EVAL_SET = ROOT / "evals" / "eval_set.json"
RESULTS = ROOT / "evals" / "results"

NUM_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(crore|cr|lakhs?|lacs?|l|k)?(?![a-z])", re.IGNORECASE)
UNIT = {"cr": 1e7, "crore": 1e7, "l": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "k": 1e3}


def extract_numbers(text: str) -> list[float]:
    out = []
    for num, unit in NUM_RE.findall(text):
        try:
            v = float(num.replace(",", ""))
        except ValueError:
            continue
        out.append(v * UNIT.get(unit.lower(), 1) if unit else v)
    return out


def number_found(expected: float, found: list[float], tol_pct: float) -> bool:
    tol = max(abs(expected) * tol_pct / 100, 0.5)
    return any(abs(f - expected) <= tol for f in found)


JUDGE_PROMPT = """You are grading a family-finance assistant's answer.
Question: {q}
Reference answer: {ref}
Rubric (all points must be satisfied): {rubric}

Assistant's answer:
<<<
{answer}
>>>

Grade strictly against the rubric. Minor wording or rounding differences are fine; wrong conclusions or
missing rubric points are not. Reply as JSON: {{"pass": true|false, "reason": "<one sentence>"}}"""


def judge(client: OpenAI, model: str, item: dict, answer: str) -> dict:
    resp = client.chat.completions.create(
        model=model, response_format={"type": "json_object"},
        messages=[{"role": "user", "content": JUDGE_PROMPT.format(
            q=item["question"], ref=item["reference"], rubric=item["judge"], answer=answer)}])
    try:
        return json.loads(resp.choices[0].message.content)
    except json.JSONDecodeError:
        return {"pass": False, "reason": "judge returned invalid JSON"}


def score(item: dict, answer: str, client: OpenAI, judge_model: str) -> dict:
    found = extract_numbers(answer)
    low = answer.lower()
    num_checks = [dict(label=n["label"], expected=n["value"], ok=number_found(n["value"], found, n["tol_pct"]))
                  for n in item["numbers"]]
    kw_checks = [dict(any_of=g, ok=any(k.lower() in low for k in g)) for g in item["keywords"]]
    j = judge(client, judge_model, item, answer) if item.get("judge") else None
    ok = all(c["ok"] for c in num_checks) and all(c["ok"] for c in kw_checks) and (j is None or j.get("pass"))
    return dict(passed=bool(ok), numbers=num_checks, keywords=kw_checks, judge=j)


def run_one(item: dict, model: str, judge_model: str) -> dict:
    agent = FamilyFinanceAgent(model=model)
    t0 = time.time()
    try:
        res = agent.ask(item["question"])
        answer, steps, usage, err = res.answer, res.steps, res.usage, None
    except Exception as e:  # keep the run going; record the failure
        answer, steps, usage, err = "", [], {}, f"{type(e).__name__}: {e}"
    secs = round(time.time() - t0, 1)
    s = score(item, answer, agent.client, judge_model) if not err else dict(passed=False, numbers=[], keywords=[], judge=None)
    used = sorted({st.tool for st in steps})
    return dict(id=item["id"], category=item["category"], question=item["question"], reference=item["reference"],
                answer=answer, error=err, seconds=secs, tool_calls=len(steps), tools_used=used,
                expected_tools=item["tools"], tools_ok=all(t in used for t in item["tools"]),
                tool_errors=sum(1 for st in steps if isinstance(st.result, dict) and "error" in st.result),
                usage=usage, **s)


def summarise(results: list[dict], model: str) -> str:
    n = len(results)
    passed = sum(r["passed"] for r in results)
    cats: dict[str, list] = {}
    for r in results:
        cats.setdefault(r["category"], []).append(r)
    tok_in = sum(r["usage"].get("prompt_tokens", 0) for r in results)
    tok_out = sum(r["usage"].get("completion_tokens", 0) for r in results)
    lines = [f"# Eval results - {model} - {datetime.now():%Y-%m-%d %H:%M}", "",
             f"**Overall: {passed}/{n} passed ({100 * passed / n:.0f}%)**  ",
             f"Expected tools used: {sum(r['tools_ok'] for r in results)}/{n} · "
             f"avg tool calls {sum(r['tool_calls'] for r in results) / n:.1f} · "
             f"avg latency {sum(r['seconds'] for r in results) / n:.0f}s · "
             f"tokens {tok_in:,} in / {tok_out:,} out", "",
             "| Category | Passed |", "|---|---|"]
    for c, rs in sorted(cats.items()):
        lines.append(f"| {c} | {sum(r['passed'] for r in rs)}/{len(rs)} |")
    fails = [r for r in results if not r["passed"]]
    if fails:
        lines += ["", "## Failures", ""]
        for r in sorted(fails, key=lambda r: r["id"]):
            why = [f"missing number {c['label']} ({c['expected']:,})" for c in r["numbers"] if not c["ok"]]
            why += [f"missing keyword {c['any_of']}" for c in r["keywords"] if not c["ok"]]
            if r["judge"] and not r["judge"].get("pass"):
                why.append(f"judge: {r['judge'].get('reason')}")
            if r["error"]:
                why.append(f"error: {r['error']}")
            lines.append(f"- **{r['id']}** ({r['category']}) {r['question']}  \n  -> {'; '.join(why)}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--judge-model", default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--category")
    a = ap.parse_args()

    items = json.loads(EVAL_SET.read_text(encoding="utf-8"))
    if a.ids:
        items = [i for i in items if i["id"] in a.ids]
    if a.category:
        items = [i for i in items if i["category"] == a.category]
    if a.limit:
        items = items[:a.limit]
    judge_model = a.judge_model or a.model
    print(f"Running {len(items)} questions with {a.model} (judge: {judge_model}, workers: {a.workers})")

    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    results = []
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(run_one, it, a.model, judge_model): it for it in items}
        for f in as_completed(futs):
            r = f.result()
            results.append(r)
            print(f"  {'PASS' if r['passed'] else 'FAIL'} {r['id']} [{r['category']}] "
                  f"{r['tool_calls']} tools, {r['seconds']}s")
    results.sort(key=lambda r: r["id"])
    (RESULTS / f"{stamp}.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in results), encoding="utf-8")
    summary = summarise(results, a.model)
    (RESULTS / f"{stamp}_summary.md").write_text(summary, encoding="utf-8")
    print("\n" + summary + f"\n\nSaved: evals/results/{stamp}.jsonl")


if __name__ == "__main__":
    main()
