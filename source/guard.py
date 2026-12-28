# Source Generated with Decompyle++
# File: guard.pyc (Python 3.12)

'''自愈检测与对抗（guard.py）。

要解决的问题
------------
有些软件删掉之后会"自己长回来"：
  - 计划任务每 5 分钟检查一次，发现主程序不在就重新装一遍
  - 服务失败自动重启（FailureActions），或者两个服务互相拉起
  - 开机/登录时由启动项把整套东西恢复

这类残留的表现是"当时删干净了，重启后又有了"，而不是"删不掉"。
所以光靠"删得更狠"没用 —— 必须先找到**谁在重建**，把重建的源头断掉。

本模块只干两件事
----------------
1. 识别（analyze_*）：从计划任务 XML、服务 FailureActions 里读出"这是不是守护机制"。
   纯读，不碰系统。
2. 观察（watch）：清理完成后盯一段时间，看哪些已删除的项重新出现，以及**多久之后**出现。
   - 几秒内复活  → 有进程在守，源头没断
   - 只有重启后才有 → 是开机自启型（Run 键 / 服务 / BootTrigger 任务）

为什么"用清单定向复查"而不是"重新全量扫描"
--------------------------------------------
全量扫注册表要 20 秒，观察期每秒一次根本做不到。
但清理清单是已知的、有限的（通常几十项），逐项查"它还在不在"只要毫秒级。
所以观察期用的是清理清单，不是全盘重扫 —— 快，而且比对是针对性的。
'''
import os
import re
import struct
import time
import winreg
GUARDIAN_INTERVAL_SECONDS = 1800
SC_ACTION_NONE = 0
SC_ACTION_RESTART = 1
SC_ACTION_REBOOT = 2
SC_ACTION_RUN_COMMAND = 3
_ACTION_TEXT = {
    SC_ACTION_RUN_COMMAND: '服务失败后执行命令',
    SC_ACTION_REBOOT: '服务失败后重启电脑',
    SC_ACTION_RESTART: '服务失败后自动重启' }
SERVICE_KEY_ROOT = 'SYSTEM\\CurrentControlSet\\Services'
_DURATION_RE = re.compile('P(?:(\\d+)D)?(?:T(?:(\\d+)H)?(?:(\\d+)M)?(?:(\\d+(?:\\.\\d+)?)S)?)?', re.IGNORECASE)

def parse_iso_duration(text = None):
    '''把 ISO8601 时长（PT5M / PT1H30M / P1D）转成秒；解析不了返回 None。'''
    if not text:
        return None
    match = _DURATION_RE.fullmatch(text.strip())
    if not match:
        return None
    (days, hours, minutes, seconds) = match.groups()
    total = 0
    if days:
        total += int(days) * 86400
    if hours:
        total += int(hours) * 3600
    if minutes:
        total += int(minutes) * 60
    if seconds:
        total += float(seconds)
    return total


def _xml_tag(text = None, tag = None):
    '''取第一个 <tag>...</tag> 的内容（命名空间前缀无关）。'''
    match = re.search(f'''<(?:\\w+:)?{tag}>(.*?)</(?:\\w+:)?{tag}>''', text, re.S | re.I)
    if match:
        return match.group(1).strip()


def _xml_block(text = None, tag = None):
    '''取第一个 <tag>...</tag> 整块（含标签）。'''
    match = re.search(f'''<(?:\\w+:)?{tag}>.*?</(?:\\w+:)?{tag}>''', text, re.S | re.I)
    if match:
        return match.group(0)


def analyze_task_xml(xml_text = None):
    '''判断一个计划任务是不是"守护型"，并且分出强弱。

    返回 {"guardian": bool, "level": "strong"|"weak"|"none",
          "reason": str, "reasons": [...], "interval_seconds": int|None, "disabled": bool}

    为什么必须分强弱：
      把"每天检查一次更新"也叫"会自愈"，几乎所有软件都会被标红，
      用户会直接忽略这个提示 —— 报警泛滥等于没有报警。
      真正致命的是**几分钟一次**的轮询：它会在清理过程中就把东西装回来。

      强（立刻会重建）：重复间隔 ≤ 30 分钟、开机触发、登录触发、每小时触发、动作是安装
      弱（隔一段时间才恢复）：每 N 天触发
    '''
    info = {
        'guardian': False,
        'level': 'none',
        'reason': '',
        'reasons': [],
        'interval_seconds': None,
        'disabled': False }
    if not xml_text:
        return info
    if not _xml_block(xml_text, 'Settings'):
        _xml_block(xml_text, 'Settings')
    enabled_text = None('', 'Enabled')
    if enabled_text and enabled_text.lower() == 'false':
        info['disabled'] = True
    strong = []
    weak = []
    repetition = _xml_block(xml_text, 'Repetition')
# WARNING: Decompyle incomplete


