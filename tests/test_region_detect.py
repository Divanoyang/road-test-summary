# -*- coding: utf-8 -*-
"""区域标记检测回归测试。"""
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from references.region_detect import auto_detect_regions, get_region


class TestAutoDetect(unittest.TestCase):
    def test_mixed_markers(self):
        rows = [
            ({"region_marker": "城区"}, 18, "10:23", "右转速度过慢"),
            ({"region_marker": ""}, 19, "10:25", "异常点刹"),
            ({"region_marker": "高速"}, 20, "10:31", "跟慢车"),
        ]
        self.assertEqual(auto_detect_regions(rows), [(18, 19, "城区"), (20, 20, "高速")])

    def test_gaotai_kuaisulu_is_gaosu(self):
        rows = [
            ({"region_marker": "高架/快速路"}, 18, "", ""),
            ({"region_marker": ""}, 19, "", "问题描述"),
        ]
        self.assertEqual(auto_detect_regions(rows)[0][2], "高速")

    def test_no_markers_returns_empty(self):
        rows = [({"region_marker": ""}, 18, "10:00", "无标记数据")]
        self.assertEqual(auto_detect_regions(rows), [])

    def test_marker_after_data_returns_none(self):
        rows = [
            ({"region_marker": ""}, 18, "10:00", "标记前数据"),
            ({"region_marker": "城区"}, 19, "", ""),
        ]
        # auto_detect_regions 会打印含 emoji 的告警，GBK 管道下会触发 UnicodeEncodeError，
        # 用 StringIO 隔离控制台编码，保证测试与代码页无关
        with mock.patch("sys.stdout", new=io.StringIO()):
            self.assertIsNone(auto_detect_regions(rows))


class TestGetRegion(unittest.TestCase):
    def test_boundary(self):
        regions = [(18, 19, "城区"), (20, 25, "高速")]
        self.assertEqual(get_region(19, regions), "城区")
        self.assertEqual(get_region(20, regions), "高速")
        self.assertIsNone(get_region(17, regions))
        self.assertIsNone(get_region(26, regions))


if __name__ == "__main__":
    unittest.main()
