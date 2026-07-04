#!/usr/bin/env python3
"""Local regression tests for ecom-video-evaluator."""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT_PATH = SKILL_DIR / "scripts" / "evaluate_sheet.py"

spec = importlib.util.spec_from_file_location("evaluate_sheet", SCRIPT_PATH)
evaluate_sheet = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules["evaluate_sheet"] = evaluate_sheet
spec.loader.exec_module(evaluate_sheet)


class FakeClient(evaluate_sheet.SheetClient):
    def __init__(self, values):
        self.values = values
        self.writes = []

    def read_values(self, cell_range):
        return self.values

    def write_values(self, start_cell, values):
        self.writes.append((start_cell, values))


def make_args(**overrides):
    defaults = {
        "url": "",
        "spreadsheet_token": "",
        "sheet_id": "e5fd46",
        "range": "A1:Z2000",
        "limit": None,
        "start_row": 2,
        "end_row": None,
        "batch_size": 20,
        "work_dir": tempfile.mkdtemp(prefix="ecom-video-evaluator-test-"),
        "prepare_evidence": False,
        "evaluate": False,
        "score_local": False,
        "write": False,
        "force": False,
        "max_frames": 8,
        "fetch_metadata": False,
        "metadata_timeout": 20,
        "metadata_retries": 0,
        "download_timeout": 45,
        "browser_cookies": "",
        "evidence_jsonl": "",
        "results_jsonl": "",
        "review_queue_jsonl": "",
        "merge_session_results": "",
        "ocr_frames": False,
        "ocr_lang": "chi_sim+eng",
        "ocr_max_frames": 8,
        "text_fallback": False,
        "sleep_seconds": 0,
        "input_json": "",
        "output_json": "",
        "mock_response_file": "",
    }
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


