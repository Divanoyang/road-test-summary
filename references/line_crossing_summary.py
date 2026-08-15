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
    """
    parts = []
    for name, stat in sorted(scene_stats.items(), key=lambda x: -x[1]["count"]):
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
    """通用描述归一化，用于聚类。

    规则：
    1. 短描述（≤6字）→ 原样保留
    2. 红圈/MAX 等限速标记 → 归一化为"不达限速"
    3. 方向词 → 去掉（右侧/左侧/右方/左方/右前/左前）
    4. 路口归一 → 无灯路口/非规范路口 → 路口
    5. 数字 → 替换为通用描述
    6. 常见噪点词 → 去掉（自车/经过/无干扰/驾驶员/接管）
    7. 连续空白 → 压缩
    """
    d = desc.strip()
    # 先去掉 - — – 等占位符（源表常用 - 表示无数据）
    d = re.sub(r'[—–-]+', '', d)
    d = d.strip('，, ；;')

    # 去掉 ° 度符号（源表常见"方向盘向左打°"）
    d = d.replace('°', '')

    # 替换测试缩写为可读文字
    d = d.replace('剩S', '还剩几秒')

    if len(d) <= 6:
        return d

    # 保存原始用于部分规则
    orig = d

    # 规则2：红圈/MAX 限速标记
    d = re.sub(r'红圈\d+', '红圈限速', d)
    d = re.sub(r'MAX\d+', '不达限速', d)
    d = re.sub(r'max\d+', '不达限速', d)
    d = re.sub(r'限速\d+', '不达限速', d)

    # 规则3：方向词去掉
    d = re.sub(r'右[侧边方前]|左[侧边方前]|对向', '', d)

    # 规则4：路口归一
    d = d.replace('无灯路口', '路口').replace('非规范路口', '路口').replace('无信号灯路口', '路口')

    # 规则5：数字替换
    d = re.sub(r'车速\d+', '车速低', d)
    d = re.sub(r'速度\d+[码]', '速度低', d)
    d = re.sub(r'速度\d+', '速度低', d)
    d = re.sub(r'时速\d+', '时速低', d)
    d = re.sub(r'\d+kph', '速度低', d)
    d = re.sub(r'[\d.]+', '', d)
    d = d.replace('码', '')  # 去掉残留的单位

    # 通行相关归一化
    d = d.replace('通行效率低', '通行慢').replace('通行效率过低', '通行慢')
    d = d.replace('通行缓慢', '通行慢').replace('效率低', '通行慢')

    # 清理重复的"不达限速"（中间可能有标点）
    d = re.sub(r'不达限速[，,，]+不达限速', '不达限速', d)
    d = re.sub(r'不达限速行驶[，,，]+不达限速行驶', '不达限速行驶', d)

    # 规则6：噪点词去掉
    for noise in ['自车', '经过', '无干扰', '驾驶员', '接管', 'override', '有车', '前方', '前方有']:
        d = d.replace(noise, '')

    # 规则7：压缩连续空白和标点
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
    """按语义频次聚类，取 Top 5 高频现象，附带车辆分布。

    所有类别统一走此函数，通过 _normalize_desc 做通用归一化预处理。
    """
    desc_stats = {}
    for item in items:
        desc = item["desc"].strip()
        sheet = item["sheet"]
        # 归一化
        desc_clean = _normalize_desc(desc)
        # 聚合同一归一化 key 的描述
        if desc_clean not in desc_stats:
            desc_stats[desc_clean] = {"count": 0, "sheets": set(), "sample": desc}
        desc_stats[desc_clean]["count"] += 1
        desc_stats[desc_clean]["sheets"].add(sheet)

    # 按频次排序，取前5
    sorted_descs = sorted(desc_stats.items(), key=lambda x: x[1]["count"], reverse=True)[:5]
    parts = _make_subscene_parts({k: v for k, v in sorted_descs})

    base = "\n".join(parts)
    total_in_top = sum(stat["count"] for _, stat in sorted_descs)
    remaining = len(items) - total_in_top
    if remaining > 0:
        base += f"等{remaining}条"
    if secondary_tags:
        base += f"（也涉及：{'、'.join(sorted(secondary_tags)[:3])}）"
    return base


def gen_yaline_summary(items):
    """压实线/实线变道场景细化 — 区分 6 个子场景"""
    sub_scenes_keys = [
        "路口变道压实线",
        "路口前压线/压实线变道",
        "路口后压线",
        "压导流线",
        "压黄实线",
        "实线变道",
    ]
    scenes = {k: {"count": 0, "sheets": set()} for k in sub_scenes_keys}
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
        sheet = item["sheet"]
        matched = False
        for name, kws in patterns:
            if all(kw in desc for kw in kws):
                scenes[name]["count"] += 1
                scenes[name]["sheets"].add(sheet)
                matched = True
                break
        if not matched:
            scenes["实线变道"]["count"] += 1
            scenes["实线变道"]["sheets"].add(sheet)
    parts = _make_subscene_parts(scenes)
    if not parts:
        return "压实线/实线变道问题"
    return "\n".join(parts)