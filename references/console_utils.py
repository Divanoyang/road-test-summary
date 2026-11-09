# -*- coding: utf-8 -*-
"""控制台输出编码保护。

Windows 中文系统下，stdout 被管道/重定向时 Python 默认用 GBK 编码输出，
代码里的 emoji print（⚠️ ✅ 📡 等）会触发 UnicodeEncodeError 直接崩掉。
入口函数统一调用 ensure_utf8_stdio() 把 stdout/stderr 重配为 UTF-8：
- 管道/重定向（AI 子进程最常见）：输出 UTF-8，读取方可直接解析
- 交互式 Windows 控制台：Python 3.6+ 本身就是 UTF-8，行为不变
- 流不支持 reconfigure（如测试替身）：静默跳过，不影响调用方
"""
import sys


def ensure_utf8_stdio():
    """幂等；尽可能把 sys.stdout / sys.stderr 切到 UTF-8，失败静默跳过。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not reconfigure:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
