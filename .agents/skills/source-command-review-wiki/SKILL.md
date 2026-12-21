---
name: "source-command-review-wiki"
description: "Run the Codex review loop over pending review batches"
---

# source-command-review-wiki

Use this skill when the user asks to run the migrated source command `review-wiki`.

## Command Template

1. Run `xw review-export` and list `data/review/batch-*.json` that have no matching `.verdicts.json`.
2. For each, use the `wiki-reviewer` agent to write the verdicts file.
3. Run `xw review-apply`, then `xw export` and `xw qa`.
4. Report the verifier false-accept rate and how many claims were approved, rejected, corrected or sent to a human (and how many corrections wait for a person in `xw triage`).

For extraction v2 claims, verify that a condition limits the advice and that a reported outcome actually occurred, including any follow-up duration. Distinguish an owner's past actions from instructions. Judge post attribution from the cited post bodies in the batch excerpt.
- Approve a diagram only when the cited post identifies that exact URL as a service or parts diagram. Check every DTC advice item, part note, tool and condition for copied wording, numerical support and uncertainty.
