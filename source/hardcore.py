# Source Generated with Decompyle++
# File: hardcore.pyc (Python 3.12)

__doc__ = '攻坚层（hardcore）：给"删不掉"的东西补上第二、第三把刀。\n\n为什么需要单独一层\n------------------\n一级清理用的都是"正常手段"：os.remove / winreg.DeleteKey。\n正常手段失败时，真实原因只有三类，而且处理顺序是固定的：\n\n    ① 权限不够   —— ACL 里没有 DELETE 权限，或属主是 TrustedInstaller / SYSTEM\n    ② 属性不对   —— 只读 / 系统 / 隐藏属性，路径超过 260（MAX_PATH）\n    ③ 被占用     —— 进程或内核驱动还握着句柄，这个改权限也没用\n\n顺序必须是 ① ② 再 ③：权限和属性是"我们能直接改的"，改完往往就删掉了；\n而"被占用"只能先查清是谁占着，实在结束不了才登记重启删除。\n如果反过来先当作"被占用"，就会把一堆本来能删的东西统统推到重启后，\n用户重启完发现还在，体验就是"这工具没用"。\n\n对外只暴露三个删除函数 + 一个诊断函数，返回值统一是 DeleteResult，\n调用方不需要知道内部用了哪把刀，只需要看 ok / method / detail。\n'
from __future__ import annotations
import ctypes
import os
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Optional
if os.name != 'nt':
    raise RuntimeError('hardcore 仅支持 Windows')
kernel32 = ctypes.WinDLL('kernel32', use_last_error = True)
advapi32 = ctypes.WinDLL('advapi32', use_last_error = True)
# WARNING: Decompyle incomplete
