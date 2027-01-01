# Teach a small local model to write gate-passing maps (2026-12-28)

Idea from a video on models improving their own weights (likely MIT's SEAL; not verified).
Goal: a small local model that turns a one-line design brief into a map that passes gate-lint.

## Pieces (in `distill/`)
- `prompt.py`: the one fixed prompt (rules + brief). Same for teacher data, training, eval.
- `layout.py`: the model writes a short JSON layout. It's converted to a MASTER and graded by
  the real `phase2` gate-lint. The converter never repairs mistakes.
- `teacher/*.jsonl`: examples written by Claude in Claude Code (no API spend).
- `grade_teacher.py`: grades every example and writes `data/train.jsonl` (passing only).
- `render_maps.py`: top-down picture of any batch, PASS/FAIL marked.

## Steps
1. Baseline: small model (e.g. Qwen 0.5B–3B) on held-out briefs, scored by pass rate. Needs Doug's machine.
2. Teacher -> student: LoRA fine-tune on train.jsonl, re-score.
3. Self-edit loop (the video's idea): student writes its own examples, keep the ones that raise
   its pass rate after a quick update. Only worth it if step 2 leaves a gap.

## Status
- 2026-12-28: tooling + tests done; batch_01 = 30 teacher maps, 30/30 pass gate-lint.
- 2026-12-28: batch_02 = 40 more maps aimed at gaps in batch_01 (off-center starts, side-door chains,
  U-turns, rooms behind spawn, open-plan, terse/casual briefs). 70/70 pass.
- 2026-12-28: `eval/briefs.jsonl` = 30 held-out briefs, never trained on. Scored by gate-lint only.
- 2026-12-28: no GPU, so everything runs on CPU in the cloud session (Qwen2.5-0.5B-Instruct, LoRA).
- Baseline (untrained): 0/30. Every answer had the wrong JSON shape.
- LoRA v1 (110 maps, center/size format, 29 min CPU): 5/30 pass, 30/30 parse.
  Failures are door geometry: walls off by ~1 m (center +/- half size math) and doors on the wrong wall.
- Batches 4-8 brought teacher maps to 248/248 passing.
- Change: "bounds" format. Rooms give edges x:[min,max], z:[min,max], so neighbors share a copied number.
  Same gate-lint grades it. LoRA v2 = 248 maps, bounds format (changes two things at once vs v1;
  a center-format 248 run would separate them if the gain is unclear).
- LoRA v2 result: 12/30 pass (v1 5/30, baseline 0/30). 65 min train, 4.5 min eval, final loss ~0.15.
  The 1 m gaps are gone: rooms now sit flush. All passes are straight north-south chains or one-room-off
  layouts. Failures are mostly turns: a room placed beside another with its door on the wrong wall
  (eval_008, 024, 028 put the goal off to the side with a top door). Gates: D-EXIT-02/03 x17, D-EXIT-01 x15.
- Next: targeted teacher batch of turn/side-door maps (east/west neighbors with x-side doors), then v3.
  Size vs format still not separated (would cost another ~65 min center-format run).
- 2026-12-29: batch_09 = 40 turn / side-door maps (goal beside a room, E/W chains, U-turns, stairs,
  T-junctions). Built with a placement helper so rooms sit flush and doors line up; 288/288 pass.
  Leak check caught 9 briefs copied word-for-word from eval briefs while writing; all rewritten
  (max word overlap with any eval brief now 0.43). 3 briefs that didn't match their pictures fixed.
- LoRA v3 = same recipe as v2 on 288 maps (v2's 248 + batch_09). Only the turn batch changes.
- batch_10 = 39 maps for run 4 (not in v3): grunts in corners/along walls kept 1 m inside (v2 D-ENEMY-02),
  branchy layouts with side rooms on both sides (v2 D-ROOM-03 overlaps), mixed room sizes on turns.
  327/327 pass; max word overlap with eval briefs 0.35; checked by eye.
- batch_11 = 24 maps whose briefs give exact sizes and counts (room dims, grunt/health/room totals).
  351/351 pass; max word overlap with eval briefs 0.43; counts checked by eye against renders.
- LoRA v3 result: 11/30 (v2 12/30). No gain from the turn batch. Per brief: 3 gained, 4 lost, so
  +/-1 on 30 briefs is noise. Turn briefs (003, 008, 011, 017, 024, 028, 029) still fail.
  Diagnosis: placement is now mostly right (14 of 19 failing maps have every room flush against a
  neighbour) but the side labels are wrong: e.g. eval_029 puts west_room exactly west of start, then
  marks start's door minus_z instead of minus_x. The model can't map "neighbour is west" -> "minus_x".
- Proposed v4: drop per-room side labels; the model lists links (room_a, room_b, door/open) and the
  converter works out which wall from the geometry. Gate-lint still checks flushness and door overlap.
- 2026-12-29: "links" format added (Doug approved). Rooms give x/z bounds only; "links": [[a, b, door|open]]
  says which rooms connect; the converter picks the wall from the geometry, never moves anything.
  A link between rooms that don't share an edge sets no door (gate-lint fails the exits; detail says LINK).
  9/351 teacher maps had a wide open wall meeting doors from two rooms; those links become "open".
  All 351 pass in links format. 68 tests pass. Backups of the old converter/prompt in backups/.
- LoRA v4 = 351 maps (batches 1-11), links format. Changes format AND adds batches 10-11 vs v3.

### 2026-12-29: run 4 result (links format, 351 maps)
- **18/30 pass** (baseline 0, v1 5, v2 12, v3 11). Versus v3 per brief: 8 gained, 1 lost.
- Wrong-wall labels are gone by design (the converter picks the wall). Remaining failures are geometry:
  rooms linked but not touching (9 maps, "LINK ... do not share an edge"), overlaps (4), a missing grunt in 2.
- Turn briefs are still weak (eval_004 "turn right twice" goes straight; eval_018 "T-junction" is a straight line).
  A gate pass does not mean the map matches the brief.
- Caveat: v4 changed both the format and the data size (+63 maps), so the gain can't be fully split between them.
- Trainer now saves resumable checkpoints every 20 steps (the first v4 attempt hit the 2-hour job limit at step 240).

### 2026-12-30: batch 12 + run 5 started
- Batch 12: 41 maps of turns, T-junctions, forks and loops (left = west, right = east, as in the eval briefs).
  Built flush, so every link touches. 41/41 pass. Leak check: max word overlap with an eval brief 0.42.
  By-eye check fixed one brief that didn't match its map.
- Run 5: 392 maps, links format, same settings as run 4. Only the data changed, so any change vs run 4 comes from batch 12.

### 2026-12-30: run 5 result (392 maps, + batch 12 turns)
- **17/30 pass**, flat vs run 4 (18). Per brief: gained eval_017, 018, 027; lost 019, 020, 023, 029. Within noise for 30 briefs.
- Maps with a link between rooms that don't touch: 9 -> 7.
- By eye the shapes follow turn words more often (eval_003 turns left, eval_004 turns right twice, eval_018 is a real T),
  but the model still fumbles the last placement (goal level with start, goal linked to a room it doesn't touch).
- Conclusion: more teacher data alone has stalled around 17-18/30 for this 0.5B model.

### 2026-12-30: run 5 with up to 4 tries per brief
- Gate pass: 17 (try 1, same as the plain run) -> 19 -> 22 -> **24/30** after 4 tries. About 11.5 min for all retries.
- But by eye, most of the 7 rescued maps ignore their brief: eval_005 closet on the west not east; eval_009 "loop" is a
  straight line; eval_012 has 4 rooms not 5; eval_022 "zigzag" is straight; eval_023 rooms get bigger, not smaller;
  eval_029 never goes east. Retries mostly find a simpler map that passes the rules.
- Some greedy passes miss the brief too (eval_006 has 3 grunts not 4; eval_015 has 3 rooms not 4, start has no grunt).
- Lesson: gate-lint only checks the rules. We need a brief-match check (room count, grunt count, goal direction)
  before scores mean "the model did what was asked". Eye estimate: about 15/30 are both valid and on-brief.

### 2026-12-30: brief check
- `distill/eval/brief_facts.jsonl`: checkable facts per eval brief (room count, grunts, goal direction, path shape
  as step letters, loop, dead ends, sizes...). `distill/brief_check.py` checks a layout against them. Only links
  between rooms that touch count. eval_008 is ambiguous ("its west wall"), so either reading is accepted.
- `distill/eval/reference_maps.jsonl`: one hand-built map per eval brief, all pass rules + facts (proves the facts
  can be met). Eval-only: never training data.
- Rescored (rules / on brief / both, out of 30): v1 5/0/0, v2 12/4/4, v3 11/3/3, v4 18/10/8, v5 17/10/9,
  v5 with 4 tries 24/9/9. Retries for rules alone add no on-brief maps. The links format is the big brief gain (3 -> 10).
- Bug found while building it: batch 12's two loop maps had their loop-closing door written under the wrong side
  names ("mz"/"pz"), which gate-lint silently ignored, so run 5 trained on 2 "loop" maps that were not loops.
  Fixed and the training set rebuilt. Possible gate-lint gap: unknown side names are accepted without a warning.
- `evaluate.py --need-brief`: retries continue until a map passes rules and brief.
- Run 5, 4 tries with --need-brief: rules + brief 9 -> 11 -> 11 -> 11 (on brief 12/30, ~15 min of retries).
  Only eval_005 and eval_025 got rescued. Retries help little: when the model misreads a brief it misreads it every try.
- Fixed in evaluate.py: a later failed try used to overwrite a better earlier one (rules count dipped 19 -> 18);
  now the better attempt is kept. The 11 is unaffected.
- Where it stands: about 1 in 3 briefs come out both valid and on-brief. Main misses: room counts, loops, zigzags,
  final turns, and hub rooms with 4 exits.

### 2026-12-31: run 6 started (1.5B model)
- Qwen2.5-1.5B-Instruct downloaded (2.9 GB; first try hit a Hugging Face rate limit, second worked).
- Plain fp32 training ran out of memory (>13.5 GB of 15). Now the frozen base is held in bf16 and activations are
  recomputed (gradient checkpointing); LoRA weights stay fp32. Peak 5.4 GB, ~12.7 s per map, ~4 h for 3 epochs.
- Same data (392 maps, links format, loop maps fixed) and settings as run 5. Changes vs run 5: model size, bf16 base
  during training, and the 2 fixed loop maps. Scoring merges the adapter into a full-precision base.

### 2027-01-01: run 6 result (1.5B model)
- Training: 294 steps in 3 chunks (the 2-hour limit twice), 14469 s total, final loss 0.087 (0.5B run 5: 0.102).
- **Rules 22/30, on brief 16/30, both 13/30** (run 5: 17 / 10 / 9). Single try, no retries.
- Both (rules + brief) vs run 5: gained eval_003, 005, 006, 011, 021, 023, 029; lost eval_017, 018, 024.
- Still missed: loops (009), T-junction (018), four-door hub (028), exact room and grunt counts (002, 007, 015),
  the 4 x 4 connector (010), a long east-west goal (025).
- The bigger model is the first change since the links format that clearly moved brief matching.
