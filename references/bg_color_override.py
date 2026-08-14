# -*- coding: utf-8 -*-
"""背景色覆盖逻辑 — 从 +cells-get 读取的真实 C 列背景色覆盖硬编码值。

核心问题：process_data.py 中硬编码的 bg_color 是从 CSV 整理的，不准确。
+csv-get 不含背景色信息。必须用 +cells-get 读取 cell_styles.background_color，
保存为 all_bg_colors.json，然后在统计完成后覆盖每条记录的 bg_color 和 is_badcase 字段。
"""
import json
import os
import sys

# 从 keyword_rules 导入颜色常量，避免重复定义
_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SKILL_DIR not in sys.path:
    sys.path.insert(0, _SKILL_DIR)
from references.keyword_rules import ORANGE_COLORS, GOODCASE_COLORS, _normalize_color


def override_bg_colors(all_results, safety_items, bg_colors_file):
    """用 all_bg_colors.json 覆盖硬编码的背景色。

    all_results: process_sheet 输出的问题列表
    safety_items: 安全类问题列表
    bg_colors_file: all_bg_colors.json 文件路径

    格式: {"sheet_name": {"row_str": "#color", ...}, ...}
    """
    if not os.path.exists(bg_colors_file):
        print(f"⚠️ 背景色文件不存在: {bg_colors_file}，跳过覆盖")
        return

    with open(bg_colors_file, "r", encoding="utf-8") as f:
        real_bg_colors = json.load(f)

    for item in all_results:
        sheet = item["sheet"]
        row = str(item["row"])
        real_bg = real_bg_colors.get(sheet, {}).get(row, "")
        if real_bg:
            item["bg_color"] = real_bg
            item["is_badcase"] = _normalize_color(real_bg) in ORANGE_COLORS
            # 非问题描述行（版本号、路线名）即使有柠檬绿底色也不算 goodcase
            if not item.get("is_non_description"):
                item["is_goodcase"] = _normalize_color(real_bg) in GOODCASE_COLORS or item.get("is_goodcase", False)
            else:
                item["is_goodcase"] = False

    # 同步覆盖 safety_items
    for item in safety_items:
        sheet = item["sheet"]
        row = str(item["row"])
        real_bg = real_bg_colors.get(sheet, {}).get(row, "")
        if real_bg:
            item["bg_color"] = real_bg
            item["is_badcase"] = _normalize_color(real_bg) in ORANGE_COLORS

    # 统计覆盖后的 badcase 数
    from collections import Counter
    badcase_by_sheet = Counter()
    for item in all_results:
        if item.get("is_badcase"):
            badcase_by_sheet[item["sheet"]] += 1
    print(f"背景色覆盖完成，各车 badcase 数: {dict(badcase_by_sheet)}")
