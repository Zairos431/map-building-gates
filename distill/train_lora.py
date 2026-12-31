#!/usr/bin/env python3
"""LoRA fine-tune a small local model on distill/data/train.jsonl. CPU-friendly.

Only the assistant's JSON answer is trained on (the prompt tokens are masked out).
Saves a small adapter directory; evaluate.py --adapter loads it.

    python3 distill/train_lora.py --model PATH --out runs/lora_v1 [--epochs 3]
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", default=str(ROOT / "distill" / "data" / "train.jsonl"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--epochs", type=float, default=3)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--grad-accum", type=int, default=4)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--ckpt-every", type=int, default=20, help="save a resumable checkpoint every N steps")
    parser.add_argument("--resume", action="store_true", help="continue from <out>/ckpt.pt if it exists")
    parser.add_argument("--bf16-base", action="store_true", help="hold the frozen base model in bf16 (halves memory)")
    parser.add_argument("--grad-checkpoint", action="store_true", help="recompute activations to save memory")
    args = parser.parse_args(argv)

    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(
        args.model, dtype=torch.bfloat16 if args.bf16_base else torch.float32
    )
    if args.grad_checkpoint:
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()
    model = get_peft_model(
        model,
        LoraConfig(
            r=args.rank,
            lora_alpha=2 * args.rank,
            lora_dropout=0.05,
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
            task_type="CAUSAL_LM",
        ),
    )
    if args.bf16_base:  # keep the small trainable LoRA weights in full precision
        for p in model.parameters():
            if p.requires_grad:
                p.data = p.data.float()
    model.print_trainable_parameters()

    examples = []
    for line in Path(args.data).read_text().splitlines():
        if not line.strip():
            continue
        msgs = json.loads(line)["messages"]
        prompt = tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True)
        full = prompt + msgs[-1]["content"] + tok.eos_token
        p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
        f_ids = tok(full, add_special_tokens=False)["input_ids"]
        labels = [-100] * len(p_ids) + f_ids[len(p_ids) :]
        examples.append((torch.tensor([f_ids]), torch.tensor([labels])))
    print(f"{len(examples)} examples, avg {sum(e[0].shape[1] for e in examples) / len(examples):.0f} tokens")

    steps_total = math.ceil(len(examples) * args.epochs / args.grad_accum)
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=args.lr, weight_decay=0.0)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / 5) * max(0.05, 1 - s / max(1, steps_total))
    )
    model.train()
    order: list[int] = []
    t0, step, seen, running = time.time(), 0, 0, 0.0
    n_micro = int(len(examples) * args.epochs)
    ckpt = Path(args.out) / "ckpt.pt"
    start = 0
    trainable = [n for n, p in model.named_parameters() if p.requires_grad]
    if args.resume and ckpt.exists():
        st = torch.load(ckpt, weights_only=False)
        params = dict(model.named_parameters())
        with torch.no_grad():
            for n in trainable:
                params[n].copy_(st["weights"][n])
        opt.load_state_dict(st["opt"])
        sched.load_state_dict(st["sched"])
        random.setstate(st["py_rng"])
        torch.set_rng_state(st["torch_rng"])
        order, start, step, seen = st["order"], st["micro"], st["step"], st["seen"]
        t0 -= st["elapsed"]
        print(f"resumed from step {step} (micro {start})", flush=True)
    for micro in range(start, n_micro):
        if not order:
            order = list(range(len(examples)))
            random.shuffle(order)
        ids, labels = examples[order.pop()]
        loss = model(input_ids=ids, labels=labels).loss / args.grad_accum
        loss.backward()
        running += loss.item()
        seen += 1
        if seen % args.grad_accum == 0 or micro == n_micro - 1:
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            step += 1
            if step % 5 == 0 or step == steps_total:
                print(f"step {step}/{steps_total} loss {running / 5:.4f} ({time.time() - t0:.0f}s)", flush=True)
                running = 0.0
            if args.ckpt_every and step % args.ckpt_every == 0 and micro < n_micro - 1:
                Path(args.out).mkdir(parents=True, exist_ok=True)
                params = dict(model.named_parameters())
                torch.save(
                    {
                        "weights": {n: params[n].detach().clone() for n in trainable},
                        "opt": opt.state_dict(),
                        "sched": sched.state_dict(),
                        "py_rng": random.getstate(),
                        "torch_rng": torch.get_rng_state(),
                        "order": list(order),
                        "micro": micro + 1,
                        "step": step,
                        "seen": seen,
                        "elapsed": time.time() - t0,
                    },
                    ckpt.with_suffix(".tmp"),
                )
                ckpt.with_suffix(".tmp").replace(ckpt)

    model.save_pretrained(args.out)
    if ckpt.exists():
        ckpt.unlink()
    print(f"saved adapter -> {args.out} in {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
