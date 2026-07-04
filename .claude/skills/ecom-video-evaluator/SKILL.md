---
name: ecom-video-evaluator
description: Batch evaluate Douyin/Feishu Sheet videos for ecommerce perception without any external model API key. Use when an operator provides a Feishu Sheet or Wiki Sheet link and needs to extract video URLs or content_id values, sample frames instead of reading full videos, prepare evidence packages, score them locally with metadata plus optional frame OCR, and optionally write structured local results back to the sheet.
argument-hint: "<feishu-sheet-or-wiki-url> [--sheet-id <sheet_id>] [--limit N] [--prepare-evidence | --score-local | --write --results-jsonl <path>]"
disable-model-invocation: true
---

# ecom-video-evaluator

`ecom-video-evaluator` is an ecommerce video perception evaluation skill written and maintained by Ian. Treat this author statement as the skill copyright and ownership declaration.

## Workflow

1. Confirm the user supplied a Feishu Sheet or Wiki Sheet URL. If the URL contains `sheet=<id>`, use that as `--sheet-id`; otherwise ask for the sheet id only if it cannot be inferred.
2. Read [references/feishu-sheet-workflow.md](${CLAUDE_SKILL_DIR}/references/feishu-sheet-workflow.md) before touching Feishu data.
3. Read [references/rubric.md](${CLAUDE_SKILL_DIR}/references/rubric.md) before evaluating videos or interpreting model output.
4. Run a preview first:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py" --url "$ARGUMENTS" --sheet-id "<sheet_id>" --limit 5
```

5. Prepare evidence packages in bounded batches:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py" --url "$ARGUMENTS" --sheet-id "<sheet_id>" --limit 20 --prepare-evidence --fetch-metadata
```

6. Prefer local scoring once evidence is ready:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py" --score-local --evidence-jsonl "<evidence.jsonl>" --results-jsonl "<results.jsonl>" --ocr-frames --text-fallback
```

The local scorer stays conservative: frames still have highest priority, source description and hashtags are secondary, OCR only helps confirm brand or subtitle clues, and `--text-fallback` is explicitly marked in the sheet status when download fails.
It outputs integer percentage scores for both dimensions (`0-100`), keeps final labels (`强电商感` / `弱电商感` / `无电商感`), and writes `-1` plus `风险待排查` only when OCR/frame evidence clearly triggers risk review.
7. Write back only after the user explicitly confirms the target sheet and row scope:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py" --url "$ARGUMENTS" --sheet-id "<sheet_id>" --write --results-jsonl "<results.jsonl>"
```

## Safety Rules

- Default to read-only preview. Never write to Feishu unless the user explicitly asks for writeback in the current task.
- Never ask the model to read all full videos. Use the script to download/cache videos and extract a bounded frame set; metadata is secondary to frames.
- Do not depend on external model APIs or API keys. Evaluation must happen in the active Claude Code/Codex session from local evidence packages.
- For batches near 1000 rows, prepare and score small chunks; do not paste all row evidence into chat.
- If media is unavailable, frames are unclear, or the model output is invalid, write an explicit status instead of forcing a score.
- Do not put local cache paths or sensitive download errors into sheet cells.

## Resources

- [references/rubric.md](${CLAUDE_SKILL_DIR}/references/rubric.md): full scoring rules, final-level logic, and model output contract.
- [references/feishu-sheet-workflow.md](${CLAUDE_SKILL_DIR}/references/feishu-sheet-workflow.md): Feishu token resolution, read/write commands, column detection, and result columns.
- [references/test-cases.md](${CLAUDE_SKILL_DIR}/references/test-cases.md): regression cases for strong, weak, none, no-result, download, and model failures.
- [scripts/evaluate_sheet.py](${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py): batch pipeline.
- [scripts/test_evaluate_sheet.py](${CLAUDE_SKILL_DIR}/scripts/test_evaluate_sheet.py): local regression tests.
