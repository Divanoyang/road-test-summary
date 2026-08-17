# -*- coding: utf-8 -*-
"""共享统计工具函数。"""
from collections import defaultdict


def count_by_category(items):
    """按 category 字段统计，返回 {category: {"count": N, "items": [...]}}
    缺 category 字段时兜底为"其他"。
    """
    counter = defaultdict(lambda: {"count": 0, "items": []})
    for item in items:
        cat = item.get("category") or "其他"
        counter[cat]["count"] += 1
        counter[cat]["items"].append(item)
    return counter


def index_by_sheet_region(all_results):
    """预索引：按 (sheet, region) 分组。

    一次遍历构建所有索引，替代后续多次全量列表过滤。
    缺 sheet/region 字段时兜底为空字符串/"未分类"。

    返回: {
        "by_sheet_region": {(sheet, region): [items]},
        "by_sheet": {sheet: [items]},
        "by_region": {region: [items]},
    }
    """
    by_sheet_region = defaultdict(list)
    by_sheet = defaultdict(list)
    by_region = defaultdict(list)
    for item in all_results:
        sheet = item.get("sheet", "")
        region = item.get("region", "未分类")
        by_sheet_region[(sheet, region)].append(item)
        by_sheet[sheet].append(item)
        by_region[region].append(item)
    return {
        "by_sheet_region": dict(by_sheet_region),
        "by_sheet": dict(by_sheet),
        "by_region": dict(by_region),
    }
