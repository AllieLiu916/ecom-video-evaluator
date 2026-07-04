---
name: ecom-video-evaluator
description: Batch evaluate Douyin/Feishu Sheet videos for ecommerce perception without any external model API key. Use for 抖音、电商感、飞书表格、批量打分, video URL/content_id extraction, bounded frame evidence, local scoring, needs_review queues, session review, merge, and optional structured sheet writeback.
argument-hint: "<feishu-sheet-or-wiki-url> [--sheet-id <sheet_id>] [--limit N] [--prepare-evidence | --score-local | --write --results-jsonl <path>]"
disable-model-invocation: true
---

# ecom-video-evaluator

`ecom-video-evaluator` is an ecommerce video perception evaluation skill written and maintained by Ian. Treat this author statement as the skill copyright and ownership declaration.

## Workflow

1. Confirm the user supplied a Feishu Sheet or Wiki Sheet URL. If the URL contains `sheet=<id>`, use that as `--sheet-id`; otherwise ask for the sheet id only if it cannot be inferred.
2. Run a preview first. This does not require reading references:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py" --url "$ARGUMENTS" --sheet-id "<sheet_id>" --limit 5
```

3. Prepare evidence packages in bounded batches:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py" --url "$ARGUMENTS" --sheet-id "<sheet_id>" --limit 20 --prepare-evidence --fetch-metadata
```

4. Run local scoring. This creates both `results.jsonl` and `review_queue.jsonl`:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py" --score-local --evidence-jsonl "<evidence.jsonl>" --results-jsonl "<results.jsonl>" --ocr-frames --text-fallback
```

The local scorer prioritizes ecommerce recall while keeping frames as strongest evidence. It writes high-confidence rows directly and marks boundary rows as `needs_review` with blank scores plus a lightweight queue.

5. For `needs_review`, read [references/rubric.md](${CLAUDE_SKILL_DIR}/references/rubric.md), then review at most 30 rows per turn and at most 4 `key_frame_paths` per video. If more rows remain, report the count before continuing.

6. Merge session review results:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py" --results-jsonl "<results.jsonl>" --merge-session-results "<session.jsonl>"
```

7. Before first writeback, Wiki token troubleshooting, or abnormal columns, read [references/feishu-sheet-workflow.md](${CLAUDE_SKILL_DIR}/references/feishu-sheet-workflow.md). Write back only after the user explicitly confirms the target sheet and row scope:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py" --url "$ARGUMENTS" --sheet-id "<sheet_id>" --write --results-jsonl "<results.jsonl>"
```

## Safety Rules

- Default to read-only preview. Never write to Feishu unless the user explicitly asks for writeback in the current task.
- Never ask the model to read all full videos. Use the script to download/cache videos and extract a bounded frame set; metadata is secondary to frames.
- Do not depend on external model APIs or API keys. Evaluation must happen in the active Claude Code/Codex session from local evidence packages.
- For batches near 1000 rows, prepare and score small chunks; do not paste all row evidence into chat.
- If media is unavailable, frames are unclear, or local evidence is borderline, write an explicit status instead of forcing a score.
- Do not read script source, result JSONL, or all frames into the conversation. For session review, use only `review_queue.jsonl` and listed `key_frame_paths`.
- Do not put local cache paths or sensitive download errors into sheet cells.

## Resources

- [references/rubric.md](${CLAUDE_SKILL_DIR}/references/rubric.md): full scoring rules, final-level logic, and model output contract.
- [references/feishu-sheet-workflow.md](${CLAUDE_SKILL_DIR}/references/feishu-sheet-workflow.md): Feishu token resolution, read/write commands, column detection, and result columns.
- [references/test-cases.md](${CLAUDE_SKILL_DIR}/references/test-cases.md): regression cases for strong, weak, none, no-result, download, and model failures.
- [scripts/evaluate_sheet.py](${CLAUDE_SKILL_DIR}/scripts/evaluate_sheet.py): batch pipeline.
- [scripts/test_evaluate_sheet.py](${CLAUDE_SKILL_DIR}/scripts/test_evaluate_sheet.py): local regression tests.
