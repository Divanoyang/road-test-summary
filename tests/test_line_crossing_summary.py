# -*- coding: utf-8 -*-
"""摘要归一化回归测试（保留数值/方向/路段名）。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from references.line_crossing_summary import gen_summary, gen_rich_summary


class TestRichSummary(unittest.TestCase):
    def test_preserves_numbers(self):
        s = gen_rich_summary([{"desc": "弯道+下坡+小豁口70跑42", "sheet": "CA079"}])
        self.assertIn("70跑42", s)

    def test_empty_items(self):
        self.assertEqual(gen_rich_summary([]), "（无数据）")

    def test_none_desc(self):
        self.assertEqual(gen_rich_summary([{"desc": None, "sheet": "X"}]), "（无有效描述）")

    def test_top8_plus_remaining(self):
        items = [{"desc": "不达限速%d" % i, "sheet": "A"} for i in range(10)]
        s = gen_rich_summary(items)
        self.assertIn("等其他", s)


class TestYalineSummary(unittest.TestCase):
    def test_subscenes(self):
        items = [
            {"desc": "路口变道压实线", "sheet": "A"},
            {"desc": "压黄实线", "sheet": "A"},
        ]
        s = gen_summary(items, "压实线/实线变道")
        self.assertIn("路口变道压实线", s)
        self.assertIn("压黄实线", s)


if __name__ == "__main__":
    unittest.main()