def _human_seconds(seconds = None):
    if seconds < 60:
        return f'''{int(seconds)} 秒'''
    if None < 3600:
        return f'''{seconds / 60:.0f} 分钟'''
    if None < 86400:
        return f'''{seconds / 3600:.1f} 小时'''
    return f'''{None / 86400:.1f} 天'''


def read_failure_actions(service_name = None, root = None, hive = None):
    '''读服务的失败恢复配置。

    返回 {"restart": bool, "reason": str, "actions": [(类型说明, 延迟秒)]}

    为什么读注册表而不是调 QueryServiceConfig2：
      少一次 API 调用、不受服务句柄权限影响，而且能读到"服务已被标记删除但配置还在"的情况。

    root / hive 可注入：测试要在自己的临时键下造数据，
    绝不能往真实的 Services 键里写东西（那会凭空多出一个坏服务）。

    二进制布局（SERVICE_FAILURE_ACTIONS 的注册表形态）：
      DWORD dwResetPeriod
      DWORD lpRebootMsg   （偏移量，0 表示没有）
      DWORD lpCommand     （偏移量，0 表示没有）
      DWORD cActions
      之后每 8 字节一个 SC_ACTION：DWORD type + DWORD delay_ms
    '''
    pass
# WARNING: Decompyle incomplete


class WatchResult:
    '''观察期的结论。'''
    
    def __init__(self = None, seconds = None):
        self.seconds = seconds
        self.rounds = 0
        self.checked = 0
        self.regrown = []
        self.errors = []

    self_healing = (lambda self = None: bool(self.regrown))()
    
    def by_kind(self = None):
        grouped = { }
        for item in self.regrown:
            grouped.setdefault(item['kind'], []).append(item)
        return grouped



def _path_exists(path = None):
    
    try:
        return os.path.exists(path)
    except OSError:
        return False



def _service_exists(name = None):
    '''服务是否还在（只读探测，不需要管理员）。'''
    import ctypes
    wintypes = wintypes
    import ctypes
    advapi32 = ctypes.WinDLL('advapi32', use_last_error = True)
    advapi32.OpenSCManagerW.restype = wintypes.HANDLE
    advapi32.OpenServiceW.restype = wintypes.HANDLE
    advapi32.OpenServiceW.argtypes = [
        wintypes.HANDLE,
        wintypes.LPCWSTR,
        wintypes.DWORD]
    scm = advapi32.OpenSCManagerW(None, None, 1)
    if not scm:
        return False
    
    try:
        handle = advapi32.OpenServiceW(scm, name, 1)
        if handle:
            advapi32.CloseServiceHandle(handle)
            advapi32.CloseServiceHandle(scm)
            return True
        advapi32.CloseServiceHandle(scm)
        return False
    except:
        advapi32.CloseServiceHandle(scm)



def _registry_item_exists(hive_name = None, subkey = None, value_name = None, scope = ('hive_name', str, 'subkey', str, 'scope', str, 'return', bool)):
    hives = {
        'HKEY_LOCAL_MACHINE': winreg.HKEY_LOCAL_MACHINE,
        'HKEY_CURRENT_USER': winreg.HKEY_CURRENT_USER }
    hive = hives.get(hive_name)
# WARNING: Decompyle incomplete


def build_watch_list(target_dir = None, findings = None, extra_dirs = None, process_checker = (None, None)):
    '''把"清理清单"转成"应该已经不存在的项"清单。

    每一项是 (kind, name, checker)，checker 返回 True 表示"它又回来了"。
    这样观察期只查这些已知项，不重扫全盘，毫秒级完成。

    process_checker：由调用方注入的"目标目录里是否又有进程在跑"探测器。
    为什么从这里注入而不是本模块自己 import scanner：
      会形成 guard <-> scanner 的循环导入。注入更干净。
    '''
    items = []
    seen = set()
    if not extra_dirs:
        extra_dirs
    for path in [
        target_dir] + list([]):
        if not path:
            continue
        if not path not in seen:
            continue
        seen.add(path)
        items.append(('目录', path, (lambda p = (path,): _path_exists(p))))
# WARNING: Decompyle incomplete


def watch(watch_items, seconds = None, interval = None, on_tick = None, cancel = (20, 1, None, None, None), assume_absent = ('watch_items', list, 'seconds', float, 'interval', float, 'return', WatchResult)):
    '''盯一段时间，记录哪些项重新出现了、是第几秒出现的。

    为什么记录"第几秒"：
      3 秒内复活   → 一定有进程在盯着，重装脚本正在跑
      20 秒左右复活 → 定时任务到了
      一直没复活、重启后才有 → 开机自启型，需要断服务/Run 键
    这个时间差是判断源头类型的最直接线索，比猜有用。
    '''
    pass
# WARNING: Decompyle incomplete

