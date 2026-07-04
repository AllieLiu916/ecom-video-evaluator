# Feishu Sheet Workflow

Use this reference when the user gives a Feishu Sheet or Wiki Sheet URL and asks `ecom-video-evaluator` to prepare video evidence or write scored results back.

## Source Assumptions

- v1 supports Feishu electronic spreadsheets only.
- Do not support Feishu Base or ordinary Docx tables unless a future version adds separate adapters.
- A Wiki URL may point to a Sheet. Resolve the Wiki node before calling Sheet APIs when needed.
- The reference sheet shape observed during planning included:
  - `content_id`
  - `content_url`
  - `version_id`
  - `vv`
  - `male_vv`
  - `female_vv`
  - `is_ad`
  - `性别`
  - `电商感评估-AI评估结论`

## Read Flow

1. If the URL path contains `/wiki/<token>`, resolve the real object:

```bash
lark-cli wiki spaces get_node --params '{"token":"<wiki_token>"}'
```

Use `data.node.obj_token` as the spreadsheet token when `data.node.obj_type` is `sheet`.

2. Read cells with the sheet id:

```bash
lark-cli sheets +read --spreadsheet-token "<spreadsheet_token>" --sheet-id "<sheet_id>" --range "A1:Z2000"
```

3. If `lark-cli sheets +read --url "<wiki_url>"` rejects a wiki URL, use the resolved spreadsheet token path above. This is expected on some local `lark-cli` versions.

## Column Detection

Prefer these columns, in order:

- Video URL: `content_url`, `video_url`, `视频链接`, `视频地址`, `url`, `链接`
- Content ID: `content_id`, `aweme_id`, `item_id`, `视频id`, `视频ID`
- Sheet text evidence: title/caption/desc/description/文案/标题/话题/标签/hashtag

If `content_url` is a direct URL, use it. If it is a formula such as `HYPERLINK("https://www.douyin.com/video/"&A2)` or the URL cell is empty, rebuild the URL from `content_id`:

```text
https://www.douyin.com/video/{content_id}
```

Skip blank rows and rows without any usable video URL or content ID.

## Result Columns

Write a contiguous result block. If `电商感评估-AI评估结论` already exists, start there; otherwise append after the last non-empty header.

Required headers:

1. `电商感评估-AI评估结论`
2. `内容主旨与商品关联度`
3. `商品信息呈现效果`
4. `电商感层级`
5. `分析过程`
6. `证据摘要`
7. `评估状态`
8. `错误信息`
9. `评估模型`
10. `更新时间`

Column values:

- `电商感评估-AI评估结论` and `电商感层级`: `强电商感`, `弱电商感`, `无电商感`, or `风险待排查`.
- `内容主旨与商品关联度` and `商品信息呈现效果`: integer `0-100`, or `-1` only for risk review.
- `评估状态`: `ok`, `ok_text_fallback`, `needs_review`, `risk_review`, or explicit failure statuses.

## Write Flow

- Preview first without `--write`.
- Prepare evidence with `--prepare-evidence`; this downloads videos and extracts bounded frames but does not call any external model API.
- For formal scoring batches, prefer `--prepare-evidence --fetch-metadata` so the local evidence package also includes best-effort original video `title`, `description`, `hashtags`, and `author`.
- Metadata fetch does not use Computer Use, Chrome, browser cookies, or API keys. For Douyin URLs, it first requests the mobile/share HTML page such as `https://www.iesdouyin.com/share/video/{content_id}/` and parses standard `<title>` / `<meta name="description">`; for non-Douyin or fallback cases, it may try `yt-dlp --dump-single-json --skip-download`.
- Metadata is secondary evidence. If metadata fetch fails, keep scoring from frames and write `metadata_status=metadata_failed` in the evidence JSONL; do not retry through API keys, browser automation, or login-only flows.
- Prefer `--score-local` after evidence preparation so the skill can produce local `results.jsonl` without any API key:

```bash
python3 scripts/evaluate_sheet.py --score-local --evidence-jsonl "<evidence.jsonl>" --results-jsonl "<results.jsonl>" --ocr-frames --text-fallback
```

- The local scorer prioritizes recall. High-confidence rows receive scores; borderline rows write `评估状态=needs_review` with blank score/level cells and a review reason in the existing analysis/error fields. If OCR clearly hits vulgar, pornographic, prohibited-goods, or other risk signals, write `评估状态=risk_review`, both dimension scores as `-1`, and the label as `风险待排查`.
- If downloads fail but metadata is available, `--text-fallback` can still write a bounded result. These rows should be visible in the sheet via `评估状态=ok_text_fallback`.
- If `review_queue.jsonl` is created, review queued rows in-session and merge the reviewed JSONL before writeback:

```bash
python3 scripts/evaluate_sheet.py --results-jsonl "<results.jsonl>" --merge-session-results "<session.jsonl>"
```

- Ask the user to confirm the target URL, sheet id, row scope, and intended result columns.
- Only after confirmation, run with `--write --results-jsonl <path>`.
- Write headers first, then write result rows in batches.

## Evidence JSONL Fields

- `frame_paths`: primary evidence for visual product presence and display clarity.
- `sheet_text_evidence`: text columns already present in Feishu.
- `source_text_evidence`: best-effort original video text, such as `title`, `description`, `hashtags`, and `author`.
- `evidence_policy`: always `frames_primary_text_secondary`; do not let source text override contradictory frames.
- `metadata_status` / `metadata_error`: metadata fetch result, independent from media download and frame extraction status.

## Failure Handling

- `missing_video_url`: no URL and no content_id.
- `download_failed`: video cannot be downloaded.
- `extract_failed`: frames cannot be extracted.
- `model_failed`: model API call or parsing failed.
- `no_clear_result`: media or evidence is too incomplete to score.

Do not write local frame paths or long raw stack traces into the sheet.
