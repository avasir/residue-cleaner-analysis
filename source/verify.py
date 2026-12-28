# Source Generated with Decompyle++
# File: verify.pyc (Python 3.12)

'''清理后复检：再扫一遍，回答"到底清干净了没有"。

为什么这件事必须单独做
----------------------
清理报告记录的是"我做了什么"（删了 N 个文件、停了 M 个服务），
这跟"现在还剩什么"是两件事。真实的失败长这样：

  · 文件删掉了，但服务被守护进程重新装回来了
  · 注册表值清了，但软件下次启动又写回去
  · 目录删了，但 %ProgramData% 下的数据目录还在，一开机又弹出来

用户要的是"彻底消灭"，那就必须有一个**清理之后的独立检查**给出结论，
而不是让用户自己再去翻一遍。

三档结论（刻意做成三档而不是"通过/失败"两档）
--------------------------------------------
  clean    —— 目录已不存在，且没有任何残留项。这是真正的"干净"。
  almost   —— 目录没了，但还有若干注册表/计划任务/关联目录残留。
              多数情况下无害（启动项指向一个不存在的路径，系统会忽略），
              但"彻底"两个字没做到，得如实说。
  residual —— 目标目录还在（哪怕只剩空目录）。这说明清理被挡住了，
              通常是驱动还在锁文件，需要重启或进安全模式再来一次。

重启后核销
----------
清理完如果需要重启，会往 pending_verify.json 记一笔（目标目录 + 当时的开机时长）。
下次程序启动时，如果发现"当前开机时长比记录的小"，说明中间重启过 ——
此时自动复检一次，把"重启后那些登记删除的文件真的没了吗"这个答案给出来。
这是整个流程的最后一环，不做的话用户永远不知道重启有没有生效。
'''
from __future__ import annotations
import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Callable, Optional
import scanner
import winenv
STATE_FILENAME = 'pending_verify.json'
VERDICT_CLEAN = 'clean'
VERDICT_ALMOST = 'almost'
VERDICT_RESIDUAL = 'residual'
VERDICT_TEXT = {
    VERDICT_RESIDUAL: '仍有残留：目标目录还在，清理被挡住了',
    VERDICT_ALMOST: '基本清除：目录已删除，但仍有少量残留项',
    VERDICT_CLEAN: '彻底清除：目标目录已不存在，未发现任何残留' }
VerifyResult = <NODE:12>()

def _judge(target_exists = None, residual_count = None, residual_files = dataclass):
    '''把"目录在不在 + 还剩多少项"翻译成三档结论。

    注意 target_exists 时哪怕文件数为 0 也算 residual：
    空目录还在，说明"彻底删掉这个文件夹"这个最初的需求没达成。
    '''
    if target_exists:
        return VERDICT_RESIDUAL
    if None or residual_files:
        return VERDICT_ALMOST


def verify(target_dir = None, signatures = None, progress = None, deep = (None, None, False)):
    '''对目标目录做一次独立复检（只读）。'''
    started = time.time()
    result = VerifyResult(target_dir = target_dir, deep = deep)
# WARNING: Decompyle incomplete


def state_path():
    return os.path.join(scanner.app_dir(), STATE_FILENAME)


def save_pending(target_dir, need_reboot = None, note = None, self_healing = None, regrown = (True, '', False, None, 0), watch_seconds = ('target_dir', 'str', 'need_reboot', 'bool', 'note', 'str', 'self_healing', 'bool', 'watch_seconds', 'float', 'return', 'str')):
    '''记录"这次清理还需要重启后核销"。返回写入的路径（失败时空串）。

    存 uptime_seconds 是关键：判断"有没有重启过"靠比较开机时长，
    而不是比较时间戳 —— 用户完全可能清理完过两小时才重启，用时间差不靠谱。

    自愈信息也一并存：如果清理时发现东西被重新创建，
    重启后这次复查就更重要（守护任务可能已经把它装回来了），
    下次启动时提示的语气要不一样。
    '''
    if not watch_seconds:
        watch_seconds
    if not regrown:
        regrown
# WARNING: Decompyle incomplete


def load_pending():
    '''读上次的清理记录；没有或读坏了都返回 None（绝不因此让程序起不来）。'''
    pass
# WARNING: Decompyle incomplete


def clear_pending():
    
    try:
        os.remove(state_path())
        return None
    except OSError:
        return None



def rebooted_since(state = None, margin = None):
    '''判断记录之后系统是否重启过。

    判据：当前开机时长 < 记录时的开机时长。
    开机时长只会单调增，只有重启会把它清零，所以这个比较是可靠的。
    留 margin 是为了避开两次读取之间的正常误差。
    '''
    if not state:
        return False
    
    try:
        if not state.get('uptime_seconds', 0):
            state.get('uptime_seconds', 0)
        recorded = float(0)
        if recorded <= 0:
            return False
        return winenv.uptime_seconds() < recorded - margin
    except (TypeError, ValueError):
        return False



def pending_after_reboot():
    '''启动时调用：如果有一笔"待核销"的记录且系统重启过，返回它。'''
    state = load_pending()
    if state and rebooted_since(state):
        return state


def write_report(result = None, base_dir = None):
    '''把复检结果写成 txt + json，返回 (txt 路径, 错误信息)。'''
    if not base_dir:
        base_dir
    target_dir = os.path.join(scanner.app_dir(), 'backups')
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    
    try:
        os.makedirs(target_dir, exist_ok = True)
        txt_path = os.path.join(target_dir, f'''verify_{stamp}.txt''')
        json_path = os.path.join(target_dir, f'''verify_{stamp}.json''')
        
        try:
            fh = open(json_path, 'w', encoding = 'utf-8')
            json.dump(result.to_dict(), fh, ensure_ascii = False, indent = 2)
            
            try:
                None(None, None)
                fh = open(txt_path, 'w', encoding = 'utf-8')
                fh.write('残留清理工具 · 清理后复检报告\n')
                fh.write(f'''生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n''')
                fh.write(f'''结论：{result.verdict_text}\n''')
                fh.write('------------------------------------------------------------\n')
                for line in result.summary_lines():
                    fh.write(line + '\n')
                if result.findings:
                    fh.write('\n[残留明细]\n')
                    for item in result.findings:
                        fh.write(f'''  · [{category_label(item.category)}] {item.name}\n''')
                        fh.write(f'''      {item.detail}\n''')
                        fh.write(f'''      依据：{item.reason}\n''')
                if result.errors:
                    fh.write('\n[复检过程中的错误]\n')
                    for err in result.errors:
                        fh.write(f'''  {err}\n''')
                    
                    try:
                        None(None, None)
                        result.report_file = txt_path
                        return (txt_path, '')
                        except OSError:
                            exc = None
                            del exc
                            return None
                            None = 
                            del exc
                        with None:
                            if not None:
                                pass
                        
                        try:
                            continue
                            with None:
                                if not None:
                                    pass
                            
                            try:
                                continue
                            except OSError:
                                exc = None
                                del exc
                                return None
                                None = 
                                del exc







_CATEGORY_LABELS = {
    'process': '进程',
    'service': '服务',
    'driver': '驱动',
    'driver_file': '驱动文件',
    'task': '计划任务',
    'registry': '注册表',
    'startup': '启动项',
    'related': '关联目录' }

def category_label(category = None):
    '''把英文分类名翻成中文，给界面和报告用（两边共用一份，避免文案不一致）。'''
    return _CATEGORY_LABELS.get(category, category)

