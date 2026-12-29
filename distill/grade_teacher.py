#!/usr/bin/env python3
"""Grade teacher examples with gate-lint and write the training set.

Reads distill/teacher/*.jsonl ({"id", "brief", "layout"}), grades every layout,
prints failures, and writes distill/data/train.jsonl with only passing examples
in chat format (system / user / assistant) ready for fine-tuning.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from distill.layout import grade_text, to_bounds, to_links  # noqa: E402
from distill.prompt import chat  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher", default=str(ROOT / "distill" / "teacher"))
    parser.add_argument("--out", default=str(ROOT / "distill" / "data" / "train.jsonl"))
    parser.add_argument("--format", choices=["center", "bounds", "links"], default="center")
    args = parser.parse_args(argv)

    rows = []
    for path in sorted(Path(args.teacher).glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))

    passed, fails = [], Counter()
    seen_ids: set[str] = set()
    for row in rows:
        if row["id"] in seen_ids:
            print(f"DUPLICATE id {row['id']}")
            return 1
        seen_ids.add(row["id"])
        layout = {"bounds": to_bounds, "links": to_links}.get(args.format, lambda x: x)(row["layout"])
        answer = json.dumps(layout, separators=(",", ":"))
        grade = grade_text(answer)
        if grade.ok:
            passed.append({"id": row["id"], "messages": chat(row["brief"], answer, fmt=args.format)})
        else:
            fails.update(grade.failed)
            print(f"FAIL {row['id']}: {row['brief']}")
            for d in grade.detail:
                print(f"    {d}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for item in passed:
            f.write(json.dumps(item) + "\n")
    print(f"teacher: {len(passed)}/{len(rows)} pass gate-lint -> {out}")
    if fails:
        print("failed gates: " + ", ".join(f"{k} x{v}" for k, v in fails.most_common()))
    return 0 if len(passed) == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
