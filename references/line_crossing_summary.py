# -*- coding: utf-8 -*-
"""摘要生成逻辑 — 含压实线场景细化 + 多标签次要标签收集 + 通用归一化聚类。"""

import re
from collections import defaultdict


def gen_summary(items, category=None):
    """生成同类问题摘要。
    - 压实线/实线变道：走专门子场景计数
    - 其他类别：统一走描述归一化 + 语义频次聚类
    """
    if category and category == "压实线/实线变道":
        return gen_yaline_summary(items)

    secondary_tags = _collect_secondary_tags(items, category)
    return gen_rich_summary(items, secondary_tags)


def _collect_secondary_tags(items, category):
    """收集次要标签"""
    secondary_tags = set()
    for item in items:
        for sc in item.get("secondary_categories", []):
            if sc != category:
                secondary_tags.add(sc)
    return secondary_tags


def _make_subscene_parts(scene_stats):
    """将子场景统计转为带车辆标注的输出片段。

    scene_stats: {scene_name: {"count": int, "sheets": set}}
    2026-08-17：同 count 按 name 字典序排序，保证输出可重现。
    """
    parts = []
    for name, stat in sorted(scene_stats.items(), key=lambda x: (-x[1]["count"], x[0])):
        # 跳过 count=0 的空桶（如压实线子场景中未命中的类别）
        if stat["count"] == 0:
            continue
        cnt = stat["count"]
        sheets = sorted(stat["sheets"])
        if cnt > 1:
            if len(sheets) > 1:
                parts.append(f"{name}({cnt}次，{','.join(sheets)})；")
            else:
                parts.append(f"{name}({cnt}次)；")
        else:
            parts.append(f"{name}；")
    return parts


def _normalize_desc(desc):
    """通用描述归一化，用于聚类（保守版：只做格式清理，不做语义改写）。

    2026-08-17 重构：删除数值/方向/噪点词洗涤规则，避免摘要被"洗白"成无信息文字。
    保留规则（仅格式清理 + 同义词合并）：
    1. 短描述（≤6字）→ 原样保留
    2. 路口子类型归一 → 无灯路口/非规范路口 → 路口
    3. 通行同义词归一 → 通行效率低/通行缓慢/效率低 → 通行慢
    4. "不达限速，不达限速"重复去重
    5. 连续空白/标点压缩
    6. 归一化后为空 → 兜底返回原始前30字
    """
    d = desc.strip()
    # 去掉孤立/首尾的连字符占位符（源表常用 - 表示无数据），但保留数字/字母之间的连字符（如"速度5-7"）
    d = re.sub(r'(?<![0-9A-Za-z])[—–-]+(?![0-9A-Za-z])', '', d)  # 孤立连字符
    d = re.sub(r'^[—–-]+|[—–-]+$', '', d)  # 首尾连字符
    d = d.strip('，, ；;')

    # 去掉 ° 度符号（源表常见"方向盘向左打°"）
    d = d.replace('°', '')

    # 替换测试缩写为可读文字
    d = d.replace('剩S', '还剩几秒')

    if len(d) <= 6:
        return d

    # 保存原始用于兜底
    orig = d

    # 规则1：路口子类型归一（保留"路口"主语义，删除修饰词减少 key 分散）
    d = d.replace('无灯路口', '路口').replace('非规范路口', '路口').replace('无信号灯路口', '路口')

    # 规则2：通行同义词归一
    d = d.replace('通行效率低', '通行慢').replace('通行效率过低', '通行慢')
    d = d.replace('通行缓慢', '通行慢').replace('效率低', '通行慢')

    # 规则3：清理重复的"不达限速"（中间可能有标点）
    d = re.sub(r'不达限速[，,，]+不达限速', '不达限速', d)
    d = re.sub(r'不达限速行驶[，,，]+不达限速行驶', '不达限速行驶', d)

    # 规则4：压缩连续空白和标点
    d = re.sub(r'[，,。、；;]+', '，', d)
    d = re.sub(r'，+', '，', d)
    d = re.sub(r'\s+', '', d)
    d = d.strip('，, ')
    # 去掉开头和结尾的孤立标点/无意义字符
    d = re.sub(r'^[，,、。]+|[，,、。]+$', '', d)

    # 如果归一化后为空，用原始描述前30字
    if not d:
        return orig[:30]

    return d


