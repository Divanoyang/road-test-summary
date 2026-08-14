# -*- coding: utf-8 -*-
"""摘要生成逻辑 — 含压实线场景细化 + 不达限速子场景归纳 + 多标签次要标签收集。"""


def gen_summary(items, category=None):
    """生成同类问题摘要。
    - 压实线类：区分 6 个子场景（已有专门逻辑）
    - 其他所有类别统一逻辑：
      - 条数 > 12：按高频描述归纳
      - 条数 6~12：取前5条拼接 + 等
      - 条数 4~5：取前5条拼接
      - 条数 <= 3：全部拼接
    """
    if category and category == "压实线/实线变道":
        return gen_yaline_summary(items)

    secondary_tags = _collect_secondary_tags(items, category)

    # 条数多时按高频描述归纳
    if len(items) > 12:
        return gen_rich_summary(items, category, secondary_tags)

    # 条数中等或少时取前5条拼接
    descs = [item["desc"] for item in items]
    if len(descs) <= 3:
        base = "；".join(descs)
    elif len(descs) <= 5:
        base = "；".join(descs[:5])
    else:
        base = "；".join(descs[:5]) + "等"
    if secondary_tags:
        base += f"（也涉及：{'、'.join(sorted(secondary_tags)[:3])}）"
    return base


def _collect_secondary_tags(items, category):
    """收集次要标签"""
    secondary_tags = set()
    for item in items:
        for sc in item.get("secondary_categories", []):
            if sc != category:
                secondary_tags.add(sc)
    return secondary_tags


def gen_rich_summary(items, category, secondary_tags=None):
    """条数多时按描述去重 + 高频描述归纳"""
    from collections import Counter

    desc_counter = Counter()
    for item in items:
        desc = item["desc"].strip()
        # 归并相似描述（去掉末尾的数字和标点）
        import re
        desc_clean = re.sub(r'[\d，。、]+$', '', desc)
        desc_counter[desc_clean] += 1

    # 按频次排序，取前5个高频描述
    top_descs = desc_counter.most_common(5)
    parts = []
    for desc, cnt in top_descs:
        if cnt > 1:
            parts.append(f"{desc}({cnt}次)")
        else:
            parts.append(desc)

    base = "；".join(parts)
    remaining = len(items) - sum(cnt for _, cnt in top_descs)
    if remaining > 0:
        base += f"等{remaining}条"
    if secondary_tags:
        base += f"（也涉及：{'、'.join(sorted(secondary_tags)[:3])}）"
    return base


def gen_efficiency_summary(items, secondary_tags=None):
    """不达限速/效率偏慢场景细化 — 按子场景归纳统计"""
    sub_scenes = {
        "巡航不提速": 0,
        "提速慢": 0,
        "转弯速度慢": 0,
        "不达限速": 0,
        "跟车远不提速": 0,
        "其他效率偏慢": 0,
    }
    for item in items:
        desc = item["desc"]
        if "巡航" in desc and "不提速" in desc:
            sub_scenes["巡航不提速"] += 1
        elif "提速慢" in desc or "提速困难" in desc:
            sub_scenes["提速慢"] += 1
        elif ("右转" in desc or "左转" in desc) and ("速度慢" in desc or "速度过慢" in desc or "过慢" in desc):
            sub_scenes["转弯速度慢"] += 1
        elif "不达限速" in desc:
            sub_scenes["不达限速"] += 1
        elif "跟车远" in desc and "不提速" in desc:
            sub_scenes["跟车远不提速"] += 1
        else:
            sub_scenes["其他效率偏慢"] += 1
    parts = [f"{name}{cnt}次" for name, cnt in sub_scenes.items() if cnt > 0]
    if not parts:
        return "不达限速/效率偏慢问题"
    base = "，".join(parts)
    if secondary_tags:
        base += f"（也涉及：{'、'.join(sorted(secondary_tags)[:3])}）"
    return base


def gen_yaline_summary(items):
    """压实线/实线变道场景细化 — 区分 6 个子场景"""
    sub_scenes = {
        "路口变道压实线": 0,
        "路口前压线/压实线变道": 0,
        "路口后压线": 0,
        "压导流线": 0,
        "压黄实线": 0,
        "实线变道": 0,
    }
    patterns = [
        ("路口变道压实线", ["路口", "压实线", "变道"]),
        ("路口前压线/压实线变道", ["路口前", "压线", "压实线"]),
        ("路口后压线", ["路口后", "压线"]),
        ("压导流线", ["导流线"]),
        ("压黄实线", ["黄实线"]),
        ("实线变道", ["实线变道", "压实线变道"]),
    ]
    for item in items:
        desc = item["desc"]
        matched = False
        for name, kws in patterns:
            if all(kw in desc for kw in kws):
                sub_scenes[name] += 1
                matched = True
                break
        if not matched:
            sub_scenes["实线变道"] += 1
    parts = [f"{name}{cnt}次" for name, cnt in sub_scenes.items() if cnt > 0]
    if not parts:
        return "压实线/实线变道问题"
    return "，".join(parts)
