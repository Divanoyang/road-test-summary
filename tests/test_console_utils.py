# -*- coding: utf-8 -*-
"""控制台编码保护测试。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from references.console_utils import ensure_utf8_stdio


class TestEnsureUtf8Stdio(unittest.TestCase):
    def test_idempotent_and_safe(self):
        # 连续调用两次不应抛异常（幂等，且对流不支持 reconfigure 的场景静默跳过）
        ensure_utf8_stdio()
        ensure_utf8_stdio()


if __name__ == "__main__":
    unittest.main()
