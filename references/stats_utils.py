# -*- coding: utf-8 -*-
"""共享统计工具函数。"""
from collections import defaultdict


def count_by_category(items):
    """按 category 字段统计，返回 {category: {"count": N, "items": [...]}}"""
    counter = defaultdict(lambda: {"count": 0, "items": []})
    for item in items:
        counter[item["category"]]["count"] += 1
        counter[item["category"]]["items"].append(item)
    return counter


def index_by_sheet_region(all_results):
    """预索引：按 (sheet, region) 分组。

    一次遍历构建所有索引，替代后续多次全量列表过滤。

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
        by_sheet_region[(item["sheet"], item["region"])].append(item)
        by_sheet[item["sheet"]].append(item)
        by_region[item["region"]].append(item)
    return {
        "by_sheet_region": dict(by_sheet_region),
        "by_sheet": dict(by_sheet),
        "by_region": dict(by_region),
    }
