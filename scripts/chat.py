"""Terminal chat with the Family Finance Agent.

    python scripts/chat.py                      # interactive (type 'reset' or 'exit')
    python scripts/chat.py -q "question" [-q "follow-up" ...]
    python scripts/chat.py --model gpt-4.1 -q "..."
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from agent import FamilyFinanceAgent  # noqa: E402


def show_step(step):
    args = step.args.get("sql") or step.args.get("query") or json.dumps(step.args, ensure_ascii=False)
    args = " ".join(str(args).split())
    err = " ERROR" if isinstance(step.result, dict) and "error" in step.result else ""
    print(f"  -> {step.tool}({args[:150]}{'...' if len(args) > 150 else ''}) [{step.seconds}s]{err}")


def run(agent, q):
    print(f"\nYou: {q}\n[tools]")
    res = agent.ask(q, on_step=show_step)
    print(f"\nAgent ({res.model}, {len(res.steps)} tool calls, "
          f"{res.usage['prompt_tokens']:,} in / {res.usage['completion_tokens']:,} out tokens):\n")
    print(res.answer)
    print("-" * 80)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-q", action="append", help="question (repeat for follow-ups)")
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    agent = FamilyFinanceAgent(**({"model": a.model} if a.model else {}))
    if a.q:
        for q in a.q:
            run(agent, q)
        return
    print("Sahaya Family Finance Agent - ask anything ('reset' clears the chat, 'exit' quits)")
    while True:
        try:
            q = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q.lower() in ("exit", "quit"):
            break
        if q.lower() == "reset":
            agent.reset()
            print("(chat cleared)")
            continue
        if q:
            run(agent, q)


if __name__ == "__main__":
    main()
