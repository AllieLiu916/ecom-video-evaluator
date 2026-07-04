#!/usr/bin/env python3
"""Prepare and write ecommerce perception evaluations for Feishu Sheet videos.

This script deliberately does not call any paid or external model API. It prepares
bounded visual evidence for Claude Code/Codex to score in-session, then writes a
local JSONL result file back to Feishu after explicit user confirmation.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


RESULT_HEADERS = [
    "电商感评估-AI评估结论",
    "内容主旨与商品关联度",
    "商品信息呈现效果",
    "电商感层级",
    "分析过程",
    "证据摘要",
    "评估状态",
    "错误信息",
    "评估模型",
    "更新时间",
]

VIDEO_URL_HEADERS = [
    "content_url",
    "video_url",
    "video",
    "url",
    "链接",
    "视频链接",
    "视频地址",
]

CONTENT_ID_HEADERS = [
    "content_id",
    "aweme_id",
    "item_id",
    "视频id",
    "视频ID",
]

TEXT_HEADER_HINTS = [
    "title",
    "caption",
    "desc",
    "description",
    "hashtag",
    "tag",
    "标题",
    "文案",
    "描述",
    "话题",
    "标签",
    "字幕",
    "口播",
]

DEFAULT_URL_TEMPLATE = "https://www.douyin.com/video/{content_id}"
DEFAULT_EVALUATOR_SOURCE = "claude-code-or-codex-session"
EVIDENCE_POLICY = "frames_primary_text_secondary"
LOCAL_SCORER_SOURCE = "ecom-video-evaluator-local-heuristic-no-api"
LABEL_STRONG = "强电商感"
LABEL_WEAK = "弱电商感"
LABEL_NONE = "无电商感"
LABEL_RISK = "风险待排查"

AUTHOR_STORE_TOKENS = {
    "直播间", "旗舰店", "专卖店", "专营店", "官方", "严选", "优选", "甄选", "小店", "商行", "商贸", "工厂店", "店",
}

DOUYIN_ECOM_KEYWORDS = {
    "小黄车", "购物车", "橱窗", "商品橱窗", "挂车", "挂小黄车", "上链接", "商品链接", "链接在评论区", "点击左下角",
    "抖音商城", "抖音小店", "小店", "进直播间", "直播间同款", "同款", "到手价", "券后", "优惠券", "领券", "秒杀",
    "限时", "包邮", "拍一发", "买一送一", "尾款", "预售", "补货", "返场", "福利价", "宠粉", "清仓", "工厂价", "源头",
}

PRICE_PATTERNS = (
    r"[¥￥]\s*\d+(?:\.\d+)?",
    r"\d+(?:\.\d+)?\s*元",
    r"券后\s*\d+(?:\.\d+)?",
    r"到手\s*\d+(?:\.\d+)?",
    r"第二件半价",
    r"(?<!\d)(?:9\.9|19\.9|29\.9|39\.9|49\.9|59\.9|69\.9|99\.9)(?!\d)",
)

PRODUCT_KEYWORDS = {
    "好物", "商品", "开箱", "测评", "试色", "试吃", "试用", "推荐", "种草", "安利", "平替", "入手", "自用",
    "穿搭", "上身", "显瘦", "外套", "裤子", "牛仔裤", "裙子", "汉服", "旗袍", "鞋", "鞋子", "靴", "包",
    "包包", "耳环", "项链", "首饰", "手表", "假发", "刘海", "口红", "粉底", "香水", "精华", "面膜", "洗发",
    "护发", "洗衣液", "收纳", "家居", "家具", "厨具", "锅", "杯子", "水杯", "雨伞", "床垫", "枕头", "零食",
    "米线", "咖啡", "饮料", "饵料", "渔具", "钓椅", "鱼竿", "车品", "汽车用品", "密封胶条", "胶条", "喷雾器",
    "充电器", "耳机", "手机壳", "手机膜", "支架", "相机", "镜头", "打印机", "玩具", "宠物零食", "狗粮", "猫粮",
    "母婴", "辅食", "奶瓶", "纸尿裤", "尿不湿", "湿巾", "婴儿车", "安全座椅", "3C", "数码", "平板", "电脑",
    "键盘", "鼠标", "小家电", "电饭煲", "空气炸锅", "破壁机", "吹风机", "露营", "帐篷", "冲锋衣", "户外",
    "内衣", "家居服", "睡衣", "清洁", "日化", "洗衣凝珠", "洗洁精", "防晒", "防晒霜", "香薰", "滋补", "保健",
    "维生素", "钙片", "益生菌",
}

STRONG_INTENT_KEYWORDS = {
    "推荐", "种草", "安利", "好物", "开箱", "测评", "分享", "试用", "试吃", "试色", "平替", "入手", "自用",
    "购物清单", "值得买", "回购", "上车", "必买", "神器", "合集", "清单",
}

WEAK_SIGNAL_KEYWORDS = {
    "穿搭", "ootd", "妆容", "美甲", "家居", "家居好物", "夏日穿搭", "百搭", "懒人好物", "提升幸福感好物",
    "汉服", "旗袍", "鞋子", "包包", "首饰", "钓鱼装备", "汽车用品", "速食", "零食", "好物推荐", "母婴好物",
    "成分党", "空瓶", "爱用物", "自用分享", "通勤", "露营装备", "收纳好物", "厨房好物", "数码好物",
}

NEGATIVE_KEYWORDS = {
    "避雷", "拔草", "吐槽", "劝退", "别买", "不推荐", "退货", "翻车", "踩雷", "差评",
}

NON_ECOMMERCE_KEYWORDS = {
    "英语", "启蒙", "数学", "课堂", "教育", "新闻", "舞蹈", "剧情", "短剧", "电影", "电视剧", "综艺", "风景",
    "旅行攻略", "社会热点", "理念分享", "情感语录", "剪辑模板", "影视剪辑", "直播切片", "游戏解说", "明星八卦",
}

NON_ECOMMERCE_INVENTORY_KEYWORDS = {
    "app下载", "下载", "酒店", "民宿", "景点", "门票", "课程", "培训", "到店", "探店", "团购", "线下", "服务", "装修服务",
}

RISK_OCR_KEYWORDS = {
    "低俗", "色情", "裸露", "裸聊", "约炮", "援交", "成人视频", "成人影片", "黄色视频", "福利视频", "三级片",
    "赌博", "博彩", "赌场", "赌球", "下注", "现金网", "老虎机",
    "毒品", "大麻", "冰毒", "摇头丸", "K粉", "违禁药", "迷药",
    "枪支", "仿真枪", "管制刀具", "开刃", "电击器",
    "假证", "代开发票", "黑产",
}

PRODUCT_SUFFIXES = (
    "衣", "裤", "裙", "鞋", "靴", "包", "帽", "袜", "假发", "口红", "面膜", "精华", "香水", "耳机", "手机", "支架",
    "壳", "膜", "相机", "镜头", "模型", "玩具", "手办", "摆件", "杯", "锅", "碗", "桌", "椅", "床", "枕", "垫",
    "灯", "伞", "车品", "胶条", "饵料", "鱼竿", "钓椅", "喷雾器", "零食", "米线", "饼", "卷饼", "咖啡", "饮料",
)


class PipelineError(Exception):
    """Expected pipeline failure that should be shown as a readable message."""


@dataclass
class ColumnPlan:
    headers: List[str]
    video_url_index: Optional[int]
    content_id_index: Optional[int]
    text_indexes: List[int]
    result_start_index: int
    result_headers: List[str]


@dataclass
class RowItem:
    row_number: int
    row: List[Any]
    content_id: str
    video_url: str
    text_evidence: Dict[str, str]


class SheetClient:
    def read_values(self, cell_range: str) -> List[List[Any]]:
        raise NotImplementedError

    def write_values(self, start_cell: str, values: List[List[Any]]) -> None:
        raise NotImplementedError


class LarkSheetClient(SheetClient):
    def __init__(self, url: str, sheet_id: str, spreadsheet_token: str = "") -> None:
        self.url = url
        self.sheet_id = sheet_id
        self.spreadsheet_token = spreadsheet_token
        if not self.spreadsheet_token and self.url and "/wiki/" in self.url:
            self.spreadsheet_token = resolve_wiki_sheet_token(self.url)

    def read_values(self, cell_range: str) -> List[List[Any]]:
        cmd = ["lark-cli", "sheets", "+read", "--sheet-id", self.sheet_id, "--range", cell_range]
        if self.spreadsheet_token:
            cmd.extend(["--spreadsheet-token", self.spreadsheet_token])
        elif self.url:
            cmd.extend(["--url", self.url])
        else:
            raise PipelineError("Either --url or --spreadsheet-token is required.")
        payload = run_json_command(cmd)
        data = payload.get("data", payload)
        value_range = data.get("valueRange") or data.get("value_range") or {}
        return value_range.get("values") or data.get("values") or []

    def write_values(self, start_cell: str, values: List[List[Any]]) -> None:
        write_range = expand_range(start_cell, values)
        cmd = [
            "lark-cli",
            "sheets",
            "+write",
            "--sheet-id",
            self.sheet_id,
            "--range",
            write_range,
            "--values",
            json.dumps(values, ensure_ascii=False),
        ]
        if self.spreadsheet_token:
            cmd.extend(["--spreadsheet-token", self.spreadsheet_token])
        elif self.url:
            cmd.extend(["--url", self.url])
        else:
            raise PipelineError("Either --url or --spreadsheet-token is required.")
        run_json_command(cmd)


class LocalJsonSheetClient(SheetClient):
    def __init__(self, input_json: str, output_json: str = "") -> None:
        payload = json.loads(Path(input_json).read_text(encoding="utf-8"))
        self.values = payload["values"]
        self.output_json = output_json
        self.writes: List[Dict[str, Any]] = []

    def read_values(self, cell_range: str) -> List[List[Any]]:
        return self.values

    def write_values(self, start_cell: str, values: List[List[Any]]) -> None:
        self.writes.append({"range": start_cell, "values": values})
        if self.output_json:
            Path(self.output_json).write_text(
                json.dumps({"writes": self.writes}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )


def run_json_command(cmd: Sequence[str]) -> Dict[str, Any]:
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    raw = proc.stdout.strip() or proc.stderr.strip()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PipelineError(f"Command did not return JSON: {' '.join(cmd[:3])}") from exc
    if proc.returncode != 0 or payload.get("ok") is False:
        message = payload.get("error", {}).get("message") or payload.get("msg") or raw[:300]
        raise PipelineError(f"lark-cli failed: {message}")
    return payload


def resolve_wiki_sheet_token(url: str) -> str:
    match = re.search(r"/wiki/([^/?#]+)", url)
    if not match:
        return ""
    payload = run_json_command(
        ["lark-cli", "wiki", "spaces", "get_node", "--params", json.dumps({"token": match.group(1)})]
    )
    node = payload.get("data", {}).get("node", {})
    if node.get("obj_type") != "sheet":
        raise PipelineError(f"Wiki node is not a sheet: {node.get('obj_type')}")
    return str(node.get("obj_token") or "")


def normalize_header(value: Any) -> str:
    return str(value or "").strip()


def header_key(value: Any) -> str:
    return normalize_header(value).lower().replace(" ", "").replace("_", "")


def find_header(headers: Sequence[Any], candidates: Sequence[str]) -> Optional[int]:
    candidate_keys = {header_key(item) for item in candidates}
    for index, value in enumerate(headers):
        if header_key(value) in candidate_keys:
            return index
    return None


def detect_text_indexes(headers: Sequence[Any]) -> List[int]:
    result = []
    for index, value in enumerate(headers):
        normalized = normalize_header(value)
        lowered = normalized.lower()
        if normalized and any(hint.lower() in lowered or hint in normalized for hint in TEXT_HEADER_HINTS):
            result.append(index)
    return result


def last_non_empty_header_index(headers: Sequence[Any]) -> int:
    for index in range(len(headers) - 1, -1, -1):
        if normalize_header(headers[index]):
            return index
    return -1


def plan_columns(values: List[List[Any]]) -> ColumnPlan:
    if not values:
        raise PipelineError("Sheet has no rows.")
    headers = list(values[0])
    existing_result = find_header(headers, [RESULT_HEADERS[0]])
    result_start = existing_result if existing_result is not None else last_non_empty_header_index(headers) + 1
    return ColumnPlan(
        headers=headers,
        video_url_index=find_header(headers, VIDEO_URL_HEADERS),
        content_id_index=find_header(headers, CONTENT_ID_HEADERS),
        text_indexes=detect_text_indexes(headers),
        result_start_index=result_start,
        result_headers=RESULT_HEADERS[:],
    )


def extract_url_from_formula(value: str) -> str:
    if not value:
        return ""
    stripped = value.strip()
    if stripped.startswith("http://") or stripped.startswith("https://"):
        return stripped
    match = re.search(r'https?://[^")]+', stripped)
    if match and "&" not in stripped[match.start() : match.end() + 3]:
        return match.group(0)
    return ""


def value_at(row: Sequence[Any], index: Optional[int]) -> str:
    if index is None or index >= len(row):
        return ""
    return str(row[index] or "").strip()


def build_video_url(row: Sequence[Any], plan: ColumnPlan, template: str = DEFAULT_URL_TEMPLATE) -> Tuple[str, str]:
    content_id = value_at(row, plan.content_id_index)
    direct_url = extract_url_from_formula(value_at(row, plan.video_url_index))
    if direct_url:
        return direct_url, content_id
    if content_id:
        return template.format(content_id=content_id), content_id
    return "", ""


def collect_text_evidence(row: Sequence[Any], plan: ColumnPlan) -> Dict[str, str]:
    evidence: Dict[str, str] = {}
    for index in plan.text_indexes:
        if index < len(row):
            value = str(row[index] or "").strip()
            if value:
                evidence[normalize_header(plan.headers[index])] = value
    return evidence


def prepare_rows(
    values: List[List[Any]],
    plan: ColumnPlan,
    limit: Optional[int] = None,
    start_row: int = 2,
    end_row: Optional[int] = None,
) -> List[RowItem]:
    rows: List[RowItem] = []
    for row_number, row in enumerate(values[1:], start=2):
        if row_number < start_row:
            continue
        if end_row is not None and row_number > end_row:
            break
        if not any(str(cell or "").strip() for cell in row):
            continue
        video_url, content_id = build_video_url(row, plan)
        rows.append(
            RowItem(
                row_number=row_number,
                row=list(row),
                content_id=content_id,
                video_url=video_url,
                text_evidence=collect_text_evidence(row, plan),
            )
        )
        if limit is not None and len(rows) >= limit:
            break
    return rows


def col_to_a1(index: int) -> str:
    index += 1
    letters = ""
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def cell_name(row_number: int, col_index: int) -> str:
    return f"{col_to_a1(col_index)}{row_number}"


def a1_to_col_index(letters: str) -> int:
    index = 0
    for char in letters.upper():
        if not ("A" <= char <= "Z"):
            raise PipelineError(f"Invalid column in A1 cell: {letters}")
        index = index * 26 + (ord(char) - 64)
    return index - 1


def parse_cell(cell: str) -> Tuple[int, int]:
    match = re.fullmatch(r"([A-Za-z]+)([0-9]+)", cell)
    if not match:
        raise PipelineError(f"Invalid A1 cell: {cell}")
    return int(match.group(2)), a1_to_col_index(match.group(1))


def expand_range(start_cell: str, values: List[List[Any]]) -> str:
    if not values:
        return start_cell
    row_number, col_index = parse_cell(start_cell)
    row_count = len(values)
    col_count = max((len(row) for row in values), default=1)
    end_cell = cell_name(row_number + row_count - 1, col_index + col_count - 1)
    return f"{start_cell}:{end_cell}"


def score_to_band(score: int) -> int:
    if score == -1:
        return -1
    if not 0 <= score <= 100:
        raise PipelineError("Score must be -1 or an integer from 0 to 100.")
    if score >= 80:
        return 2
    if score >= 60:
        return 1
    return 0


def compute_final_level(score_1: int, score_2: int) -> str:
    band_1 = score_to_band(score_1)
    band_2 = score_to_band(score_2)
    if band_1 == -1 or band_2 == -1:
        return LABEL_RISK
    if band_1 == 2 or band_2 == 2:
        return LABEL_STRONG
    if band_1 == 1 and band_2 == 1:
        return LABEL_WEAK
    return LABEL_NONE


def normalize_legacy_dimension_scores(score_1: int, score_2: int) -> Tuple[int, int]:
    if score_1 == -1 or score_2 == -1:
        return -1, -1
    if score_1 in (0, 1, 2) and score_2 in (0, 1, 2):
        legacy_map = {0: 0, 1: 60, 2: 80}
        return legacy_map[score_1], legacy_map[score_2]
    score_to_band(score_1)
    score_to_band(score_2)
    return score_1, score_2


def strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def parse_scoring_output(text: str) -> Dict[str, Any]:
    stripped = strip_code_fence(text)
    if stripped == "无明确评分结果":
        return {
            "status": "no_clear_result",
            "analysis": "当前会话返回无明确评分结果。",
            "evidence_summary": "输入信息不足，无法判断。",
            "dimension_1_score": "",
            "dimension_2_score": "",
            "level": "",
        }
    if not stripped.startswith("{"):
        match = re.search(r"\{.*\}", stripped, flags=re.S)
        if not match:
            raise PipelineError("Scoring output is not JSON.")
        stripped = match.group(0)
    return normalize_scored_result(json.loads(stripped))


parse_model_output = parse_scoring_output


def normalize_scored_result(payload: Dict[str, Any]) -> Dict[str, Any]:
    if payload.get("no_clear_result") is True:
        return {
            "status": "no_clear_result",
            "analysis": str(payload.get("analysis") or "输入信息不足，无法判断。"),
            "evidence_summary": str(payload.get("evidence_summary") or "无明确证据。"),
            "dimension_1_score": "",
            "dimension_2_score": "",
            "level": "",
            "error": str(payload.get("error") or ""),
            "model": str(payload.get("model") or payload.get("source") or DEFAULT_EVALUATOR_SOURCE),
        }

    status = str(payload.get("status") or "ok")
    if status == "needs_review":
        return {
            "status": "needs_review",
            "analysis": str(payload.get("analysis") or ""),
            "evidence_summary": str(payload.get("evidence_summary") or ""),
            "dimension_1_score": "",
            "dimension_2_score": "",
            "level": "",
            "error": str(payload.get("error") or payload.get("review_reason") or ""),
            "model": str(payload.get("model") or payload.get("source") or DEFAULT_EVALUATOR_SOURCE),
            "review_reason": str(payload.get("review_reason") or payload.get("error") or ""),
            "local_dimension_1_score": payload.get("local_dimension_1_score", ""),
            "local_dimension_2_score": payload.get("local_dimension_2_score", ""),
            "local_level": str(payload.get("local_level") or ""),
        }
    if status != "ok" and not any(
        key in payload for key in ("dimension_1_score", "内容主旨与商品关联度", "dimension_2_score", "商品信息呈现效果")
    ):
        return {
            "status": status,
            "analysis": str(payload.get("analysis") or ""),
            "evidence_summary": str(payload.get("evidence_summary") or ""),
            "dimension_1_score": "",
            "dimension_2_score": "",
            "level": "",
            "error": str(payload.get("error") or ""),
            "model": str(payload.get("model") or payload.get("source") or DEFAULT_EVALUATOR_SOURCE),
        }

    score_1 = int(payload.get("dimension_1_score", payload.get("内容主旨与商品关联度")))
    score_2 = int(payload.get("dimension_2_score", payload.get("商品信息呈现效果")))
    score_1, score_2 = normalize_legacy_dimension_scores(score_1, score_2)
    level = compute_final_level(score_1, score_2)
    normalized_status = "risk_review" if level == LABEL_RISK else status if status in {"ok", "ok_text_fallback"} else "ok"
    return {
        "status": normalized_status,
        "analysis": str(payload.get("analysis") or payload.get("分析过程") or ""),
        "evidence_summary": str(payload.get("evidence_summary") or payload.get("证据摘要") or ""),
        "dimension_1_score": score_1,
        "dimension_2_score": score_2,
        "level": level,
        "error": str(payload.get("error") or ""),
        "model": str(payload.get("model") or payload.get("source") or DEFAULT_EVALUATOR_SOURCE),
    }


def row_result_values(result: Dict[str, Any]) -> List[Any]:
    level = result.get("level", "")
    return [
        level,
        result.get("dimension_1_score", ""),
        result.get("dimension_2_score", ""),
        level,
        result.get("analysis", ""),
        result.get("evidence_summary", ""),
        result.get("status", ""),
        result.get("error", ""),
        result.get("model", ""),
        result.get("updated_at", ""),
    ]


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def safe_error(message: str) -> str:
    clean = re.sub(r"(/[^\s]+)+", "[local_path]", message)
    return clean[:500]


def clean_text(value: Any, max_length: int = 1000) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:max_length]


def clean_tags(value: Any) -> List[str]:
    if not value:
        return []
    if isinstance(value, str):
        raw_items = re.split(r"[,#，\s]+", value)
    elif isinstance(value, (list, tuple, set)):
        raw_items = [str(item or "") for item in value]
    else:
        raw_items = [str(value)]
    tags = []
    seen = set()
    for item in raw_items:
        tag = clean_text(item, 80).lstrip("#")
        if tag and tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tags


def empty_metadata_result(status: str = "metadata_skipped", error: str = "") -> Dict[str, Any]:
    return {
        "source_text_evidence": {},
        "metadata_status": status,
        "metadata_error": safe_error(error),
    }


def extract_source_text(metadata: Dict[str, Any]) -> Dict[str, Any]:
    source_text: Dict[str, Any] = {}
    title = clean_text(metadata.get("title"))
    description = clean_text(metadata.get("description") or metadata.get("fulltitle"))
    hashtags = clean_tags(metadata.get("tags") or metadata.get("hashtags"))
    author = clean_text(metadata.get("uploader") or metadata.get("channel") or metadata.get("creator"), 200)
    if title:
        source_text["title"] = title
    if description:
        source_text["description"] = description
    if hashtags:
        source_text["hashtags"] = hashtags
    if author:
        source_text["author"] = author
    return source_text


def extract_douyin_content_id(url: str) -> str:
    for pattern in (
        r"(?:/video/|/share/video/)([0-9]{8,})",
        r"[?&](?:aweme_id|item_ids?)=([0-9]{8,})",
    ):
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return ""


def parse_html_attributes(raw_attrs: str) -> Dict[str, str]:
    attrs = {}
    for match in re.finditer(r'([\w:-]+)\s*=\s*([\"\'])(.*?)\2', raw_attrs, flags=re.S):
        attrs[match.group(1).lower()] = html.unescape(match.group(3).strip())
    return attrs


def html_meta_content(page: str, key: str) -> str:
    key = key.lower()
    for match in re.finditer(r"<meta\b([^>]*)>", page, flags=re.I | re.S):
        attrs = parse_html_attributes(match.group(1))
        if attrs.get("name", "").lower() == key or attrs.get("property", "").lower() == key:
            return clean_text(attrs.get("content"))
    return ""


def html_title(page: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", page, flags=re.I | re.S)
    if not match:
        return ""
    return clean_text(html.unescape(match.group(1)))


def normalize_douyin_title(title: str) -> str:
    return re.sub(r"\s*-\s*抖音\s*$", "", clean_text(title)).strip()


def split_douyin_description(raw_description: str) -> Tuple[str, str]:
    raw_description = clean_text(raw_description)
    match = re.search(r"\s-\s(?P<author>.+?)于[0-9]{8}发布在抖音", raw_description)
    if not match:
        return raw_description, ""
    return raw_description[: match.start()].strip(), clean_text(match.group("author"), 200)


def hashtags_from_description(description: str) -> List[str]:
    return clean_tags(re.findall(r"#([^#\s，,。；;！!？?]+)", description))


def parse_douyin_share_html(page: str) -> Dict[str, Any]:
    raw_description = html_meta_content(page, "description")
    title = normalize_douyin_title(html_title(page) or html_meta_content(page, "og:title"))
    description, author = split_douyin_description(raw_description)
    hashtags = hashtags_from_description(description)
    payload: Dict[str, Any] = {}
    if title:
        payload["title"] = title
    if description:
        payload["description"] = description
    if hashtags:
        payload["hashtags"] = hashtags
    if author:
        payload["author"] = author
    return payload


def is_challenge_placeholder(source_text: Dict[str, Any]) -> bool:
    title = clean_text(source_text.get("title"), 100)
    description = clean_text(source_text.get("description"), 200)
    joined = f"{title} {description}".lower()
    markers = ("验证码中间页", "please wait", "waf_js", "challenge", "captcha")
    return any(marker.lower() in joined for marker in markers)


def fetch_url_text(url: str, timeout: int) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": "https://www.douyin.com/",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(500000).decode("utf-8", "ignore")


def fetch_douyin_share_metadata(url: str, timeout: int) -> Dict[str, Any]:
    content_id = extract_douyin_content_id(url)
    if not content_id:
        return empty_metadata_result()
    last_error = ""
    candidates = [
        f"https://www.iesdouyin.com/share/video/{content_id}/",
        f"https://m.douyin.com/share/video/{content_id}/",
        f"https://www.douyin.com/share/video/{content_id}/?mid=0",
    ]
    for candidate in candidates:
        try:
            source_text = parse_douyin_share_html(fetch_url_text(candidate, timeout))
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            last_error = f"douyin_share_fetch_failed: {exc}"
            continue
        if is_challenge_placeholder(source_text):
            last_error = "douyin_share_parse_failed: challenge placeholder"
            continue
        if source_text.get("description") or source_text.get("title"):
            return {
                "source_text_evidence": source_text,
                "metadata_status": "metadata_ready",
                "metadata_error": "",
            }
        last_error = "douyin_share_parse_failed: missing description/title"
    return empty_metadata_result("metadata_failed", last_error)


def fetch_source_metadata(url: str, args: argparse.Namespace) -> Dict[str, Any]:
    if not getattr(args, "fetch_metadata", False):
        return empty_metadata_result()
    if not url:
        return empty_metadata_result()

    attempts = max(1, int(getattr(args, "metadata_retries", 0)) + 1)
    timeout = max(1, int(getattr(args, "metadata_timeout", 20)))
    douyin_result = fetch_douyin_share_metadata(url, timeout)
    if douyin_result["metadata_status"] == "metadata_ready":
        return douyin_result

    if shutil.which("yt-dlp") is None:
        return (
            douyin_result
            if douyin_result["metadata_status"] == "metadata_failed"
            else empty_metadata_result("metadata_failed", "yt-dlp not found")
        )

    last_error = ""
    for _ in range(attempts):
        cmd = [
            "yt-dlp",
            "--dump-single-json",
            "--skip-download",
            "--no-warnings",
            "--socket-timeout",
            str(timeout),
        ]
        if getattr(args, "browser_cookies", ""):
            cmd.extend(["--cookies-from-browser", str(args.browser_cookies)])
        cmd.append(url)
        try:
            proc = subprocess.run(cmd, text=True, capture_output=True, check=False, timeout=timeout + 5)
        except subprocess.TimeoutExpired as exc:
            last_error = f"metadata_timeout: {exc}"
            continue
        if proc.returncode == 0:
            try:
                metadata = json.loads(proc.stdout)
            except json.JSONDecodeError as exc:
                last_error = f"metadata_invalid_json: {exc}"
                continue
            return {
                "source_text_evidence": extract_source_text(metadata),
                "metadata_status": "metadata_ready",
                "metadata_error": "",
            }
        last_error = proc.stderr.strip() or proc.stdout.strip() or f"yt-dlp exited {proc.returncode}"
    if douyin_result["metadata_status"] == "metadata_failed":
        last_error = f"{last_error}; {douyin_result['metadata_error']}" if last_error else douyin_result["metadata_error"]
    return empty_metadata_result("metadata_failed", last_error)


def write_jsonl(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def flatten_text_evidence(payload: Dict[str, Any]) -> str:
    chunks: List[str] = []
    for key in ("sheet_text_evidence", "source_text_evidence", "text_evidence"):
        value = payload.get(key) or {}
        if isinstance(value, dict):
            for inner in value.values():
                if isinstance(inner, list):
                    chunks.extend(clean_text(item, 200) for item in inner if clean_text(item, 200))
                else:
                    text = clean_text(inner, 500)
                    if text:
                        chunks.append(text)
        elif value:
            chunks.append(clean_text(value, 500))
    return " ".join(chunk for chunk in chunks if chunk)


def find_keyword_hits(text: str, keywords: Sequence[str]) -> List[str]:
    text = text.lower()
    hits = []
    for keyword in keywords:
        if keyword.lower() in text and keyword not in hits:
            hits.append(keyword)
    return hits


def find_regex_hits(text: str, patterns: Sequence[str]) -> List[str]:
    hits = []
    for pattern in patterns:
        for match in re.findall(pattern, text, flags=re.I):
            value = match if isinstance(match, str) else "".join(match)
            value = clean_text(value, 80)
            if value and value not in hits:
                hits.append(value)
    return hits


def find_douyin_ecom_hits(text: str) -> List[str]:
    return find_keyword_hits(text, DOUYIN_ECOM_KEYWORDS)


def find_price_hits(text: str) -> List[str]:
    return find_regex_hits(text, PRICE_PATTERNS)


def count_evidence_signals(*groups: Sequence[Any]) -> int:
    return sum(1 for group in groups if group)


def detect_brand_or_model(text: str) -> List[str]:
    patterns = [
        r"\b[A-Za-z]{1,8}\d{1,4}[A-Za-z0-9+-]{0,8}\b",
        r"[一-龥A-Za-z]{1,12}(?:Pro|Max|Plus|Ultra|SE|mini|R7|R9|X5|X7|S9|M9)\b",
        r"[0-9]{2,4}(?:ml|L|kg|寸|w)\b",
    ]
    hits = []
    for pattern in patterns:
        for match in re.findall(pattern, text):
            token = clean_text(match, 40)
            if len(token) >= 2 and token not in hits:
                hits.append(token)
    return hits[:6]


def pick_hashtags(payload: Dict[str, Any]) -> List[str]:
    tags = []
    for key in ("hashtags", "话题", "标签"):
        value = payload.get(key)
        if isinstance(value, list):
            tags.extend(clean_tags(value))
        elif value:
            tags.extend(clean_tags(value))
    deduped = []
    seen = set()
    for tag in tags:
        if tag not in seen:
            seen.add(tag)
            deduped.append(tag)
    return deduped


def infer_productish_tokens(text: str, hashtags: Sequence[str]) -> List[str]:
    tokens = list(hashtags)
    tokens.extend(re.findall(r"[A-Za-z0-9一-龥]{2,20}", text))
    hits = []
    for token in tokens:
        cleaned = clean_text(token, 40).lstrip("#")
        if not cleaned:
            continue
        if any(cleaned.endswith(suffix) or suffix in cleaned for suffix in PRODUCT_SUFFIXES):
            if cleaned not in hits:
                hits.append(cleaned)
    return hits[:8]


def run_tesseract(frame_path: Path, lang: str) -> str:
    proc = subprocess.run(
        ["tesseract", str(frame_path), "stdout", "-l", lang, "--psm", "6"],
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return ""
    return clean_text(proc.stdout, 800)


def extract_frame_text(frame_paths: Sequence[str], args: argparse.Namespace) -> List[str]:
    if not getattr(args, "ocr_frames", False):
        return []
    if shutil.which("tesseract") is None:
        return []
    lang = str(getattr(args, "ocr_lang", "chi_sim+eng") or "chi_sim+eng")
    max_frames = max(1, int(getattr(args, "ocr_max_frames", 3)))
    texts = []
    for raw_path in list(frame_paths)[:max_frames]:
        text = run_tesseract(Path(raw_path), lang)
        if not text and "+" in lang:
            text = run_tesseract(Path(raw_path), lang.split("+")[-1])
        if text:
            texts.append(text)
    return texts


def local_no_clear_result(row: Dict[str, Any], status: str, analysis: str, evidence_summary: str, error: str = "") -> Dict[str, Any]:
    return {
        "row_number": int(row["row_number"]),
        "content_id": str(row.get("content_id") or ""),
        "video_url": str(row.get("video_url") or ""),
        "updated_at": now_iso(),
        "model": LOCAL_SCORER_SOURCE,
        "status": status,
        "analysis": analysis,
        "evidence_summary": evidence_summary,
        "error": safe_error(error),
    }


def clamp_score(score: int, maximum: int = 100) -> int:
    return max(0, min(maximum, int(score)))


def risk_review_result(row: Dict[str, Any], risk_hits: Sequence[str]) -> Dict[str, Any]:
    evidence = ", ".join(list(risk_hits)[:4])
    return {
        "row_number": int(row["row_number"]),
        "content_id": str(row.get("content_id") or ""),
        "video_url": str(row.get("video_url") or ""),
        "updated_at": now_iso(),
        "model": LOCAL_SCORER_SOURCE,
        "status": "risk_review",
        "analysis": f"抽帧 OCR 命中风险排查信号：{evidence}。按风险前置规则，本条不进入正常电商感评分。",
        "evidence_summary": f"OCR风险信号：{evidence}。",
        "dimension_1_score": -1,
        "dimension_2_score": -1,
        "level": LABEL_RISK,
        "error": "",
    }


def needs_review_result(
    row: Dict[str, Any],
    reason: str,
    analysis: str,
    evidence_summary: str,
    local_score_1: Any = "",
    local_score_2: Any = "",
    local_level: str = "",
) -> Dict[str, Any]:
    return {
        "row_number": int(row["row_number"]),
        "content_id": str(row.get("content_id") or ""),
        "video_url": str(row.get("video_url") or ""),
        "updated_at": now_iso(),
        "model": LOCAL_SCORER_SOURCE,
        "status": "needs_review",
        "analysis": analysis,
        "evidence_summary": evidence_summary,
        "dimension_1_score": "",
        "dimension_2_score": "",
        "level": "",
        "error": f"review_reason: {reason}",
        "review_reason": reason,
        "local_dimension_1_score": local_score_1,
        "local_dimension_2_score": local_score_2,
        "local_level": local_level,
    }


def infer_text_scores(
    row: Dict[str, Any],
    combined_text: str,
    hashtags: List[str],
    ocr_texts: List[str],
    has_frames: bool,
    allow_text_fallback: bool,
) -> Optional[Dict[str, Any]]:
    source_text = row.get("source_text_evidence") or {}
    sheet_text = row.get("sheet_text_evidence") or {}
    lowered = combined_text.lower()

    negative_hits = find_keyword_hits(lowered, NEGATIVE_KEYWORDS)
    product_hits = find_keyword_hits(lowered, PRODUCT_KEYWORDS)
    strong_hits = find_keyword_hits(lowered, STRONG_INTENT_KEYWORDS)
    if "不推荐" in lowered and "推荐" in strong_hits:
        strong_hits.remove("推荐")
    if "不值得买" in lowered and "值得买" in strong_hits:
        strong_hits.remove("值得买")
    weak_hits = find_keyword_hits(lowered, WEAK_SIGNAL_KEYWORDS)
    nonecom_hits = find_keyword_hits(lowered, NON_ECOMMERCE_KEYWORDS)
    nonecom_inventory_hits = find_keyword_hits(lowered, NON_ECOMMERCE_INVENTORY_KEYWORDS)
    brand_hits = detect_brand_or_model(combined_text)
    author = clean_text(source_text.get("author"), 100)
    title = clean_text(source_text.get("title"), 200)
    description = clean_text(source_text.get("description"), 300)
    suffix_source_text = " ".join(part for part in [title, description, " ".join(hashtags)] if part)
    suffix_product_hits = infer_productish_tokens(" ".join(part for part in [suffix_source_text, combined_text] if part), hashtags)
    for token in suffix_product_hits:
        if token not in product_hits:
            product_hits.append(token)
    fallback_note = "本条未取得抽帧，以下判断仅基于原视频描述/hashtag 等文本辅助证据。" if not has_frames else ""
    status_value = "ok_text_fallback" if (allow_text_fallback and not has_frames) else "ok"
    ocr_joined = " ".join(ocr_texts)
    douyin_hits = find_douyin_ecom_hits(combined_text)
    price_hits = find_price_hits(combined_text)
    ocr_douyin_hits = find_douyin_ecom_hits(ocr_joined)
    ocr_price_hits = find_price_hits(ocr_joined)
    positive_ecom_signal = bool(product_hits or strong_hits or douyin_hits or price_hits or brand_hits)
    negative_override_signal = bool(strong_hits or douyin_hits or price_hits or author and any(token in author for token in AUTHOR_STORE_TOKENS))
    risk_hits = find_keyword_hits(" ".join(ocr_texts), RISK_OCR_KEYWORDS)
    if risk_hits:
        return risk_review_result(row, risk_hits)

    if title == "验证码中间页" or description == "验证码中间页":
        return local_no_clear_result(
            row,
            "no_clear_result",
            "原视频页面返回验证码中间页，无法获得有效描述或抽帧证据。",
            "页面被风控拦截，当前无法稳定判断。",
        )

    if has_frames and not clean_text(combined_text):
        return needs_review_result(
            row,
            "no_text_with_frames",
            "抽帧已准备，但表格文本、源视频文本与抽帧 OCR 均为空。本地启发式无法判断纯视频商品露出，需会话内查看关键帧。",
            "有抽帧但无文本/OCR证据，进入关键帧补评。",
        )

    if negative_hits and not negative_override_signal:
        analysis = (
            f"抽帧已准备，但文本证据出现明显负面信号，如 {', '.join(negative_hits[:3])}。"
            " 且没有商品、价格、挂车或正向推荐信号可抵消，因此按无电商感处理。"
        )
        if fallback_note:
            analysis = fallback_note + analysis
        return {
            "row_number": int(row["row_number"]),
            "content_id": str(row.get("content_id") or ""),
            "video_url": str(row.get("video_url") or ""),
            "updated_at": now_iso(),
            "model": LOCAL_SCORER_SOURCE,
            "status": status_value,
            "analysis": analysis,
            "evidence_summary": f"负面态度信号：{', '.join(negative_hits[:3])}。",
            "dimension_1_score": 0,
            "dimension_2_score": 0,
            "level": LABEL_NONE,
            "error": "",
        }

    if nonecom_inventory_hits and not (product_hits or douyin_hits or price_hits or strong_hits):
        analysis = (
            f"辅助文本更接近非电商货盘或线下服务，如 {', '.join(nonecom_inventory_hits[:3])}，"
            "而抽帧侧没有额外商品证据可抵消，因此按无电商感处理。"
        )
        if fallback_note:
            analysis = fallback_note + analysis
        return {
            "row_number": int(row["row_number"]),
            "content_id": str(row.get("content_id") or ""),
            "video_url": str(row.get("video_url") or ""),
            "updated_at": now_iso(),
            "model": LOCAL_SCORER_SOURCE,
            "status": status_value,
            "analysis": analysis,
            "evidence_summary": f"非电商货盘信号：{', '.join(nonecom_inventory_hits[:3])}。",
            "dimension_1_score": 0,
            "dimension_2_score": 0,
            "level": LABEL_NONE,
            "error": "",
        }

    frame_text_signal = bool(ocr_texts)
    author_store_signal = bool(author and any(token in author for token in AUTHOR_STORE_TOKENS))
    text_context_signal = bool(title or description or hashtags or sheet_text)
    product_count = min(len(product_hits), 5)
    strong_count = min(len(strong_hits), 4)
    weak_count = min(len(weak_hits), 4)
    hashtag_count = min(len(hashtags), 4)
    brand_count = min(len(brand_hits), 3)
    douyin_count = min(len(douyin_hits), 4)
    price_count = min(len(price_hits), 3)
    raw_nonecom_penalty = min(len(nonecom_hits), 3) * 8 + min(len(nonecom_inventory_hits), 2) * 10
    nonecom_penalty = raw_nonecom_penalty // 2 if positive_ecom_signal else raw_nonecom_penalty
    negative_penalty = 12 if negative_hits and negative_override_signal else 0
    evidence_signal_count = count_evidence_signals(
        product_hits,
        strong_hits,
        weak_hits,
        douyin_hits,
        price_hits,
        brand_hits,
        ocr_texts,
        hashtags,
        [author] if author_store_signal else [],
    )

    has_recall_signal = bool(product_hits or brand_hits or weak_hits or douyin_hits or price_hits)
    dimension_1_score = 0
    dimension_2_score = 0
    if has_recall_signal:
        dimension_1_score = (
            24
            + product_count * 7
            + strong_count * 10
            + weak_count * 6
            + hashtag_count * 3
            + brand_count * 3
            + douyin_count * 9
            + price_count * 8
            + (5 if has_frames else 0)
            + (4 if frame_text_signal else 0)
            + (5 if author_store_signal else 0)
            + (3 if text_context_signal else 0)
            - nonecom_penalty
            - negative_penalty
        )
        if douyin_hits or price_hits:
            dimension_1_score = max(dimension_1_score, 76 - min(nonecom_penalty + negative_penalty, 18))
        if product_hits and strong_hits:
            dimension_1_score = max(dimension_1_score, 82 - min(nonecom_penalty, 10))
        elif product_hits and (weak_hits or hashtags):
            dimension_1_score = max(dimension_1_score, 61 - min(nonecom_penalty, 18))
        elif product_hits and has_frames:
            dimension_1_score = max(dimension_1_score, 60 - min(nonecom_penalty, 18))
        elif product_hits or brand_hits:
            dimension_1_score = max(dimension_1_score, 48 - min(nonecom_penalty, 16))
        elif has_frames and weak_hits:
            dimension_1_score = max(dimension_1_score, 45 - min(nonecom_penalty, 16))
        if (product_hits and strong_hits or douyin_hits and price_hits) and nonecom_penalty < 12:
            dimension_1_score = max(dimension_1_score, 80)
        dimension_1_cap = 96 if (product_hits and strong_hits or douyin_hits and price_hits) else 79 if (product_hits or weak_hits or douyin_hits or price_hits) else 69
        dimension_1_score = clamp_score(dimension_1_score, dimension_1_cap)

        dimension_2_base = 30 if has_frames else 22
        dimension_2_score = (
            dimension_2_base
            + product_count * 7
            + weak_count * 5
            + hashtag_count * 2
            + brand_count * 7
            + strong_count * 3
            + douyin_count * 8
            + price_count * 8
            + (9 if frame_text_signal else 0)
            + (7 if ocr_douyin_hits else 0)
            + (7 if ocr_price_hits else 0)
            + (4 if text_context_signal else 0)
            - min(nonecom_penalty, 20)
            - negative_penalty
        )
        if (ocr_douyin_hits or ocr_price_hits) and (product_hits or douyin_hits or price_hits):
            dimension_2_score = max(dimension_2_score, 82 - min(negative_penalty, 8))
        elif product_hits and strong_hits and brand_hits and frame_text_signal:
            dimension_2_score = max(dimension_2_score, 82)
        elif product_hits and has_frames and (weak_hits or hashtags or frame_text_signal):
            dimension_2_score = max(dimension_2_score, 61 - min(nonecom_penalty, 16))
        elif product_hits and has_frames:
            dimension_2_score = max(dimension_2_score, 62 - min(nonecom_penalty, 16))
        elif has_frames and (weak_hits or brand_hits):
            dimension_2_score = max(dimension_2_score, 50 - min(nonecom_penalty, 16))
        elif product_hits:
            dimension_2_score = max(dimension_2_score, 45 - min(nonecom_penalty, 16))
        if (ocr_douyin_hits or ocr_price_hits) and (product_hits or douyin_hits or price_hits):
            dimension_2_cap = 95
        elif product_hits and strong_hits and brand_hits and frame_text_signal:
            dimension_2_cap = 95
        elif product_hits and strong_hits:
            dimension_2_cap = 78
        elif product_hits and (weak_hits or hashtags):
            dimension_2_cap = 76
        elif product_hits:
            dimension_2_cap = 72
        elif has_frames and (weak_hits or brand_hits):
            dimension_2_cap = 65
        else:
            dimension_2_cap = 59
        if not has_frames:
            dimension_2_cap = min(dimension_2_cap, 70)
        dimension_2_score = clamp_score(dimension_2_score, dimension_2_cap)

    if dimension_1_score == 0 and dimension_2_score == 0 and not product_hits and not brand_hits:
        analysis = (
            "抽帧已准备，但当前可用文本与 OCR 证据没有稳定指向可售卖商品。"
            " 若视频主体是知识/剧情/生活记录类，且商品未被主动介绍，则按无电商感处理。"
        )
        if nonecom_hits:
            analysis = (
                f"辅助证据更接近非商品主旨，如 {', '.join(nonecom_hits[:3])}。"
                " 抽帧未提供额外商品文本信号，因此按无电商感处理。"
            )
        if fallback_note:
            analysis = fallback_note + analysis
        return {
            "row_number": int(row["row_number"]),
            "content_id": str(row.get("content_id") or ""),
            "video_url": str(row.get("video_url") or ""),
            "updated_at": now_iso(),
            "model": LOCAL_SCORER_SOURCE,
            "status": status_value,
            "analysis": analysis,
            "evidence_summary": "未识别到稳定商品关键词或分享信号。",
            "dimension_1_score": 0,
            "dimension_2_score": 0,
            "level": LABEL_NONE,
            "error": "",
        }

    level = compute_final_level(dimension_1_score, dimension_2_score)
    review_reasons = []
    if negative_hits and negative_override_signal:
        review_reasons.append("negative_and_positive_signals")
    if evidence_signal_count <= 2 and (
        50 <= dimension_1_score <= 65 or 50 <= dimension_2_score <= 65
    ):
        review_reasons.append("borderline_low_evidence")
    if status_value == "ok_text_fallback" and evidence_signal_count <= 2:
        review_reasons.append("weak_text_fallback")
    if review_reasons:
        reason = ",".join(review_reasons)
        return needs_review_result(
            row,
            reason,
            (
                "本地评分命中边界复核条件，需会话内查看关键帧或补充证据后再写正式分。"
                f" 初步分为 {dimension_1_score}/{dimension_2_score}，初步层级为 {level}。"
            ),
            "；".join(
                part
                for part in [
                    f"商品词：{', '.join(product_hits[:3])}" if product_hits else "",
                    f"抖音电商信号：{', '.join(douyin_hits[:3])}" if douyin_hits else "",
                    f"价格信号：{', '.join(price_hits[:3])}" if price_hits else "",
                    f"负面信号：{', '.join(negative_hits[:3])}" if negative_hits else "",
                ]
                if part
            )
            or "低证据边界样本。",
            dimension_1_score,
            dimension_2_score,
            level,
        )
    evidence_parts = []
    if title:
        evidence_parts.append(f"标题/描述指向“{title[:30]}”")
    elif description:
        evidence_parts.append(f"描述含“{description[:30]}”")
    if product_hits:
        evidence_parts.append(f"商品词：{', '.join(product_hits[:4])}")
    if strong_hits:
        evidence_parts.append(f"强分享信号：{', '.join(strong_hits[:3])}")
    elif weak_hits or hashtags:
        combined_tags = weak_hits[:2] + hashtags[:2]
        evidence_parts.append(f"弱分享信号：{', '.join(combined_tags[:4])}")
    if douyin_hits:
        evidence_parts.append(f"抖音电商信号：{', '.join(douyin_hits[:3])}")
    if price_hits:
        evidence_parts.append(f"价格信号：{', '.join(price_hits[:3])}")
    if brand_hits:
        evidence_parts.append(f"品牌/型号线索：{', '.join(brand_hits[:3])}")
    if author_store_signal:
        evidence_parts.append(f"作者名含店铺/带货线索：{author}")
    if ocr_texts:
        evidence_parts.append("抽帧 OCR 已提供辅助字幕/画面文字")

    analysis = (
        "本地评分以召回可疑电商感为优先，结合抽帧存在、原视频描述、hashtag 与抽帧 OCR 做线性加权。"
        f" 内容主旨评分为 {dimension_1_score}，商品信息呈现评分为 {dimension_2_score}。"
    )
    if fallback_note:
        analysis = fallback_note + analysis
    if brand_hits and score_to_band(dimension_2_score) == 2:
        analysis += " 文本中出现较明确的品牌/型号线索，且抽帧 OCR 有对应文字，故商品信息呈现按强处理。"
    elif score_to_band(dimension_2_score) == 1:
        analysis += " 当前更像清晰露出加弱分享信号，尚不足以稳定确认品牌/型号强信息。"
    elif product_hits and has_frames:
        analysis += " 画面证据存在且识别到商品/品类线索，但文本分享信息偏弱，因此保留低分召回而不直接归零。"
    else:
        analysis += " 当前没有足够证据确认商品被清晰主动展示。"

    return {
        "row_number": int(row["row_number"]),
        "content_id": str(row.get("content_id") or ""),
        "video_url": str(row.get("video_url") or ""),
        "updated_at": now_iso(),
        "model": LOCAL_SCORER_SOURCE,
        "status": status_value,
        "analysis": analysis,
        "evidence_summary": "；".join(evidence_parts[:4]) or "抽帧已准备，但仅识别到有限辅助信号。",
        "dimension_1_score": dimension_1_score,
        "dimension_2_score": dimension_2_score,
        "level": level,
        "error": "",
    }


def score_evidence_row(row: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    status = str(row.get("status") or "")
    frame_paths = row.get("frame_paths") or []
    has_frames = bool(frame_paths)
    allow_text_fallback = bool(getattr(args, "text_fallback", False))
    source_text = row.get("source_text_evidence") or {}
    sheet_text = row.get("sheet_text_evidence") or {}
    has_text_evidence = bool(source_text or sheet_text)

    if status != "evidence_ready" and not (allow_text_fallback and has_text_evidence):
        return local_no_clear_result(
            row,
            status or "no_clear_result",
            "视频证据未准备完成，无法依据抽帧进行正式评分。",
            "缺少可验证画面证据，本轮不输出正式电商感分值。",
            str(row.get("error") or ""),
        )

    if not has_frames and not (allow_text_fallback and has_text_evidence):
        return local_no_clear_result(
            row,
            "no_clear_result",
            "没有可用抽帧，无法确认商品是否真实出现或被主动展示。",
            "无抽帧证据，无法完成评分。",
        )

    hashtags = pick_hashtags(source_text) + pick_hashtags(sheet_text)
    ocr_texts = extract_frame_text(frame_paths, args) if has_frames else []
    combined_text = " ".join(
        chunk for chunk in [flatten_text_evidence(row), " ".join(ocr_texts), " ".join(f"#{tag}" for tag in hashtags)] if chunk
    )
    combined_text = clean_text(combined_text, 4000)
    inferred = infer_text_scores(row, combined_text, hashtags, ocr_texts, has_frames, allow_text_fallback)
    if inferred:
        return inferred
    return local_no_clear_result(
        row,
        "no_clear_result",
        "辅助文本不足以支持稳定评分。",
        "当前证据无法形成明确电商感判断。",
    )


def score_local_evidence(args: argparse.Namespace) -> Dict[str, Any]:
    evidence_path = default_evidence_path(args)
    if not evidence_path.exists():
        raise PipelineError(f"Missing evidence JSONL: {evidence_path}")
    rows = read_jsonl(evidence_path)
    results = [score_evidence_row(row, args) for row in rows]
    write_jsonl(default_results_path(args), results)
    review_queue = write_review_queue(default_review_queue_path(args), rows, results)
    return {
        "mode": "score_local",
        "evidence_jsonl": str(evidence_path),
        "results_jsonl": str(default_results_path(args)),
        "review_queue_jsonl": str(default_review_queue_path(args)),
        "scored_rows": len(results),
        "needs_review_rows": len(review_queue),
        "status_counts": count_statuses(results),
    }


def is_direct_video_url(url: str) -> bool:
    return bool(re.search(r"\.(mp4|mov|m4v)(?:\?|$)", url, flags=re.I))


def check_media_dependencies(rows: Sequence[RowItem]) -> None:
    if not any(item.video_url for item in rows):
        return
    missing = []
    if shutil.which("ffmpeg") is None:
        missing.append("ffmpeg")
    if any(item.video_url and not is_direct_video_url(item.video_url) for item in rows) and shutil.which("yt-dlp") is None:
        missing.append("yt-dlp")
    if missing:
        raise PipelineError(
            "Missing runtime dependencies: " + ", ".join(missing) + ". Install them before preparing evidence."
        )


def stable_name(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def download_file(url: str, output: Path, timeout: int) -> None:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
            )
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response, output.open("wb") as handle:
        shutil.copyfileobj(response, handle)


def download_video(url: str, work_dir: Path, timeout: int) -> Path:
    video_dir = work_dir / "videos"
    video_dir.mkdir(parents=True, exist_ok=True)
    output = video_dir / f"{stable_name(url)}.mp4"
    if output.exists() and output.stat().st_size > 0:
        return output
    if is_direct_video_url(url):
        try:
            download_file(url, output, timeout)
        except (urllib.error.URLError, OSError) as exc:
            raise PipelineError(f"download_failed: {exc}") from exc
    else:
        cmd = ["yt-dlp", "-f", "mp4/best", "-o", str(output)]
        if getattr(download_video, "_browser_cookies", ""):
            cmd.extend(["--cookies-from-browser", str(getattr(download_video, "_browser_cookies"))])
        cmd.append(url)
        try:
            proc = subprocess.run(cmd, text=True, capture_output=True, check=False, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise PipelineError(f"download_failed: yt-dlp timeout after {timeout}s") from exc
        if proc.returncode != 0:
            raise PipelineError(f"download_failed: {proc.stderr.strip()[:300]}")
    if not output.exists() or output.stat().st_size == 0:
        raise PipelineError("download_failed: output file missing")
    return output


def probe_video_duration(video_path: Path) -> Optional[float]:
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    try:
        duration = float(proc.stdout.strip())
    except ValueError:
        return None
    return duration if duration > 0 else None


def uniform_sample_times(duration: float, max_frames: int) -> List[float]:
    count = max(1, int(max_frames))
    if duration < count:
        count = max(1, int(duration))
    upper_bound = max(0.0, duration - 0.05)
    return [min(upper_bound, max(0.0, (index + 0.5) * duration / count)) for index in range(count)]


def extract_uniform_frames(video_path: Path, frame_dir: Path, max_frames: int, duration: float) -> List[Path]:
    frames = []
    for index, timestamp in enumerate(uniform_sample_times(duration, max_frames), start=1):
        output = frame_dir / f"frame_{index:03d}.jpg"
        proc = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{timestamp:.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-vf",
                "scale='min(768,iw)':-2",
                str(output),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        if proc.returncode == 0 and output.exists() and output.stat().st_size > 0:
            frames.append(output)
    return frames[:max_frames]


def extract_frames(video_path: Path, work_dir: Path, max_frames: int) -> List[Path]:
    frame_dir = work_dir / "frames" / video_path.stem
    frame_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(frame_dir.glob("frame_*.jpg"))
    if existing:
        return existing[:max_frames]
    duration = probe_video_duration(video_path)
    if duration:
        frames = extract_uniform_frames(video_path, frame_dir, max_frames, duration)
        if frames:
            return frames[:max_frames]
    pattern = frame_dir / "frame_%03d.jpg"
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-vf",
            "fps=1,scale='min(768,iw)':-2",
            "-frames:v",
            str(max_frames),
            str(pattern),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise PipelineError(f"extract_failed: {proc.stderr.strip()[:300]}")
    frames = sorted(frame_dir.glob("frame_*.jpg"))
    if not frames:
        raise PipelineError("extract_failed: no frames extracted")
    return frames[:max_frames]


def prepare_evidence_item(item: RowItem, args: argparse.Namespace) -> Dict[str, Any]:
    if not item.video_url:
        return evidence_error(item, "missing_video_url", "No video URL or content_id.")
    metadata_result = fetch_source_metadata(item.video_url, args)
    download_timeout = max(5, int(getattr(args, "download_timeout", 45)))
    try:
        download_video._browser_cookies = str(getattr(args, "browser_cookies", "") or "")
        video = download_video(item.video_url, Path(args.work_dir), download_timeout)
        frames = extract_frames(video, Path(args.work_dir), args.max_frames)
    except Exception as exc:  # noqa: BLE001 - preserve metadata status on media failure
        status = str(exc).split(":", 1)[0]
        if status not in {"download_failed", "extract_failed"}:
            status = "extract_failed"
        return evidence_error(item, status, str(exc), metadata_result)
    return {
        "row_number": item.row_number,
        "content_id": item.content_id,
        "video_url": item.video_url,
        "text_evidence": item.text_evidence,
        "sheet_text_evidence": item.text_evidence,
        "source_text_evidence": metadata_result["source_text_evidence"],
        "metadata_status": metadata_result["metadata_status"],
        "metadata_error": metadata_result["metadata_error"],
        "evidence_policy": EVIDENCE_POLICY,
        "frame_paths": [str(path.resolve()) for path in frames],
        "status": "evidence_ready",
        "error": "",
        "updated_at": now_iso(),
    }


def evidence_error(
    item: RowItem,
    status: str,
    error: str,
    metadata_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    metadata_result = metadata_result or empty_metadata_result()
    return {
        "row_number": item.row_number,
        "content_id": item.content_id,
        "video_url": item.video_url,
        "text_evidence": item.text_evidence,
        "sheet_text_evidence": item.text_evidence,
        "source_text_evidence": metadata_result["source_text_evidence"],
        "metadata_status": metadata_result["metadata_status"],
        "metadata_error": metadata_result["metadata_error"],
        "evidence_policy": EVIDENCE_POLICY,
        "frame_paths": [],
        "status": status,
        "error": safe_error(error),
        "updated_at": now_iso(),
    }


def default_evidence_path(args: argparse.Namespace) -> Path:
    if args.evidence_jsonl:
        return Path(args.evidence_jsonl)
    return Path(args.work_dir) / "evidence" / "evidence.jsonl"


def default_results_path(args: argparse.Namespace) -> Path:
    if args.results_jsonl:
        return Path(args.results_jsonl)
    return Path(args.work_dir) / "results" / "results.jsonl"


def default_review_queue_path(args: argparse.Namespace) -> Path:
    if getattr(args, "review_queue_jsonl", ""):
        return Path(args.review_queue_jsonl)
    return default_results_path(args).with_name("review_queue.jsonl")


def select_key_frame_paths(frame_paths: Sequence[str], limit: int = 4) -> List[str]:
    paths = [str(path) for path in frame_paths if str(path)]
    if len(paths) <= limit:
        return paths
    indexes = []
    for index in range(limit):
        selected = round(index * (len(paths) - 1) / (limit - 1))
        if selected not in indexes:
            indexes.append(selected)
    return [paths[index] for index in indexes][:limit]


def build_review_queue_item(evidence_row: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
    compact_text = clean_text(flatten_text_evidence(evidence_row), 200)
    return {
        "row_number": int(evidence_row["row_number"]),
        "content_id": str(evidence_row.get("content_id") or ""),
        "video_url": str(evidence_row.get("video_url") or ""),
        "key_frame_paths": select_key_frame_paths(evidence_row.get("frame_paths") or [], 4),
        "text_evidence": compact_text,
        "review_reason": str(result.get("review_reason") or result.get("error") or ""),
        "local_dimension_1_score": result.get("local_dimension_1_score", ""),
        "local_dimension_2_score": result.get("local_dimension_2_score", ""),
        "local_level": result.get("local_level", ""),
        "evidence_summary": str(result.get("evidence_summary") or ""),
    }


def write_review_queue(path: Path, evidence_rows: Sequence[Dict[str, Any]], results: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    evidence_by_row = {int(row["row_number"]): row for row in evidence_rows}
    queue = []
    for result in results:
        if result.get("status") != "needs_review":
            continue
        row_number = int(result["row_number"])
        evidence_row = evidence_by_row.get(row_number, result)
        queue.append(build_review_queue_item(evidence_row, result))
    write_jsonl(path, queue)
    return queue


def merge_session_results(args: argparse.Namespace) -> Dict[str, Any]:
    results_path = default_results_path(args)
    session_path = Path(args.merge_session_results)
    if not results_path.exists():
        raise PipelineError(f"Missing results JSONL: {results_path}")
    if not session_path.exists():
        raise PipelineError(f"Missing session results JSONL: {session_path}")

    existing_rows = read_jsonl(results_path)
    merged_by_row = {int(row["row_number"]): dict(row) for row in existing_rows}
    session_rows = read_jsonl(session_path)
    merged_count = 0
    for payload in session_rows:
        if "row_number" not in payload:
            raise PipelineError("Session result is missing row_number.")
        row_number = int(payload["row_number"])
        normalized = normalize_scored_result(payload)
        if normalized.get("status") == "needs_review":
            raise PipelineError(f"Session result for row {row_number} still has needs_review status.")
        previous = merged_by_row.get(row_number, {})
        normalized.update(
            {
                "row_number": row_number,
                "content_id": str(payload.get("content_id") or previous.get("content_id") or ""),
                "video_url": str(payload.get("video_url") or previous.get("video_url") or ""),
                "updated_at": str(payload.get("updated_at") or now_iso()),
            }
        )
        merged_by_row[row_number] = normalized
        merged_count += 1

    merged_rows = [merged_by_row[row_number] for row_number in sorted(merged_by_row)]
    write_jsonl(results_path, merged_rows)
    return {
        "mode": "merge_session_results",
        "results_jsonl": str(results_path),
        "session_jsonl": str(session_path),
        "merged_rows": merged_count,
        "status_counts": count_statuses(merged_rows),
    }


def prepare_evidence(
    rows: Sequence[RowItem],
    args: argparse.Namespace,
    media_preparer: Optional[Callable[[RowItem, argparse.Namespace], Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    if media_preparer is None:
        check_media_dependencies(rows)
    preparer = media_preparer or prepare_evidence_item
    evidence_rows = []
    for item in rows:
        try:
            payload = preparer(item, args)
        except Exception as exc:  # noqa: BLE001 - row failures become evidence statuses
            status = str(exc).split(":", 1)[0]
            if status not in {"missing_video_url", "download_failed", "extract_failed"}:
                status = "extract_failed"
            payload = evidence_error(item, status, str(exc))
        evidence_rows.append(payload)
        if args.sleep_seconds:
            time.sleep(args.sleep_seconds)
    write_jsonl(default_evidence_path(args), evidence_rows)
    return evidence_rows


def build_results_from_mock(rows: Sequence[RowItem], mock_response_file: str) -> List[Dict[str, Any]]:
    parsed = parse_scoring_output(Path(mock_response_file).read_text(encoding="utf-8"))
    results = []
    for item in rows:
        result = dict(parsed)
        result.update(
            {
                "row_number": item.row_number,
                "content_id": item.content_id,
                "video_url": item.video_url,
                "updated_at": now_iso(),
            }
        )
        results.append(result)
    return results


def load_scored_results(path: Path) -> List[Dict[str, Any]]:
    results = []
    for payload in read_jsonl(path):
        result = normalize_scored_result(payload)
        result.update(
            {
                "row_number": int(payload["row_number"]),
                "content_id": str(payload.get("content_id") or ""),
                "video_url": str(payload.get("video_url") or ""),
                "updated_at": str(payload.get("updated_at") or now_iso()),
            }
        )
        results.append(result)
    return results


def write_batches(client: SheetClient, start_col: int, results: List[Dict[str, Any]], batch_size: int) -> None:
    sorted_results = sorted(results, key=lambda item: int(item["row_number"]))
    for index in range(0, len(sorted_results), batch_size):
        batch = sorted_results[index : index + batch_size]
        values = [row_result_values(result) for result in batch]
        client.write_values(cell_name(int(batch[0]["row_number"]), start_col), values)


def run_pipeline(
    args: argparse.Namespace,
    client: Optional[SheetClient] = None,
    media_preparer: Optional[Callable[[RowItem, argparse.Namespace], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    if client is None:
        if args.input_json:
            client = LocalJsonSheetClient(args.input_json, args.output_json)
        else:
            client = LarkSheetClient(args.url, args.sheet_id, args.spreadsheet_token)
    values = client.read_values(args.range)
    plan = plan_columns(values)
    rows = prepare_rows(values, plan, args.limit, args.start_row, args.end_row)
    mode = "write" if args.write else "prepare_evidence" if args.prepare_evidence or args.evaluate else "preview"
    summary: Dict[str, Any] = {
        "mode": mode,
        "sheet_id": args.sheet_id,
        "input_rows": len(values) - 1,
        "selected_rows": len(rows),
        "video_url_column": plan.video_url_index,
        "content_id_column": plan.content_id_index,
        "text_columns": plan.text_indexes,
        "result_start_cell": cell_name(1, plan.result_start_index),
        "result_headers": plan.result_headers,
        "rows": [
            {
                "row_number": item.row_number,
                "content_id": item.content_id,
                "video_url": item.video_url,
                "text_evidence_keys": sorted(item.text_evidence.keys()),
            }
            for item in rows[: min(10, len(rows))]
        ],
    }
    if mode == "preview":
        return summary

    if args.prepare_evidence or args.evaluate:
        evidence_rows = prepare_evidence(rows, args, media_preparer)
        summary["evidence_jsonl"] = str(default_evidence_path(args))
        summary["prepared_rows"] = len(evidence_rows)
        summary["status_counts"] = count_statuses(evidence_rows)
        if not args.write:
            return summary

    if args.write:
        if args.mock_response_file:
            results = build_results_from_mock(rows, args.mock_response_file)
        else:
            results_path = default_results_path(args)
            if not results_path.exists():
                raise PipelineError(
                    f"Missing results JSONL: {results_path}. Score the evidence first, then pass --results-jsonl."
                )
            results = load_scored_results(results_path)
        client.write_values(cell_name(1, plan.result_start_index), [plan.result_headers])
        write_batches(client, plan.result_start_index, results, args.batch_size)
        summary["results_jsonl"] = str(args.mock_response_file or default_results_path(args))
        summary["written_rows"] = len(results)
        summary["status_counts"] = count_statuses(results)
    return summary


def count_statuses(rows: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for row in rows:
        status = str(row.get("status") or "")
        counts[status] = counts.get(status, 0) + 1
    return counts


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare or write ecommerce perception evaluations.")
    parser.add_argument("--url", default="", help="Feishu Sheet or Wiki URL.")
    parser.add_argument("--spreadsheet-token", default="", help="Resolved Feishu spreadsheet token.")
    parser.add_argument("--sheet-id", default="", help="Feishu sheet id, such as e5fd46.")
    parser.add_argument("--range", default="A1:Z2000", help="Read range. Default: A1:Z2000.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum data rows to process.")
    parser.add_argument("--start-row", type=int, default=2, help="First sheet row number to process.")
    parser.add_argument("--end-row", type=int, default=None, help="Last sheet row number to process.")
    parser.add_argument("--batch-size", type=int, default=20, help="Rows per Feishu write batch.")
    parser.add_argument("--work-dir", default=".ecom-video-evaluator-work", help="Cache and package directory.")
    parser.add_argument("--prepare-evidence", action="store_true", help="Download videos and create evidence JSONL.")
    parser.add_argument("--evaluate", action="store_true", help="Alias for --prepare-evidence; no external API is called.")
    parser.add_argument("--score-local", action="store_true", help="Score an evidence JSONL locally without any API key.")
    parser.add_argument("--write", action="store_true", help="Write local scored results JSONL back to Feishu.")
    parser.add_argument("--force", action="store_true", help="Reserved for future cache invalidation.")
    parser.add_argument("--max-frames", type=int, default=8, help="Maximum sampled frames per video.")
    parser.add_argument(
        "--fetch-metadata",
        action="store_true",
        help="Best-effort fetch of source description/title/hashtags from Douyin share HTML or yt-dlp; frames remain primary evidence.",
    )
    parser.add_argument("--metadata-timeout", type=int, default=20, help="Seconds per metadata fetch attempt.")
    parser.add_argument("--metadata-retries", type=int, default=0, help="Additional metadata fetch retries per row.")
    parser.add_argument("--download-timeout", type=int, default=45, help="Seconds before a single video download is aborted.")
    parser.add_argument("--browser-cookies", default="", help="Browser profile name for yt-dlp --cookies-from-browser, such as chrome.")
    parser.add_argument("--evidence-jsonl", default="", help="Output evidence JSONL path.")
    parser.add_argument("--results-jsonl", default="", help="Input scored results JSONL path for --write.")
    parser.add_argument("--review-queue-jsonl", default="", help="Output needs_review queue JSONL path for --score-local.")
    parser.add_argument("--merge-session-results", default="", help="Merge session-scored JSONL into --results-jsonl by row_number.")
    parser.add_argument("--ocr-frames", action="store_true", help="Use local tesseract OCR on a few sampled frames during --score-local.")
    parser.add_argument("--ocr-lang", default="chi_sim+eng", help="Tesseract OCR languages.")
    parser.add_argument("--ocr-max-frames", type=int, default=8, help="Maximum frame images to OCR per video.")
    parser.add_argument("--text-fallback", action="store_true", help="Allow metadata-only scoring when frames cannot be downloaded.")
    parser.add_argument("--sleep-seconds", type=float, default=0, help="Delay between media operations.")
    parser.add_argument("--input-json", default="", help="Local fixture JSON with a values array.")
    parser.add_argument("--output-json", default="", help="Write local fixture write calls to JSON.")
    parser.add_argument("--mock-response-file", default="", help="Use one fixed local scoring response for write tests.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.merge_session_results:
        try:
            summary = merge_session_results(args)
        except Exception as exc:  # noqa: BLE001 - command should return readable failure
            print(f"ERROR: {safe_error(str(exc))}", file=sys.stderr)
            return 1
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    if args.score_local:
        try:
            summary = score_local_evidence(args)
        except Exception as exc:  # noqa: BLE001 - command should return readable failure
            print(f"ERROR: {safe_error(str(exc))}", file=sys.stderr)
            return 1
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    if not args.input_json and not (args.url or args.spreadsheet_token):
        print("ERROR: provide --url, --spreadsheet-token, or --input-json", file=sys.stderr)
        return 2
    try:
        summary = run_pipeline(args)
    except Exception as exc:  # noqa: BLE001 - command should return readable failure
        print(f"ERROR: {safe_error(str(exc))}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
