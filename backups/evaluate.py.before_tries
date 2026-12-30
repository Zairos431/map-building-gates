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

    rows, fails = [], Counter()
    t0 = time.time()
    for i in range(0, len(briefs), args.batch):
        chunk = briefs[i : i + args.batch]
        prompts = [
            tok.apply_chat_template(chat(b["brief"], fmt=args.format), tokenize=False, add_generation_prompt=True)
            for b in chunk
        ]
        enc = tok(prompts, return_tensors="pt", padding=True)
        with torch.no_grad():
            out = model.generate(
                **enc, max_new_tokens=args.max_new_tokens, do_sample=False, pad_token_id=tok.pad_token_id
            )
        for b, seq in zip(chunk, out):
            raw = tok.decode(seq[enc["input_ids"].shape[1] :], skip_special_tokens=True)
            grade = grade_text(raw)
            try:
                layout = extract_json(raw)
            except LayoutError:
                layout = None
            fails.update(grade.failed)
            rows.append({"id": b["id"], "brief": b["brief"], "raw": raw, "layout": layout,
                         "ok": grade.ok, "failed": grade.failed, "detail": grade.detail})
            print(f"{b['id']} {'PASS' if grade.ok else 'FAIL ' + ','.join(grade.failed)}", flush=True)
        print(f"  {len(rows)}/{len(briefs)} done, {time.time() - t0:.0f}s", flush=True)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    passed = sum(r["ok"] for r in rows)
    print(f"pass rate: {passed}/{len(rows)} ({100 * passed / max(1, len(rows)):.0f}%)")
    print("failed gates: " + (", ".join(f"{k} x{v}" for k, v in fails.most_common()) or "none"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
