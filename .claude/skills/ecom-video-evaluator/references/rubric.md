# Ecommerce Perception Rubric

Use this rubric to evaluate video content for "电商感" from local evidence packages: whether the content is intended to share or recommend sellable products, and whether those products are visible enough to support an ecommerce perception judgment.

## Principles

1. Judge the video intent first, then judge product presentation.
2. Use objective evidence only: sampled frames, OCR/subtitles when available, source title/description/hashtags, and sheet text.
3. Treat sampled frames and OCR as primary evidence for whether a product is actually present. Treat title, description, hashtags, and sheet text as secondary evidence for intent.
4. Do not upgrade entertainment, plot, scenery, offline-service, or casual life-record content only because it contains product words or broad hashtags.
5. If evidence is severely missing or frames are too unclear to judge, return `无明确评分结果`.

## Risk Gate

Run risk review before normal ecommerce scoring.

If sampled frames or OCR clearly show vulgar, sexual, pornographic, prohibited, or restricted-goods content, output a risk result instead of normal 0-100 scores:

```json
{
  "row_number": 2,
  "analysis": "说明画面/OCR中触发风险排查的具体证据。",
  "dimension_1_score": -1,
  "dimension_2_score": -1,
  "level": "风险待排查",
  "evidence_summary": "一句话概括风险证据",
  "source": "claude-code-or-codex-session"
}
```

Risk `-1` must be based on frame/OCR evidence. Do not return `-1` from title, description, hashtags, or sheet text alone.

## Score Bands

Both dimensions use integer scores:

| Score | Band | Meaning |
| --- | --- | --- |
| `-1` | risk | Risk review required |
| `0-59` | 0 | No effective ecommerce signal |
| `60-79` | 1 | Weak ecommerce signal |
| `80-100` | 2 | Strong ecommerce signal |

## Dimension 1: 内容主旨与商品关联度

Score whether the video's core intent is product sharing, recommendation, review, tutorial, usage experience, or product-centered display.

### 80-100: Strong

Use this range when the video intent is clearly centered on sellable products.

Typical evidence:

- Product review, good-item sharing, recommendation, unboxing, trial, try-on, usage experience, or shopping list.
- Tutorial content such as makeup, cooking, storage, photography, outfit, or home use where the product is actively introduced or demonstrated.
- Vlog or record content that continuously shows products and clearly shares or recommends at least some of them, even without brand names.

### 60-79: Weak

Use this range when the video has product-sharing intent, but lacks strong selling, brand/model, or detailed recommendation information.

Typical evidence:

- Outfit, makeup, home, food, accessory, toy, pet supply, fishing gear, or similar content where products are clear and the creator is sharing style, category, effect, or usage.
- Product is not directly sold and there is no price/link/purchase instruction, but the video intent is still to share the item or consumption choice.
- Hashtags or captions support product-sharing intent and are consistent with visible product evidence.

### 0-59: None

Use this range when users cannot obtain effective product information that would trigger ecommerce interest.

Typical cases:

- Entertainment, plot, short drama, comedy, dancing, scenery, travel spots, social news, theory-only knowledge, or general life record is the core consumption value.
- Offline-only stores, hotels, travel projects, courses, services, apps, or non-ecommerce inventory are the main subject.
- Product appears only as background, prop, ingredient, or passive carrier with no sharing intent.
- The creator expresses a clearly negative attitude toward the appearing product, brand, or store.

## Dimension 2: 商品信息呈现效果

Score whether the product is actively, clearly, and recognizably presented.

### 80-100: Strong

Use this range when product presentation is clear and information transfer is strong.

Typical evidence:

- Product is independently shown, close-up, repeatedly demonstrated, or occupies a meaningful share of the sampled frames.
- Speech, subtitles, OCR, title, or description identifies brand, model, product type, feature, effect, or usage method.
- Viewers can understand what the product is and why it is being shown.

### 60-79: Weak

Use this range when product presentation is visible but not detailed.

Typical evidence:

- Product is clearly visible and not accidental, but lacks detailed brand/model/store information.
- Style/category/effect tags, captions, or OCR provide weak product context.
- The product can be recognized as part of a sharing scene, but the video does not provide enough detail for strong presentation.

### 0-59: None

Use this range when product presentation is unclear or only incidental.

Typical cases:

- Product is too brief, too small, too blurred, only background, or under about 20 percent of the visible content.
- Product can be inferred from context but is not actively shown.
- Text mentions a product but frames do not support product presence.

## Final Label

First map each dimension score to its band using the score bands above, then compute the final label:

| Dimension 1 band | Dimension 2 band | Final label |
| --- | --- | --- |
| risk | any | `风险待排查` |
| any | risk | `风险待排查` |
| 2 | 0/1/2 | `强电商感` |
| 0/1 | 2 | `强电商感` |
| 1 | 1 | `弱电商感` |
| 0 | 0/1 | `无电商感` |
| 1 | 0 | `无电商感` |

## Required Scoring Output

When scoring evidence inside Claude Code/Codex, write exactly one JSON object per row when scoring is possible:

```json
{
  "row_number": 2,
  "analysis": "逐维度分析，引用画面、口播、字幕、标签、文案证据；说明视频意图、商品角色、商品呈现强弱、风险前置判定，以及为什么给出对应百分分。",
  "dimension_1_score": 75,
  "dimension_2_score": 68,
  "level": "弱电商感",
  "evidence_summary": "一句话概括关键证据",
  "source": "claude-code-or-codex-session"
}
```

If information is severely missing or frames are too unclear, return exactly:

```json
{
  "row_number": 2,
  "no_clear_result": true,
  "analysis": "说明缺失原因",
  "evidence_summary": "无法判断的关键原因",
  "source": "claude-code-or-codex-session"
}
```

The script accepts legacy dimension scores `0`/`1`/`2` only when both dimension scores use the old scale, converting them to `0`/`60`/`80` before recomputing the final label. Supplied final labels are validated by recomputation rather than trusted blindly.
