# Source Generated with Decompyle++
# File: deepscan.pyc (Python 3.12)

__doc__ = '深度扫描：按"目录名"在系统盘里找同一软件装/落在别处的目录。\n\n为什么需要它\n------------\n常规扫描只在几个已知落脚点（%ProgramData%、%AppData%、Program Files 等）里\n按名字碰一碰。但流氓软件经常装到非常规位置，例如：\n\n    D:\\我的软件\\Ludashi\n    C:\\Users\\xxx\\Downloads\\Ludashi_setup\\Ludashi\n\n这类目录"已知落脚点"里都找不到，只能全盘扫。\n\n为什么不默认开\n--------------\n全盘遍历即使只走目录也慢（几十万次 syscall）。真机上通常 10~40 秒，\n老机器或机械盘上可能更久。所以：\n  · 默认关闭，由用户在界面里勾选；\n  · 有硬性时间预算（默认 45 秒），到点就停并如实标注"未扫完"；\n  · 只扫系统盘（数据盘没有安装目录，移动硬盘随时可能拔）；\n  · 跳过 WinSxS 这类"巨大且绝不可能有安装目录"的地方。\n\n判定口径\n--------\n只按**目录名精确匹配**（大小写不敏感），不做模糊匹配。\n深度扫描本来就慢，如果再放宽成模糊匹配，误报会成倍增加 ——\n而误报的代价是"多删一个目录"，这在给别人清电脑时是不可接受的。\n'
from __future__ import annotations
import os
import time
from typing import Callable, Optional
import scanner
import winenv
SKIP_LEAF = {
    '.git',
    '$recycle.bin',
    'microsoft.net',
    'system volume information',
    'temp',
    'winsxs',
    'assembly',
    'perflogs',
    'recovery',
    'installer',
    'servicing',
    'driverstore',
    'node_modules'}
SKIP_TOP = {
    '$windows.~bt',
    '$windows.~ws',
    'windows',
    'programdata'}
DEFAULT_BUDGET_SECONDS = 45
DEFAULT_MAX_DIRS = 200000
DEFAULT_MAX_DEPTH = 8

def collect_dir_names(target_dir = None, signatures = None):
    '''算出"要拿哪些目录名去比对"。

    来源有三处，全部去重保序：
      1) 特征库里该软件的 dir_names / data_dir_names
      2) 目标目录自己的名字（装在别处的同名目录，十有八九就是它）
      3) 目标目录名去掉版本号后的形式（如 Ludashi6 -> ludashi）
    '''
    pass
# WARNING: Decompyle incomplete


def _should_skip_dir(name = None, depth = None):
    low = name.lower()
    if low in SKIP_LEAF:
        return True
    if depth == 0 and low in SKIP_TOP:
        return True
    return False


def find_related_dirs(target_dir, signatures, roots, budget_seconds = None, max_dirs = None, max_depth = None, progress = (None, DEFAULT_BUDGET_SECONDS, DEFAULT_MAX_DIRS, DEFAULT_MAX_DEPTH, None, None), cancel = ('target_dir', 'str', 'signatures', 'dict', 'roots', 'Optional[list]', 'budget_seconds', 'float', 'max_dirs', 'int', 'max_depth', 'int', 'progress', 'Optional[Callable[[str], None]]', 'cancel', 'Optional[Callable[[], bool]]', 'return', 'dict')):
    '''全盘找同名目录。返回 dict：

        findings  —— 与常规扫描同构的 Finding 列表（category="related"）
        visited   —— 实际查看了多少个目录
        elapsed   —— 用时（秒）
        truncated —— 是否因为超时/超量/被取消而提前结束
        reason    —— 提前结束的原因（给界面显示，别让用户以为"扫完了没问题"）

    为什么返回 dict 而不是直接返回 findings：
    "扫完了没找到" 和 "没扫完就停了" 是两个完全不同的结论，
    界面必须能区分它们，否则会给出虚假的安全感。
    '''
    pass
# WARNING: Decompyle incomplete

# WARNING: Decompyle incomplete
