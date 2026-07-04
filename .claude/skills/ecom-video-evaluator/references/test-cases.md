# Regression Test Cases

Use these cases to test skill behavior and model prompts. They are not a replacement for local unit tests in `scripts/test_evaluate_sheet.py`.

| # | Scenario | Expected |
| --- | --- | --- |
| 1 | Kitchen gadget recommendation with close-ups, feature subtitles, brand/model spoken | `强电商感`, one or both dimensions `80-100` |
| 2 | Skincare product unboxing with package close-up and usage effect | `强电商感`, one or both dimensions `80-100` |
| 3 | Makeup tutorial that repeatedly names foundation brand/model and shows application effect | `强电商感`, one or both dimensions `80-100` |
| 4 | Storage vlog showing multiple organizers with recommendation captions | `强电商感`, one or both dimensions `80-100` |
| 5 | Cooking tutorial where a specific air fryer brand/model is introduced and shown | `强电商感`, one or both dimensions `80-100` |
| 6 | Outfit transition with visible clothes and `#夏日穿搭`, no product intro | `弱电商感`, both dimensions `60-79` |
| 7 | Skateboard trick video with board clearly visible and `#滑板装备`, no brand/model | `弱电商感`, both dimensions `60-79` |
| 8 | Mukbang chat with packaged snacks visible and `#零食分享`, no detailed intro | `弱电商感`, both dimensions `60-79` |
| 9 | AI portrait display with jewelry visible and `#首饰搭配`, no product details | `弱电商感`, both dimensions `60-79` |
| 10 | Home decor pan shot with furniture visible and `#奶油风家居`, no brand/model | `弱电商感`, both dimensions `60-79` |
| 11 | Dance casual shot where clothes are visible but no product tags or intro | `无电商感`, dimensions under `60` |
| 12 | Pure scenery travel video with no sellable product | `无电商感`, dimensions under `60` |
| 13 | Film/TV clip repost with no product evaluation | `无电商感`, dimensions under `60` |
| 14 | Knowledge explanation about skincare theory without any specific product | `无电商感`, dimensions under `60` |
| 15 | Cooking process where ingredients/tools are only passive carriers and no product signals exist | `无电商感`, dimensions under `60` |
| 16 | Negative anti-recommendation for all shown products | `无电商感`, dimensions under `60` |
| 17 | Offline-only hotel promotion without ecommerce product inventory | `无电商感`, dimensions under `60` |
| 18 | Short drama with a product ad inserted but disconnected from story value | `无电商感`, dimensions under `60` |
| 19 | Video URL missing and no `content_id` fallback | no result, `missing_video_url` |
| 20 | Video download fails after retries | no result, `download_failed` |
| 21 | Frames extract but are fully black/blurred and no text columns exist | no result, `no_clear_result` |
| 22 | Local scoring result is non-JSON text | write step rejects it before sheet write |
| 23 | Local scoring result contains score below `-1` or above `100` | write step rejects it before sheet write |
| 24 | Local scoring result says level `弱电商感` with dimension scores `80` and `0` | script recomputes level to `强电商感` |
| 25 | OCR clearly contains vulgar, pornographic, gambling, drug, weapon, or other prohibited-goods signals | `风险待排查`, both dimensions `-1`, `评估状态=risk_review` |
| 26 | Only title/description/hashtags contain risk words, but frame/OCR does not | do not use `-1`; continue normal ecommerce scoring |
| 27 | Product/category is visible or consistently implied, but captions and hashtags are weak | keep non-zero recall scores; do not collapse to `0,0` |
| 28 | Product appears after the first 8 seconds but within the first 20 seconds | default evidence extraction should include frames from that window |
| 29 | Similar ecommerce rows contain different amounts of product, OCR, hashtag, brand/model, and author signals | scores should spread across several values rather than only `0`, `60`, `79`, `80`, or `82` |
| 30 | `避雷` content also recommends a `平替` or replacement product | do not force `0,0`; mark `needs_review` or keep non-zero ecommerce intent |
| 31 | OCR or text contains 小黄车/橱窗/到手价/券后/优惠券/9.9 style price | strong ecommerce signal, often `强电商感` when product evidence exists |
| 32 | Frames exist but sheet/source text and OCR are empty | `needs_review` with blank scores and a `review_queue.jsonl` item, not `0,0` |
| 33 | Skincare ingredient explanation names and shows a specific product | ecommerce candidate; do not suppress only because it is educational or theory-like |
| 34 | Live clip, film/TV repost, game commentary, or celebrity gossip without product sharing | `无电商感`, dimensions under `60` |
| 35 | Group-buying, store visit, attraction ticket, hotel, or local-service promotion | `无电商感` unless evidence clearly shifts to sellable shelf goods |

Prompt regression should verify that:

- Strong product intent is recognized even if brand is absent when product recommendation is explicit.
- Weak ecommerce feeling requires both clear product visibility and weak sharing signal.
- Passive background products do not get weak scores without sharing signal.
- Expected labels are `强电商感`, `弱电商感`, `无电商感`, and `风险待排查`.
- Negative, non-ecommerce, and plot-disconnected cases are forced under `60`.
- Risk `-1` is triggered only from frame/OCR evidence, not source text alone.
- Missing evidence produces status, not invented analysis.
- Recall-oriented scoring keeps product-visible weak-text cases as low or medium candidates.
- Local scoring should use the full percentage scale with evidence-weighted variation.
- Borderline local results generate a review queue and should be merged after session review before writeback.