def gen_rich_summary(items, secondary_tags=None):
    """按语义频次聚类，取 Top 8 高频现象，附带车辆分布。

    2026-08-17：Top 5 → Top 8（保留数值/方向/路段后聚类更细，需要更多槽位）；
    修复末尾残留分号问题；"等N条"→"等其他N条"语义更清晰。
    2026-08-17 晚：增加空 items / None desc 兜底、同频次排序稳定性。
    """
    # 兜底：items 为空时返回占位文字
    if not items:
        return "（无数据）"

    desc_stats = {}
    for item in items:
        # desc 健壮性：None / 非字符串 / 纯空格 都跳过
        raw_desc = item.get("desc")
        desc = raw_desc.strip() if isinstance(raw_desc, str) else str(raw_desc or "").strip()
        if not desc:
            continue
        sheet = item.get("sheet", "")
        # 归一化
        desc_clean = _normalize_desc(desc)
        # 聚合同一归一化 key 的描述
        if desc_clean not in desc_stats:
            desc_stats[desc_clean] = {"count": 0, "sheets": set(), "sample": desc}
        desc_stats[desc_clean]["count"] += 1
        desc_stats[desc_clean]["sheets"].add(sheet)

    # 所有描述均为空时兜底
    if not desc_stats:
        return "（无有效描述）"

    # 按频次排序（同频次按 desc 字典序保证可重现），取前8
    sorted_descs = sorted(
        desc_stats.items(),
        key=lambda x: (-x[1]["count"], x[0])
    )[:8]
    parts = _make_subscene_parts({k: v for k, v in sorted_descs})

    base = "\n".join(parts).rstrip('；')  # 去掉末尾残留分号
    total_in_top = sum(stat["count"] for _, stat in sorted_descs)
    remaining = len(items) - total_in_top
    if remaining > 0:
        base += f"等其他{remaining}条"
    if secondary_tags:
        tags_sorted = sorted(secondary_tags)
        shown = tags_sorted[:3]
        suffix = f"（也涉及：{'、'.join(shown)}"
        if len(tags_sorted) > 3:
            suffix += f"等{len(tags_sorted)}类"
        suffix += "）"
        base += suffix
    return base


def gen_yaline_summary(items):
    """压实线/实线变道场景细化 — 区分 6 个子场景 + 1 个兜底"""
    sub_scenes_keys = [
        "路口变道压实线",
        "路口前压线/压实线变道",
        "路口后压线",
        "压导流线",
        "压黄实线",
        "实线变道",
        "其他压实线场景",
    ]
    scenes = {k: {"count": 0, "sheets": set()} for k in sub_scenes_keys}
    # 2026-08-17 修复：放宽匹配条件，避免落入兜底
    # - "路口变道压实线" 只需含 路口+压实线（不再强制要求"变道"二字）
    # - "路口前压线" 只需含 路口前+压线（不再强制要求"压实线"）
    # 2026-08-17 晚：兜底从"实线变道"改为"其他压实线场景"，避免与子场景混淆
    patterns = [
        ("路口变道压实线", ["路口", "压实线"]),
        ("路口前压线/压实线变道", ["路口前", "压线"]),
        ("路口后压线", ["路口后", "压线"]),
        ("压导流线", ["导流线"]),
        ("压黄实线", ["黄实线"]),
        ("实线变道", ["实线变道", "压实线变道"]),
    ]
    for item in items:
        # desc 健壮性
        raw_desc = item.get("desc")
        desc = raw_desc if isinstance(raw_desc, str) else str(raw_desc or "")
        sheet = item.get("sheet", "")
        matched = False
        for name, kws in patterns:
            if all(kw in desc for kw in kws):
                scenes[name]["count"] += 1
                scenes[name]["sheets"].add(sheet)
                matched = True
                break
        if not matched:
            scenes["其他压实线场景"]["count"] += 1
            scenes["其他压实线场景"]["sheets"].add(sheet)
    parts = _make_subscene_parts(scenes)
    if not parts:
        return "压实线/实线变道问题"
    return "\n".join(parts)