class SkillStructureTests(unittest.TestCase):
    def test_claude_skill_path_and_no_root_duplicate(self):
        self.assertTrue((SKILL_DIR / "SKILL.md").exists())
        self.assertFalse((SKILL_DIR.parents[2] / "ecom-video-evaluator" / "SKILL.md").exists())

    def test_skill_frontmatter_and_author_statement(self):
        content = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: ecom-video-evaluator", content)
        self.assertIn("disable-model-invocation: true", content)
        self.assertIn("argument-hint:", content)
        self.assertIn("written and maintained by Ian", content)
        self.assertIn("references/rubric.md", content)
        self.assertIn("references/feishu-sheet-workflow.md", content)
        self.assertIn("references/test-cases.md", content)

    def test_skill_has_no_api_key_dependency(self):
        combined = "\n".join(
            path.read_text(encoding="utf-8")
            for path in [
                SKILL_DIR / "SKILL.md",
                SKILL_DIR / "scripts" / "evaluate_sheet.py",
                SKILL_DIR / "references" / "feishu-sheet-workflow.md",
            ]
        )
        self.assertNotIn("ECOM_VIDEO_EVAL_API_KEY", combined)
        self.assertNotIn("OPENAI_API_KEY", combined)
        self.assertNotIn("--api-key", combined)

    def test_openai_yaml_prompt(self):
        content = (SKILL_DIR / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertIn('display_name: "ecom-video-evaluator"', content)
        self.assertIn("$ecom-video-evaluator", content)

    def test_parser_defaults_use_eight_uniform_frames_and_more_ocr(self):
        args = evaluate_sheet.build_arg_parser().parse_args([])
        self.assertEqual(args.max_frames, 8)
        self.assertEqual(args.ocr_max_frames, 8)


class ColumnAndUrlTests(unittest.TestCase):
    def setUp(self):
        fixture = SKILL_DIR / "scripts" / "test_fixtures" / "reference_sheet.json"
        self.values = json.loads(fixture.read_text(encoding="utf-8"))["values"]
        self.plan = evaluate_sheet.plan_columns(self.values)

    def test_detect_reference_columns(self):
        self.assertEqual(self.plan.content_id_index, 0)
        self.assertEqual(self.plan.video_url_index, 1)
        self.assertEqual(self.plan.result_start_index, 8)

    def test_formula_url_rebuilds_from_content_id(self):
        url, content_id = evaluate_sheet.build_video_url(self.values[1], self.plan)
        self.assertEqual(content_id, "7530634297872272703")
        self.assertEqual(url, "https://www.douyin.com/video/7530634297872272703")

    def test_blank_url_rebuilds_from_content_id(self):
        url, content_id = evaluate_sheet.build_video_url(self.values[2], self.plan)
        self.assertEqual(content_id, "7625874901131702138")
        self.assertEqual(url, "https://www.douyin.com/video/7625874901131702138")

    def test_direct_url_is_used(self):
        url, content_id = evaluate_sheet.build_video_url(self.values[3], self.plan)
        self.assertEqual(content_id, "7626655405608043195")
        self.assertEqual(url, "https://example.com/video.mp4")

    def test_a1_columns(self):
        self.assertEqual(evaluate_sheet.col_to_a1(0), "A")
        self.assertEqual(evaluate_sheet.col_to_a1(25), "Z")
        self.assertEqual(evaluate_sheet.col_to_a1(26), "AA")
        self.assertEqual(evaluate_sheet.cell_name(2, 8), "I2")
        self.assertEqual(evaluate_sheet.expand_range("I1", [[1] * 10]), "I1:R1")
        self.assertEqual(evaluate_sheet.expand_range("I2", [[1] * 10, [2] * 10]), "I2:R3")


class ScoringParseTests(unittest.TestCase):
    def test_compute_final_level(self):
        self.assertEqual(evaluate_sheet.compute_final_level(59, 59), "无电商感")
        self.assertEqual(evaluate_sheet.compute_final_level(60, 60), "弱电商感")
        self.assertEqual(evaluate_sheet.compute_final_level(80, 40), "强电商感")
        self.assertEqual(evaluate_sheet.compute_final_level(40, 80), "强电商感")
        self.assertEqual(evaluate_sheet.compute_final_level(-1, 80), "风险待排查")

    def test_parse_recomputes_inconsistent_level(self):
        parsed = evaluate_sheet.parse_scoring_output(
            json.dumps(
                {
                    "analysis": "商品是核心主角。",
                    "dimension_1_score": 2,
                    "dimension_2_score": 0,
                    "level": "弱",
                    "evidence_summary": "有商品推荐。",
                },
                ensure_ascii=False,
            )
        )
        self.assertEqual(parsed["dimension_1_score"], 80)
        self.assertEqual(parsed["dimension_2_score"], 0)
        self.assertEqual(parsed["level"], "强电商感")
        self.assertEqual(parsed["status"], "ok")

    def test_parse_recomputes_numeric_level(self):
        parsed = evaluate_sheet.parse_scoring_output(
            json.dumps(
                {
                    "analysis": "商品是核心主角。",
                    "dimension_1_score": 2,
                    "dimension_2_score": 0,
                    "level": 1,
                    "evidence_summary": "有商品推荐。",
                },
                ensure_ascii=False,
            )
        )
        self.assertEqual(parsed["dimension_1_score"], 80)
        self.assertEqual(parsed["dimension_2_score"], 0)
        self.assertEqual(parsed["level"], "强电商感")
        self.assertEqual(parsed["status"], "ok")

    def test_parse_no_clear_result(self):
        parsed = evaluate_sheet.parse_scoring_output(
            '{"no_clear_result": true, "analysis": "画面模糊", "evidence_summary": "无法识别商品"}'
        )
        self.assertEqual(parsed["status"], "no_clear_result")
        self.assertEqual(parsed["level"], "")

    def test_parse_rejects_non_json(self):
        with self.assertRaises(evaluate_sheet.PipelineError):
            evaluate_sheet.parse_scoring_output("not json")

    def test_parse_rejects_invalid_score(self):
        with self.assertRaises(evaluate_sheet.PipelineError):
            evaluate_sheet.parse_scoring_output(
                '{"analysis":"x","dimension_1_score":101,"dimension_2_score":0,"level":"强","evidence_summary":"x"}'
            )

    def test_parse_risk_result(self):
        parsed = evaluate_sheet.parse_scoring_output(
            '{"analysis":"OCR命中风险词","dimension_1_score":-1,"dimension_2_score":-1,"level":"风险待排查","evidence_summary":"风险"}'
        )
        self.assertEqual(parsed["status"], "risk_review")
        self.assertEqual(parsed["dimension_1_score"], -1)
        self.assertEqual(parsed["dimension_2_score"], -1)
        self.assertEqual(parsed["level"], "风险待排查")


class PipelineTests(unittest.TestCase):
    def setUp(self):
        fixture = SKILL_DIR / "scripts" / "test_fixtures" / "reference_sheet.json"
        self.values = json.loads(fixture.read_text(encoding="utf-8"))["values"]

    def test_preview_does_not_write(self):
        client = FakeClient(self.values)
        summary = evaluate_sheet.run_pipeline(make_args(limit=2), client=client)
        self.assertEqual(summary["mode"], "preview")
        self.assertEqual(summary["selected_rows"], 2)
        self.assertEqual(client.writes, [])

    def test_prepare_evidence_with_fake_media(self):
        client = FakeClient(self.values)

        def fake_prepare(item, args):
            return {
                "row_number": item.row_number,
                "content_id": item.content_id,
                "video_url": item.video_url,
                "text_evidence": item.text_evidence,
                "frame_paths": ["/tmp/frame_001.jpg"],
                "status": "evidence_ready",
                "error": "",
                "updated_at": "2026-07-03T00:00:00+08:00",
            }

        args = make_args(limit=2, prepare_evidence=True)
        summary = evaluate_sheet.run_pipeline(args, client=client, media_preparer=fake_prepare)
        self.assertEqual(summary["mode"], "prepare_evidence")
        self.assertEqual(summary["prepared_rows"], 2)
        self.assertEqual(summary["status_counts"]["evidence_ready"], 2)
        evidence_path = Path(summary["evidence_jsonl"])
        self.assertTrue(evidence_path.exists())
        self.assertEqual(len(evidence_path.read_text(encoding="utf-8").splitlines()), 2)

    def test_prepare_evidence_item_splits_sheet_text_and_policy(self):
        values = [["content_id", "content_url", "文案"], ["1", "https://example.com/video.mp4", "表格文案 #鞋子"]]
        plan = evaluate_sheet.plan_columns(values)
        item = evaluate_sheet.prepare_rows(values, plan, limit=1)[0]
        args = make_args(fetch_metadata=False)

        with mock.patch.object(evaluate_sheet, "download_video", return_value=Path("/tmp/video.mp4")), mock.patch.object(
            evaluate_sheet, "extract_frames", return_value=[Path("/tmp/frame_001.jpg")]
        ), mock.patch.object(evaluate_sheet.subprocess, "run") as run_mock:
            evidence = evaluate_sheet.prepare_evidence_item(item, args)

        self.assertEqual(evidence["status"], "evidence_ready")
        self.assertEqual(evidence["sheet_text_evidence"], {"文案": "表格文案 #鞋子"})
        self.assertEqual(evidence["source_text_evidence"], {})
        self.assertEqual(evidence["metadata_status"], "metadata_skipped")
        self.assertEqual(evidence["evidence_policy"], "frames_primary_text_secondary")
        run_mock.assert_not_called()

    def test_fetch_source_metadata_success(self):
        args = make_args(fetch_metadata=True, metadata_timeout=3, metadata_retries=1)
        output = json.dumps(
            {
                "title": "标题",
                "description": "原视频描述 #好物推荐",
                "tags": ["好物推荐", "鞋子"],
                "uploader": "作者",
            },
            ensure_ascii=False,
        )
        proc = argparse.Namespace(returncode=0, stdout=output, stderr="")

        with mock.patch.object(evaluate_sheet.shutil, "which", return_value="/usr/bin/yt-dlp"), mock.patch.object(
            evaluate_sheet.subprocess, "run", return_value=proc
        ):
            metadata = evaluate_sheet.fetch_source_metadata("https://example.com/video/1", args)

        self.assertEqual(metadata["metadata_status"], "metadata_ready")
        self.assertEqual(metadata["metadata_error"], "")
        self.assertEqual(metadata["source_text_evidence"]["description"], "原视频描述 #好物推荐")
        self.assertEqual(metadata["source_text_evidence"]["hashtags"], ["好物推荐", "鞋子"])
        self.assertEqual(metadata["source_text_evidence"]["author"], "作者")

    def test_fetch_source_metadata_passes_browser_cookies(self):
        args = make_args(fetch_metadata=True, metadata_timeout=3, browser_cookies="chrome")
        output = json.dumps({"title": "标题"}, ensure_ascii=False)
        proc = argparse.Namespace(returncode=0, stdout=output, stderr="")

        with mock.patch.object(evaluate_sheet, "fetch_url_text", side_effect=RuntimeError("skip share")), mock.patch.object(
            evaluate_sheet.shutil, "which", return_value="/usr/bin/yt-dlp"
        ), mock.patch.object(evaluate_sheet.subprocess, "run", return_value=proc) as run_mock:
            metadata = evaluate_sheet.fetch_source_metadata("https://www.douyin.com/video/1", args)

        self.assertEqual(metadata["metadata_status"], "metadata_ready")
        cmd = run_mock.call_args.args[0]
        self.assertIn("--cookies-from-browser", cmd)
        self.assertIn("chrome", cmd)

    def test_parse_douyin_share_html_extracts_description_hashtags_author(self):
        page = """
        <html><head>
          <title>新手入坑野钓不用迷茫，带上这款饵料就能轻松入门！DK#多曼过江风 #钓 - 抖音</title>
          <meta name="description" content="新手入坑野钓不用迷茫，带上这款饵料就能轻松入门！DK#多曼过江风 #钓鱼 #dou是钓鱼人 - 多曼垂钓日常于20260516发布在抖音，已经收获了2328个喜欢，来抖音，记录美好生活！"/>
        </head></html>
        """
        parsed = evaluate_sheet.parse_douyin_share_html(page)
        self.assertEqual(parsed["description"], "新手入坑野钓不用迷茫，带上这款饵料就能轻松入门！DK#多曼过江风 #钓鱼 #dou是钓鱼人")
        self.assertEqual(parsed["hashtags"], ["多曼过江风", "钓鱼", "dou是钓鱼人"])
        self.assertEqual(parsed["author"], "多曼垂钓日常")
        self.assertTrue(parsed["title"].startswith("新手入坑野钓不用迷茫"))
        self.assertFalse(parsed["title"].endswith("抖音"))

    def test_fetch_source_metadata_uses_douyin_share_fallback_before_ytdlp(self):
        args = make_args(fetch_metadata=True, metadata_timeout=3)
        page = """
        <html><head>
          <title>好物分享 #鞋子 - 抖音</title>
          <meta name="description" content="好物分享 #鞋子 #软底 - 作者名于20260703发布在抖音，已经收获了10个喜欢，来抖音，记录美好生活！"/>
        </head></html>
        """

        with mock.patch.object(evaluate_sheet, "fetch_url_text", return_value=page), mock.patch.object(
            evaluate_sheet.subprocess, "run"
        ) as run_mock:
            metadata = evaluate_sheet.fetch_source_metadata("https://www.douyin.com/video/7639970429352342755", args)

        self.assertEqual(metadata["metadata_status"], "metadata_ready")
        self.assertEqual(metadata["metadata_error"], "")
        self.assertEqual(metadata["source_text_evidence"]["description"], "好物分享 #鞋子 #软底")
        self.assertEqual(metadata["source_text_evidence"]["hashtags"], ["鞋子", "软底"])
        self.assertEqual(metadata["source_text_evidence"]["author"], "作者名")
        run_mock.assert_not_called()

    def test_fetch_source_metadata_ignores_challenge_placeholder_and_uses_ytdlp(self):
        args = make_args(fetch_metadata=True, metadata_timeout=3)
        challenge_page = "<html><head><title>验证码中间页</title></head></html>"
        output = json.dumps(
            {
                "title": "真正标题",
                "description": "真正描述 #好物推荐",
                "tags": ["好物推荐"],
                "uploader": "作者",
            },
            ensure_ascii=False,
        )
        proc = argparse.Namespace(returncode=0, stdout=output, stderr="")

        with mock.patch.object(evaluate_sheet, "fetch_url_text", return_value=challenge_page), mock.patch.object(
            evaluate_sheet.shutil, "which", return_value="/usr/bin/yt-dlp"
        ), mock.patch.object(evaluate_sheet.subprocess, "run", return_value=proc):
            metadata = evaluate_sheet.fetch_source_metadata("https://www.douyin.com/video/1", args)

        self.assertEqual(metadata["metadata_status"], "metadata_ready")
        self.assertEqual(metadata["source_text_evidence"]["title"], "真正标题")

    def test_metadata_failure_does_not_block_frame_evidence(self):
        item = evaluate_sheet.RowItem(
            row_number=2,
            row=[],
            content_id="1",
            video_url="https://example.com/video.mp4",
            text_evidence={},
        )
        args = make_args(fetch_metadata=True, metadata_timeout=3)
        proc = argparse.Namespace(returncode=1, stdout="", stderr="metadata unavailable")

        with mock.patch.object(evaluate_sheet.shutil, "which", return_value="/usr/bin/yt-dlp"), mock.patch.object(
            evaluate_sheet.subprocess, "run", return_value=proc
        ), mock.patch.object(evaluate_sheet, "download_video", return_value=Path("/tmp/video.mp4")), mock.patch.object(
            evaluate_sheet, "extract_frames", return_value=[Path("/tmp/frame_001.jpg")]
        ):
            evidence = evaluate_sheet.prepare_evidence_item(item, args)

        self.assertEqual(evidence["status"], "evidence_ready")
        self.assertEqual(evidence["metadata_status"], "metadata_failed")
        self.assertEqual(evidence["source_text_evidence"], {})
        self.assertIn("metadata unavailable", evidence["metadata_error"])

    def test_fetch_metadata_flag_defaults_to_no_source_fetch(self):
        item = evaluate_sheet.RowItem(
            row_number=2,
            row=[],
            content_id="1",
            video_url="https://example.com/video.mp4",
            text_evidence={},
        )
        args = make_args(fetch_metadata=False)

        with mock.patch.object(evaluate_sheet, "download_video", return_value=Path("/tmp/video.mp4")), mock.patch.object(
            evaluate_sheet, "extract_frames", return_value=[Path("/tmp/frame_001.jpg")]
        ), mock.patch.object(evaluate_sheet.subprocess, "run") as run_mock:
            evidence = evaluate_sheet.prepare_evidence_item(item, args)

        self.assertEqual(evidence["metadata_status"], "metadata_skipped")
        self.assertEqual(evidence["source_text_evidence"], {})
        run_mock.assert_not_called()

    def test_download_video_timeout_returns_pipeline_error(self):
        with mock.patch.object(evaluate_sheet.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="yt-dlp", timeout=5)):
            with self.assertRaises(evaluate_sheet.PipelineError):
                evaluate_sheet.download_video("https://www.douyin.com/video/1", Path(tempfile.mkdtemp()), 5)

    def test_write_results_jsonl(self):
        client = FakeClient(self.values)
        results_path = Path(tempfile.mkdtemp(prefix="ecom-video-evaluator-results-")) / "results.jsonl"
        rows = [
            {
                "row_number": 2,
                "content_id": "7530634297872272703",
                "video_url": "https://www.douyin.com/video/7530634297872272703",
                "dimension_1_score": 1,
                "dimension_2_score": 1,
                "analysis": "服饰清晰可见且有弱分享信号。",
                "evidence_summary": "穿搭标签。",
                "source": "unit-test",
            },
            {
                "row_number": 3,
                "content_id": "7625874901131702138",
                "video_url": "https://www.douyin.com/video/7625874901131702138",
                "dimension_1_score": 2,
                "dimension_2_score": 0,
                "analysis": "商品推荐明确。",
                "evidence_summary": "有推荐证据。",
                "source": "unit-test",
            },
        ]
        evaluate_sheet.write_jsonl(results_path, rows)
        args = make_args(write=True, results_jsonl=str(results_path))
        summary = evaluate_sheet.run_pipeline(args, client=client)
        self.assertEqual(summary["mode"], "write")
        self.assertEqual(summary["written_rows"], 2)
        self.assertGreaterEqual(len(client.writes), 2)
        self.assertEqual(client.writes[0][0], "I1")
        self.assertEqual(client.writes[0][1][0][0], "电商感评估-AI评估结论")
        self.assertEqual(client.writes[1][1][0][0], "弱电商感")
        self.assertEqual(client.writes[1][1][0][1], 60)
        self.assertEqual(client.writes[1][1][0][2], 60)
        self.assertEqual(client.writes[1][1][0][3], "弱电商感")
        self.assertEqual(client.writes[1][1][1][0], "强电商感")
        self.assertEqual(client.writes[1][1][1][1], 80)
        self.assertEqual(client.writes[1][1][1][2], 0)
        self.assertEqual(client.writes[1][1][1][3], "强电商感")

    def test_missing_url_prepare_status(self):
        values = [["content_url", "标题"], ["", "无链接"]]
        client = FakeClient(values)
        args = make_args(limit=1, prepare_evidence=True)
        summary = evaluate_sheet.run_pipeline(args, client=client)
        self.assertEqual(summary["status_counts"]["missing_video_url"], 1)

    def test_score_local_strong_product_result(self):
        evidence_path = Path(tempfile.mkdtemp(prefix="ecom-video-evaluator-evidence-")) / "evidence.jsonl"
        result_path = evidence_path.parent / "results.jsonl"
        evaluate_sheet.write_jsonl(
            evidence_path,
            [
                {
                    "row_number": 102,
                    "content_id": "1",
                    "video_url": "https://www.douyin.com/video/1",
                    "sheet_text_evidence": {},
                    "source_text_evidence": {
                        "title": "好物推荐 冲锋衣上身分享",
                        "description": "这件冲锋衣真的值得买 #冲锋衣 #好物推荐",
                        "hashtags": ["冲锋衣", "好物推荐"],
                        "author": "穿搭好物直播间",
                    },
                    "frame_paths": ["/tmp/frame_001.jpg"],
                    "status": "evidence_ready",
                    "error": "",
                }
            ],
        )
        args = make_args(score_local=True, evidence_jsonl=str(evidence_path), results_jsonl=str(result_path))
        summary = evaluate_sheet.score_local_evidence(args)
        rows = evaluate_sheet.read_jsonl(result_path)
        self.assertEqual(summary["mode"], "score_local")
        self.assertGreaterEqual(rows[0]["dimension_1_score"], 80)
        self.assertGreaterEqual(rows[0]["dimension_2_score"], 60)
        self.assertEqual(rows[0]["level"], "强电商感")

    def test_score_local_negative_attitude_returns_zero(self):
        evidence = {
            "row_number": 103,
            "content_id": "2",
            "video_url": "https://www.douyin.com/video/2",
            "sheet_text_evidence": {},
            "source_text_evidence": {"description": "这个面膜避雷，真的不推荐买 #面膜"},
            "frame_paths": ["/tmp/frame_001.jpg"],
            "status": "evidence_ready",
            "error": "",
        }
        parsed = evaluate_sheet.score_evidence_row(evidence, make_args())
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["dimension_1_score"], 0)
        self.assertEqual(parsed["dimension_2_score"], 0)
        self.assertEqual(parsed["level"], "无电商感")

    def test_score_local_download_failed_does_not_invent_scores(self):
        evidence = {
            "row_number": 104,
            "content_id": "3",
            "video_url": "https://www.douyin.com/video/3",
            "frame_paths": [],
            "status": "download_failed",
            "error": "download_failed: blocked",
        }
        parsed = evaluate_sheet.score_evidence_row(evidence, make_args())
        self.assertEqual(parsed["status"], "download_failed")
        self.assertNotIn("dimension_1_score", parsed)

    def test_score_local_text_fallback_scores_when_metadata_exists(self):
        evidence = {
            "row_number": 104,
            "content_id": "3",
            "video_url": "https://www.douyin.com/video/3",
            "source_text_evidence": {
                "title": "好物推荐 早餐饼",
                "description": "一周不重样早餐饼 #粗粮 #早餐饼 #好物推荐",
                "hashtags": ["粗粮", "早餐饼", "好物推荐"],
            },
            "frame_paths": [],
            "status": "download_failed",
            "error": "download_failed: blocked",
        }
        parsed = evaluate_sheet.score_evidence_row(evidence, make_args(text_fallback=True))
        self.assertEqual(parsed["status"], "ok_text_fallback")
        self.assertGreaterEqual(parsed["dimension_1_score"], 80)
        self.assertGreaterEqual(parsed["dimension_2_score"], 60)
        self.assertEqual(parsed["level"], "强电商感")

    def test_score_local_captcha_page_returns_no_clear_result(self):
        evidence = {
            "row_number": 105,
            "content_id": "4",
            "video_url": "https://www.douyin.com/video/4",
            "source_text_evidence": {"title": "验证码中间页"},
            "frame_paths": [],
            "status": "download_failed",
            "error": "download_failed: blocked",
        }
        parsed = evaluate_sheet.score_evidence_row(evidence, make_args(text_fallback=True))
        self.assertEqual(parsed["status"], "no_clear_result")

    def test_score_local_ocr_can_upgrade_dimension_two(self):
        evidence = {
            "row_number": 105,
            "content_id": "4",
            "video_url": "https://www.douyin.com/video/4",
            "sheet_text_evidence": {},
            "source_text_evidence": {
                "title": "智界R7 试驾分享",
                "description": "智界R7 试驾分享 #智界R7 #汽车用品",
                "hashtags": ["智界R7", "汽车用品"],
            },
            "frame_paths": ["/tmp/frame_001.jpg"],
            "status": "evidence_ready",
            "error": "",
        }
        args = make_args(ocr_frames=True)
        with mock.patch.object(evaluate_sheet.shutil, "which", return_value="/opt/homebrew/bin/tesseract"), mock.patch.object(
            evaluate_sheet, "run_tesseract", return_value="智界R7"
        ):
            parsed = evaluate_sheet.score_evidence_row(evidence, args)
        self.assertGreaterEqual(parsed["dimension_1_score"], 80)
        self.assertGreaterEqual(parsed["dimension_2_score"], 80)
        self.assertEqual(parsed["level"], "强电商感")

    def test_score_local_ocr_risk_returns_minus_one(self):
        evidence = {
            "row_number": 106,
            "content_id": "5",
            "video_url": "https://www.douyin.com/video/5",
            "sheet_text_evidence": {},
            "source_text_evidence": {"title": "普通标题"},
            "frame_paths": ["/tmp/frame_001.jpg"],
            "status": "evidence_ready",
            "error": "",
        }
        args = make_args(ocr_frames=True)
        with mock.patch.object(evaluate_sheet.shutil, "which", return_value="/opt/homebrew/bin/tesseract"), mock.patch.object(
            evaluate_sheet, "run_tesseract", return_value="成人视频 博彩"
        ):
            parsed = evaluate_sheet.score_evidence_row(evidence, args)
        self.assertEqual(parsed["status"], "risk_review")
        self.assertEqual(parsed["dimension_1_score"], -1)
        self.assertEqual(parsed["dimension_2_score"], -1)
        self.assertEqual(parsed["level"], "风险待排查")

    def test_score_local_title_risk_word_does_not_trigger_minus_one(self):
        evidence = {
            "row_number": 107,
            "content_id": "6",
            "video_url": "https://www.douyin.com/video/6",
            "sheet_text_evidence": {},
            "source_text_evidence": {
                "title": "成人用品收纳盒好物推荐",
                "description": "收纳盒好物推荐 #收纳 #好物推荐",
                "hashtags": ["收纳", "好物推荐"],
            },
            "frame_paths": ["/tmp/frame_001.jpg"],
            "status": "evidence_ready",
            "error": "",
        }
        args = make_args(ocr_frames=True)
        with mock.patch.object(evaluate_sheet.shutil, "which", return_value="/opt/homebrew/bin/tesseract"), mock.patch.object(
            evaluate_sheet, "run_tesseract", return_value="收纳盒"
        ):
            parsed = evaluate_sheet.score_evidence_row(evidence, args)
        self.assertNotEqual(parsed["status"], "risk_review")
        self.assertNotEqual(parsed["dimension_1_score"], -1)

    def test_score_local_visible_product_weak_text_needs_review(self):
        evidence = {
            "row_number": 108,
            "content_id": "7",
            "video_url": "https://www.douyin.com/video/7",
            "sheet_text_evidence": {},
            "source_text_evidence": {"title": "今日水杯上桌", "description": "日常记录"},
            "frame_paths": ["/tmp/frame_001.jpg"],
            "status": "evidence_ready",
            "error": "",
        }
        parsed = evaluate_sheet.score_evidence_row(evidence, make_args())
        self.assertEqual(parsed["status"], "needs_review")
        self.assertEqual(parsed["dimension_1_score"], "")
        self.assertEqual(parsed["dimension_2_score"], "")
        self.assertGreater(parsed["local_dimension_1_score"], 0)
        self.assertGreater(parsed["local_dimension_2_score"], 0)

    def test_score_local_pure_non_ecommerce_without_product_stays_none(self):
        evidence = {
            "row_number": 109,
            "content_id": "8",
            "video_url": "https://www.douyin.com/video/8",
            "sheet_text_evidence": {},
            "source_text_evidence": {"title": "英语启蒙课堂", "description": "学习方法分享 #教育"},
            "frame_paths": ["/tmp/frame_001.jpg"],
            "status": "evidence_ready",
            "error": "",
        }
        parsed = evaluate_sheet.score_evidence_row(evidence, make_args())
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["dimension_1_score"], 0)
        self.assertEqual(parsed["dimension_2_score"], 0)
        self.assertEqual(parsed["level"], "无电商感")

    def test_score_local_text_fallback_presentation_cap(self):
        evidence = {
            "row_number": 110,
            "content_id": "9",
            "video_url": "https://www.douyin.com/video/9",
            "source_text_evidence": {
                "title": "好物推荐 保温杯开箱",
                "description": "保温杯值得买 #保温杯 #好物推荐",
                "hashtags": ["保温杯", "好物推荐"],
            },
            "frame_paths": [],
            "status": "download_failed",
            "error": "download_failed: blocked",
        }
        parsed = evaluate_sheet.score_evidence_row(evidence, make_args(text_fallback=True))
        self.assertEqual(parsed["status"], "ok_text_fallback")
        self.assertLessEqual(parsed["dimension_2_score"], 70)
        self.assertEqual(parsed["level"], "强电商感")

    def test_score_local_linear_distribution_uses_varied_scores(self):
        rows = [
            {
                "row_number": 111,
                "content_id": "10",
                "video_url": "https://www.douyin.com/video/10",
                "source_text_evidence": {"title": "今日水杯上桌", "description": "水杯家居好物 #水杯 #家居好物", "hashtags": ["水杯", "家居好物"]},
                "frame_paths": ["/tmp/frame_001.jpg"],
                "status": "evidence_ready",
                "error": "",
            },
            {
                "row_number": 112,
                "content_id": "11",
                "video_url": "https://www.douyin.com/video/11",
                "source_text_evidence": {"title": "夏日鞋子搭配", "description": "通勤鞋子 #鞋子 #穿搭", "hashtags": ["鞋子", "穿搭"]},
                "frame_paths": ["/tmp/frame_001.jpg"],
                "status": "evidence_ready",
                "error": "",
            },
            {
                "row_number": 113,
                "content_id": "12",
                "video_url": "https://www.douyin.com/video/12",
                "source_text_evidence": {
                    "title": "好物推荐 冲锋衣上身分享",
                    "description": "这件冲锋衣真的值得买 #冲锋衣 #好物推荐",
                    "hashtags": ["冲锋衣", "好物推荐"],
                    "author": "穿搭好物直播间",
                },
                "frame_paths": ["/tmp/frame_001.jpg"],
                "status": "evidence_ready",
                "error": "",
            },
            {
                "row_number": 114,
                "content_id": "13",
                "video_url": "https://www.douyin.com/video/13",
                "source_text_evidence": {
                    "title": "智界R7 车品测评",
                    "description": "智界R7 车品测评 #智界R7 #汽车用品",
                    "hashtags": ["智界R7", "汽车用品"],
                },
                "frame_paths": ["/tmp/frame_001.jpg"],
                "status": "evidence_ready",
                "error": "",
            },
        ]
        args = make_args()
        scored = [evaluate_sheet.score_evidence_row(row, args) for row in rows]
        score_pairs = {(item["dimension_1_score"], item["dimension_2_score"]) for item in scored}
        all_scores = {score for item in scored for score in (item["dimension_1_score"], item["dimension_2_score"])}
        old_fixed_points = {0, 60, 79, 80, 82}
        self.assertGreaterEqual(len(score_pairs), 4)
        self.assertGreaterEqual(len(all_scores - old_fixed_points), 4)

    def test_score_local_ocr_price_and_cart_signal_can_be_strong(self):
        evidence = {
            "row_number": 115,
            "content_id": "14",
            "video_url": "https://www.douyin.com/video/14",
            "sheet_text_evidence": {},
            "source_text_evidence": {"title": "防晒霜实测", "description": "夏天通勤防晒霜"},
            "frame_paths": ["/tmp/frame_001.jpg"],
            "status": "evidence_ready",
            "error": "",
        }
        args = make_args(ocr_frames=True)
        with mock.patch.object(evaluate_sheet.shutil, "which", return_value="/opt/homebrew/bin/tesseract"), mock.patch.object(
            evaluate_sheet, "run_tesseract", return_value="小黄车 到手价19.9"
        ):
            parsed = evaluate_sheet.score_evidence_row(evidence, args)
        self.assertEqual(parsed["status"], "ok")
        self.assertGreaterEqual(parsed["dimension_1_score"], 80)
        self.assertGreaterEqual(parsed["dimension_2_score"], 80)
        self.assertEqual(parsed["level"], "强电商感")

    def test_score_local_negative_with_strong_signal_needs_review_not_zero(self):
        evidence = {
            "row_number": 116,
            "content_id": "15",
            "video_url": "https://www.douyin.com/video/15",
            "sheet_text_evidence": {},
            "source_text_evidence": {
                "title": "面膜避雷后平替推荐",
                "description": "这款面膜踩雷，但平替精华更值得买 #平替 #推荐",
                "hashtags": ["平替", "推荐"],
            },
            "frame_paths": ["/tmp/frame_001.jpg"],
            "status": "evidence_ready",
            "error": "",
        }
        parsed = evaluate_sheet.score_evidence_row(evidence, make_args())
        self.assertEqual(parsed["status"], "needs_review")
        self.assertIn("negative_and_positive_signals", parsed["review_reason"])
        self.assertNotEqual((parsed["local_dimension_1_score"], parsed["local_dimension_2_score"]), (0, 0))

    def test_score_local_generic_nonecommerce_with_product_is_not_collapsed(self):
        evidence = {
            "row_number": 117,
            "content_id": "16",
            "video_url": "https://www.douyin.com/video/16",
            "sheet_text_evidence": {},
            "source_text_evidence": {
                "title": "母婴教育 奶瓶推荐",
                "description": "新手妈妈自用奶瓶推荐 #母婴好物 #奶瓶",
                "hashtags": ["母婴好物", "奶瓶"],
            },
            "frame_paths": ["/tmp/frame_001.jpg"],
            "status": "evidence_ready",
            "error": "",
        }
        parsed = evaluate_sheet.score_evidence_row(evidence, make_args())
        self.assertEqual(parsed["status"], "ok")
        self.assertGreaterEqual(parsed["dimension_1_score"], 60)
        self.assertGreaterEqual(parsed["dimension_2_score"], 60)

    def test_score_local_no_text_with_frames_generates_review_queue(self):
        evidence_path = Path(tempfile.mkdtemp(prefix="ecom-video-evaluator-evidence-")) / "evidence.jsonl"
        result_path = evidence_path.parent / "results.jsonl"
        queue_path = evidence_path.parent / "review_queue.jsonl"
        evaluate_sheet.write_jsonl(
            evidence_path,
            [
                {
                    "row_number": 118,
                    "content_id": "17",
                    "video_url": "https://www.douyin.com/video/17",
                    "sheet_text_evidence": {},
                    "source_text_evidence": {},
                    "frame_paths": [f"/tmp/frame_{index:03d}.jpg" for index in range(1, 7)],
                    "status": "evidence_ready",
                    "error": "",
                }
            ],
        )
        args = make_args(
            score_local=True,
            evidence_jsonl=str(evidence_path),
            results_jsonl=str(result_path),
            review_queue_jsonl=str(queue_path),
        )
        summary = evaluate_sheet.score_local_evidence(args)
        rows = evaluate_sheet.read_jsonl(result_path)
        queue = evaluate_sheet.read_jsonl(queue_path)
        self.assertEqual(summary["needs_review_rows"], 1)
        self.assertEqual(rows[0]["status"], "needs_review")
        self.assertEqual(rows[0]["dimension_1_score"], "")
        self.assertEqual(rows[0]["dimension_2_score"], "")
        self.assertLessEqual(len(queue[0]["key_frame_paths"]), 4)
        self.assertEqual(queue[0]["row_number"], 118)

    def test_merge_session_results_overrides_needs_review_row(self):
        temp_dir = Path(tempfile.mkdtemp(prefix="ecom-video-evaluator-merge-"))
        results_path = temp_dir / "results.jsonl"
        session_path = temp_dir / "session.jsonl"
        evaluate_sheet.write_jsonl(
            results_path,
            [
                {
                    "row_number": 119,
                    "content_id": "18",
                    "video_url": "https://www.douyin.com/video/18",
                    "status": "needs_review",
                    "analysis": "待复核",
                    "evidence_summary": "有抽帧无文本",
                    "dimension_1_score": "",
                    "dimension_2_score": "",
                    "level": "",
                }
            ],
        )
        evaluate_sheet.write_jsonl(
            session_path,
            [
                {
                    "row_number": 119,
                    "analysis": "会话查看关键帧后确认商品展示。",
                    "dimension_1_score": 72,
                    "dimension_2_score": 68,
                    "level": "弱电商感",
                    "evidence_summary": "关键帧显示商品主体。",
                    "source": "unit-test-session",
                }
            ],
        )
        summary = evaluate_sheet.merge_session_results(
            make_args(results_jsonl=str(results_path), merge_session_results=str(session_path))
        )
        merged = evaluate_sheet.read_jsonl(results_path)
        normalized = evaluate_sheet.load_scored_results(results_path)
        self.assertEqual(summary["merged_rows"], 1)
        self.assertEqual(merged[0]["status"], "ok")
        self.assertEqual(merged[0]["dimension_1_score"], 72)
        self.assertEqual(evaluate_sheet.row_result_values(normalized[0])[:4], ["弱电商感", 72, 68, "弱电商感"])

    def test_uniform_sample_times_cover_full_duration(self):
        times = evaluate_sheet.uniform_sample_times(80.0, 8)
        self.assertEqual(len(times), 8)
        self.assertGreater(times[0], 0)
        self.assertGreater(times[-1], 70)


if __name__ == "__main__":
    unittest.main()
