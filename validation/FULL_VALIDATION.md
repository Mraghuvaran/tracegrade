# Full-benchmark validation: HumanEval (164 tasks)

Two models, three trials per task, execution grading through Tracegrade. Intervals are task-cluster bootstraps: whole tasks are resampled because repeated trials of one task are correlated.

| Model | Pass@1 | Task-cluster 95% CI | Row bootstrap (reference) | ICC | Published | Delta | In interval |
| --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek V4.1 Flash (`deepseek-v4.1-flash`) | 87.2% | 82.5% - 91.1% | 84.1% - 90.2% | 0.565 | n/a | n/a | n/a |
| SubQ Savant 1.4 Free (`subq-savant-1.4-free`) | 88.4% | 84.1% - 92.3% | 85.6% - 91.3% | 0.506 | n/a | n/a | n/a |

No verified published HumanEval baselines for these hosted models; absolute estimates with intervals only.

## Cost and reliability

| Model | Tokens | Tokens / pass | Wall clock | s / pass | API spend |
| --- | --- | --- | --- | --- | --- |
| DeepSeek V4.1 Flash | 371,993 | 867 | 5.1 min | 0.7 | $0.3530 list cost |
| SubQ Savant 1.4 Free | 436,897 | 1004 | 10.7 min | 1.5 | $0.00 (local CPU) |

## Paired model comparison

- Shared tasks: 164
- Mean per-task pass-rate delta (SubQ Savant 1.4 Free - DeepSeek V4.1 Flash): +1.2 pp (95% CI -1.8 to +4.3 pp)
- Sign-flip permutation p: 0.506
- Per-task record: 14 wins, 11 losses, 139 ties (SubQ Savant 1.4 Free vs DeepSeek V4.1 Flash)

The paired delta is not statistically reliable at this sample size; treat the ordering as provisional.

## Caveats (still apply at full scale)

1. **Serving** - local quantized weights or hosted endpoint routing may differ from the full-precision checkpoints behind published numbers.
2. **Sampling** - temperature 0.2 with 3 trials, not greedy decoding.
3. **Prompting** - a chat system prompt asking for code only, not the EvalPlus raw-completion protocol.
4. **Grading** - execution with a 10 s timeout and a denied-import guard (process/network/filesystem modules blocked; `os`/`sys` allowed).
5. **Contamination** - Qwen reports 10-gram decontamination of HumanEval (arXiv:2409.12186).

A point estimate above a published baseline, with the baseline inside the task-cluster interval, is consistency — not a demonstrated win.

## Artifacts

- DeepSeek V4.1 Flash: `validation/full-deepseek-v4.1-flash/artifacts/humaneval-20261209-064732-75b5da.json`
- SubQ Savant 1.4 Free: `validation/full-subq-savant-1.4-free/artifacts/humaneval-20261209-065815-d747b9.json`

Reproduce:

```bash
python validation/run_humaneval.py --provider go --model deepseek-v4.1-flash --limit 164 --trials 3 --concurrency 8 --max-tokens 3072 --reported-pass1 -1 --out-dir validation/full-deepseek-v4.1-flash
python validation/run_humaneval.py --provider go --model subq-savant-1.4-free --limit 164 --trials 3 --concurrency 8 --max-tokens 3072 --reported-pass1 -1 --out-dir validation/full-subq-savant-1.4-free
python validation/compare_full.py --left full-deepseek-v4.1-flash --right full-subq-savant-1.4-free
```
