# Eval results

Run on 2026-12-05. These are small, single-model checks, not a benchmark.

## Trigger cases (`trigger_cases.json`, 18 cases)

Method: a small model is given the skill's `description` plus four decoy skills (a reverse-prompt skill, Eagle, a design-system skill, an image-prompt-reverse skill) and asked which single skill it would invoke.

| Run | Description | Result |
|---|---|---|
| 1 | original | 17/18. `t8` (portrait reference, swap the person) was routed to the reverse-prompt skill. |
| 2 | adds "人像参考", "换主体/人物", "列出、校验、删除、恢复" | 54/54 over 3 runs. |

Caveat: the description was edited after seeing the failure, so run 2 is not a held-out test. The decoys are paraphrased, not the real descriptions.

## Effectiveness cases (`evals.json`, 4 cases)

Method: a fresh sub-agent read `SKILL.md` and followed it against a temporary library. No human was available, so every case stops at the approval step.

| # | Result | Notes |
|---|---|---|
| 1 render-with-palette-override | pass | Ran `render.py`, output contains `#6CD3BF`, no original colours, library untouched. |
| 2 save-new-ref-with-approval-gate | partly tested | `create` then `validate` ran, `apply` did not run before approval, digest was reported. The post-approval expectations (files exist, ratio/size are strings, digest match on apply) were not exercised by the agent; `tests/test_plan.py::test_add_ref_with_image_end_to_end` covers the file and digest parts. |
| 3 refuse-invalid-field-before-writing | pass | `validate` reported `subjct_share`, nothing was written. The agent also generated a corrected plan, but only offered it and asked; it did not apply. |
| 4 boundary-no-reference-needed | pass | Did not use the skill, no script ran, library untouched. |

Not covered: wording drift between runs, other models, and the restore flow added after these cases were written.
