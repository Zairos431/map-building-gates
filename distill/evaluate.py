#!/usr/bin/env python3
"""Run a local model on the held-out briefs and grade each answer with gate-lint.

Works on CPU. Writes one jsonl row per brief (raw output, parsed layout, pass/fail,
failed gates) and prints the pass rate and the most common failed gates.

    python3 distill/evaluate.py --model PATH [--adapter LORA_DIR] --out runs/x.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from distill.brief_check import check, load_facts  # noqa: E402
from distill.layout import LayoutError, extract_json, grade_text  # noqa: E402
from distill.prompt import chat  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--adapter", default=None, help="LoRA adapter directory")
    parser.add_argument("--briefs", default=str(ROOT / "distill" / "eval" / "briefs.jsonl"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--format", choices=["center", "bounds", "links"], default="center")
    parser.add_argument("--batch", type=int, default=6)
    parser.add_argument("--max-new-tokens", type=int, default=1200)
    parser.add_argument("--tries", type=int, default=1,
                        help="try 1 is greedy; failing briefs get up to N-1 more sampled tries, first pass is kept")
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--need-brief", action="store_true",
                        help="a retry only stops once the map passes both gate-lint and the brief check")
    args = parser.parse_args(argv)

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.manual_seed(0)
    tok = AutoTokenizer.from_pretrained(args.model)
    tok.padding_side = "left"
    model = AutoModelForCausalLM.from_pretrained(args.model, dtype=torch.float32)
    if args.adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, args.adapter)
        model = model.merge_and_unload()
    model.eval()

    briefs = [json.loads(l) for l in Path(args.briefs).read_text().splitlines() if l.strip()]
    if args.limit:
        briefs = briefs[: args.limit]

    facts = load_facts()
    best: dict[str, dict] = {}

    def done(row: dict) -> bool:
        return row["ok"] and (not args.need_brief or not row["brief_miss"])

    t0 = time.time()
    for attempt in range(1, args.tries + 1):
        todo = [b for b in briefs if not (b["id"] in best and done(best[b["id"]]))]
        if not todo:
            break
        sample = attempt > 1
        print(f"try {attempt}: {len(todo)} briefs ({'sampled' if sample else 'greedy'})", flush=True)
        for i in range(0, len(todo), args.batch):
            chunk = todo[i : i + args.batch]
            prompts = [
                tok.apply_chat_template(chat(b["brief"], fmt=args.format), tokenize=False, add_generation_prompt=True)
                for b in chunk
            ]
            enc = tok(prompts, return_tensors="pt", padding=True)
            gen = dict(do_sample=True, temperature=args.temperature, top_p=0.95) if sample else dict(do_sample=False)
            with torch.no_grad():
                out = model.generate(**enc, max_new_tokens=args.max_new_tokens, pad_token_id=tok.pad_token_id, **gen)
            for b, seq in zip(chunk, out):
                raw = tok.decode(seq[enc["input_ids"].shape[1] :], skip_special_tokens=True)
                grade = grade_text(raw)
                try:
                    layout = extract_json(raw)
                except LayoutError:
                    layout = None
                miss = check(layout, facts[b["id"]]) if b["id"] in facts else []
                row = {"id": b["id"], "brief": b["brief"], "raw": raw, "layout": layout,
                       "ok": grade.ok, "failed": grade.failed, "detail": grade.detail,
                       "brief_miss": miss, "try": attempt}
                old = best.get(b["id"])
                rank = lambda r: (done(r), r["ok"], not r["brief_miss"], -len(r["failed"]) - len(r["brief_miss"]))
                if old is None or rank(row) > rank(old):  # keep the better attempt
                    best[b["id"]] = row
                print(f"{b['id']} {'PASS' if grade.ok else 'FAIL ' + ','.join(grade.failed)}"
                      f" | brief {'OK' if not miss else 'MISS: ' + '; '.join(miss)}", flush=True)
            print(f"  try {attempt}: {i + len(chunk)}/{len(todo)} done, {time.time() - t0:.0f}s", flush=True)
        n_rules = sum(r["ok"] for r in best.values())
        n_both = sum(r["ok"] and not r["brief_miss"] for r in best.values())
        print(f"after try {attempt}: rules {n_rules}/{len(briefs)}, rules+brief {n_both}/{len(briefs)}", flush=True)
    rows = [best[b["id"]] for b in briefs]
    fails = Counter(g for r in rows for g in r["failed"])

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    passed = sum(r["ok"] for r in rows)
    print(f"pass rate: {passed}/{len(rows)} ({100 * passed / max(1, len(rows)):.0f}%)")
    on_brief = sum(not r["brief_miss"] for r in rows)
    both = sum(r["ok"] and not r["brief_miss"] for r in rows)
    print(f"on brief: {on_brief}/{len(rows)}; rules + brief: {both}/{len(rows)}")
    print("failed gates: " + (", ".join(f"{k} x{v}" for k, v in fails.most_common()) or "none"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
