# Source Generated with Decompyle++
# File: scanner.pyc (Python 3.12)

'''扫描引擎（只读）：找出系统里所有与目标目录相关的东西。

设计原则
--------
1) 不依赖软件名字 —— 核心判据只有一条：某个东西的"落地路径"是否位于目标目录内。
   这样即使从没见过鲁大师，也能把它揪出来；换成别的流氓软件照样能用。
2) 特征库只做兜底 —— 补"文件不在主目录里"的漏网之鱼（典型是锁文件的驱动）。
3) 本文件全程只读 —— 不出现任何写入/删除动作。"先体检、再动手"是这类工具的安全底线。
'''
from __future__ import annotations
import ctypes
import json
import os
import re
import sys
import time
import winreg
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from typing import Callable, Iterable, Optional
import guard
if os.name != 'nt':
    raise RuntimeError('本工具仅支持 Windows')
kernel32 = ctypes.WinDLL('kernel32', use_last_error = True)
TH32CS_SNAPPROCESS = 2
PROCESS_QUERY_LIMITED_INFORMATION = 4096
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
MAX_PATH = 260

class PROCESSENTRY32W(ctypes.Structure):
    '''进程快照结构体。

    坑：th32DefaultHeapID 按指针宽度对齐，64 位下必须用 c_void_p。
    网上很多示例照抄 32 位写法用 POINTER(c_ulong)，会导致结构体错位、
    后面所有字段（包括 szExeFile）全部读错——这是最隐蔽的一个坑。
    '''
    _fields_ = [
        ('dwSize', wintypes.DWORD),
        ('cntUsage', wintypes.DWORD),
        ('th32ProcessID', wintypes.DWORD),
        ('th32DefaultHeapID', ctypes.c_void_p),
        ('th32ModuleID', wintypes.DWORD),
        ('cntThreads', wintypes.DWORD),
        ('th32ParentProcessID', wintypes.DWORD),
        ('pcPriClassBase', ctypes.c_long),
        ('dwFlags', wintypes.DWORD),
        ('szExeFile', wintypes.WCHAR * MAX_PATH)]

kernel32.CreateToolhelp32Snapshot.argtypes = [
    wintypes.DWORD,
    wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [
    wintypes.DWORD,
    wintypes.BOOL,
    wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [
    wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

def _process_image_path(pid = None):
    '''取某个进程的 exe 完整路径；系统保护进程取不到，返回 None。'''
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            if not buffer.value:
                buffer.value
            kernel32.CloseHandle(handle)
            return None
        kernel32.CloseHandle(handle)
        return None
    except:
        kernel32.CloseHandle(handle)



def iter_processes():
    '''产出 (pid, 进程名, 完整路径)。'''
    pass
# WARNING: Decompyle incomplete

_STRIP_CHARS = ' \t"\''
_NT_PREFIXES = ('\\??\\', '\\\\?\\', '\\\\.\\')

def strip_path_prefixes(path = None):
    '''剥掉路径最前面的 NT 命名空间噪声。

    为什么必须做（这是在真实驱动上实测发现的，不是纸上推演）：
      内核驱动的 ImagePath 在注册表里会被 SCM 自动加上对象管理器前缀，实际存成
          \\??\\C:\\Windows\\System32\\drivers\\LdsLite.sys
      长路径场景还会碰到 \\\\?\\ 前缀。
      不剥掉的话，"驱动路径"和"目标目录"永远比不出包含关系 ——
      结果是：**真实驱动一个都扫不出来**，而驱动正是文件删不掉、杀了又回来的根。
    '''
    if not path:
        path
    text = str('').strip()
    for prefix in _NT_PREFIXES:
        if not text.startswith(prefix):
            continue
        
        return _NT_PREFIXES, text[len(prefix):]
    return text


def normalize_path(path = None):
    '''把各种写法的路径统一成「小写 + 反斜杠 + 无尾部反斜杠」。

    必须处理的情况：
      - 注册表里常见 %ProgramFiles% 这类环境变量（不展开的话比对全都不中）
      - 服务 ImagePath 常把路径用引号包起来
      - 正斜杠与反斜杠混用
      - 内核驱动会带 \\??\\ 这类 NT 前缀（这个坑最隐蔽，见 strip_path_prefixes）
    '''
    if not path:
        return ''
    raw = os.path.expandvars(str(path)).replace('/', '\\').strip(_STRIP_CHARS)
    raw = strip_path_prefixes(raw)
    is_unc = raw.startswith('\\\\')
    raw = re.sub('\\\\{2,}', '\\\\', raw)
    if not is_unc and raw.startswith('\\\\'):
        raw = '\\' + raw
    return raw.rstrip('\\').lower()


def is_inside(candidate = None, target_norm = None):
    '''判断 candidate 就是目标目录本身、或位于它内部。

    不能图省事用 `in`：必须卡住目录边界，
    否则 C:\\Program Files\\Ludashi 会误匹配 C:\\Program Files\\Ludashi2。
    '''
    if not candidate or target_norm:
        return False
    cand = normalize_path(candidate)
    if not cand == target_norm:
        cand == target_norm
    return cand.startswith(target_norm + '\\')


def contains_path(haystack = None, target_norm = None):
    '''在任意文本（注册表值 / 命令行 / XML）里找目标目录，左右都卡边界。

    这是整个工具里最容易被误报的地方，所以左右都要卡：
      - 左边界：防止 notC:\\X\\Ludashi 里的 C:\\X\\Ludashi 被算中
      - 右边界：防止 C:\\X\\Ludashi2 被算中
    '''
    if not haystack or target_norm:
        return False
    text = os.path.expandvars(str(haystack)).replace('/', '\\').lower()
    start = 0
    idx = text.find(target_norm, start)
    if idx < 0:
        return False
    if not idx == 0:
        idx == 0
        if not text[idx - 1].isalnum():
            text[idx - 1].isalnum()
    before_ok = not (text[idx - 1] in '._-')
    end = idx + len(target_norm)
    if not end >= len(text):
        end >= len(text)
    after_ok = text[end] in '\\ \t"\',;|)】。'
    if before_ok and after_ok:
        return True
    start = idx + 1
    continue

_EXE_RE = re.compile('^(?:\\"([^\\"]+?\\.(?:exe|sys))\\"|([^\\s]+?\\.(?:exe|sys)))\\s', re.IGNORECASE)
_EXE_TAIL_RE = re.compile('^(?:\\"([^\\"]+?\\.(?:exe|sys))\\"|([^\\s]+?\\.(?:exe|sys)))$', re.IGNORECASE)

def extract_exe_path(command_line = None):
    '''从服务 ImagePath / Run 值里剥出真正的可执行文件路径。

    例：
      \'"C:\\Program Files\\Ludashi\\LdsLite.exe" -service\' -> C:\\Program Files\\Ludashi\\LdsLite.exe
      \'System32\\drivers\\LdsLite.sys\'                     -> System32\\drivers\\LdsLite.sys
    '''
    if not command_line:
        return ''
    text = str(command_line).strip()
    for pattern in (_EXE_RE, _EXE_TAIL_RE):
        match = pattern.match(text)
        if not match:
            continue
        if not match.group(1):
            match.group(1)
            if not match.group(2):
                match.group(2)
        
        return (_EXE_RE, _EXE_TAIL_RE), ''
    if text.startswith('"'):
        if end > 0:
            return text[1:end]
        return text.find('"', 1).strip('"')
    return None.split(' ')[0]


def resolve_service_path(image_path = None):
    '''把服务/驱动的 ImagePath 规范成「可以直接拿去比对的绝对路径」。

    注册表里这条值的写法五花八门，实测至少四种：
      C:\\Windows\\System32\\drivers\\x.sys         绝对路径
      \\??\\C:\\Windows\\System32\\drivers\\x.sys    内核驱动（SCM 自动加的对象管理器前缀）
      \\SystemRoot\\System32\\drivers\\x.sys         用变量表示 Windows 目录
      System32\\drivers\\x.sys                      相对 Windows 目录

    后三种如果不展开，按路径反查一律匹配不上。而驱动恰恰是最需要被揪出来的东西，
    所以这里统一收口：剥 NT 前缀 → 剥出 exe/sys → 把相对形式补成绝对路径。

    注意 Windows 目录取自 system_root() 而不是直接读环境变量：
    自测会把 System32 指向沙盒，走这个函数才能跟着一起被重定向。
    '''
    if not image_path:
        image_path
    raw = strip_path_prefixes(os.path.expandvars(str('')))
    exe = extract_exe_path(raw)
    if not exe:
        return ''
    low = exe.lower()
    root = system_root()
    if low.startswith('\\systemroot\\'):
        return os.path.join(root, exe[len('\\SystemRoot\\'):])
    if None.startswith('systemroot\\'):
        return os.path.join(root, exe[len('SystemRoot\\'):])
    if None.startswith('system32\\') or low.startswith('syswow64\\'):
        return os.path.join(root, exe)


def app_dir():
    '''程序所在目录。

    坑：打包成 exe 后 __file__ 指向 PyInstaller 的临时解压目录（_MEIPASS），
    把备份/日志写在那里，程序一退出就被系统清理，等于从来没备份过。
    所以 frozen 状态下必须用 sys.executable 的目录（也就是 exe 所在目录）。
    '''
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return None.path.dirname(os.path.abspath(__file__))


def resource_dir():
    '''随程序一起分发的资源（signatures.json）所在目录。

    打包后资源被解到 _MEIPASS，源码运行时就在脚本旁边。
    '''
    if getattr(sys, 'frozen', False):
        return getattr(sys, '_MEIPASS', app_dir())
    return None.path.dirname(os.path.abspath(__file__))


def system_root():
    '''Windows 目录（System32 的父目录）。

    为什么单拎成一个函数：自测需要把 System32 指向沙盒，
    而**不能**通过改 SystemRoot 环境变量来实现 —— 实测那样会把宿主的
    其它运行时（node 系脚本宿主）一起搞崩，进程会被外部直接杀掉，
    报出来的是"ncrypto::CSPRNG 断言失败"这种和本工具毫无关系的错。
    所以这里留一个可以替换的函数作为注入点，测试替换它即可，环境变量一个都不动。
    '''
    if not os.environ.get('SystemRoot'):
        os.environ.get('SystemRoot')
    return 'C:\\Windows'

Finding = <NODE:12>()
ScanResult = <NODE:12>()
SERVICES_REG_PATH = 'SYSTEM\\CurrentControlSet\\Services'
HIVES = {
    'HKEY_LOCAL_MACHINE': winreg.HKEY_LOCAL_MACHINE,
    'HKEY_CURRENT_USER': winreg.HKEY_CURRENT_USER,
    'HKEY_CLASSES_ROOT': winreg.HKEY_CLASSES_ROOT,
    'HKEY_USERS': winreg.HKEY_USERS }
HIVE_SHORT = {
    'HKEY_LOCAL_MACHINE': 'HKLM',
    'HKEY_CURRENT_USER': 'HKCU',
    'HKEY_CLASSES_ROOT': 'HKCR',
    'HKEY_USERS': 'HKU' }

def _entry_name(item = None):
    '''取一条特征的"名字"。

    特征条目允许两种写法：纯字符串（"ldsvc.exe"），
    或带置信度的字典（{"name": "ldsvc.exe", "confidence": "confirmed"}）。
    统一在这里取名字，以后给特征加字段不用改任何调用方。
    '''
    if isinstance(item, dict):
        return str(item.get('name', '')).strip()
    return None(item).strip()


def _sig_names(signatures = None, key = None):
    '''把特征库里所有 app 的某一类名字汇总成小写集合。'''
    names = set()
    if not signatures:
        signatures
    for app in { }.get('apps', []):
        if not app.get(key, []):
            app.get(key, [])
        for item in []:
            name = _entry_name(item).lower()
            if not name:
                continue
            names.add(name)
    return names


def _sig_list(signatures = None, key = None):
    '''把特征库里某一类名字汇总成有序去重的列表（保序是为了日志可读）。'''
    ordered = []
    if not signatures:
        signatures
    for app in { }.get('apps', []):
        if not app.get(key, []):
            app.get(key, [])
        for item in []:
            name = _entry_name(item)
            if not name:
                continue
            if not name not in ordered:
                continue
            ordered.append(name)
    return ordered


def keyword_hit(text = None, keywords = None):
    '''按"词边界"判断文本里是否出现某个关键字。

    为什么要卡边界：如果直接写 `"lds" in text`，那么 "Builds"、"Fields" 里的
    "lds" 都会被算中，计划任务会被误删。所以：
      - 英文关键字：要求它是独立单词，或某个单词的开头（LDS_Update 切成 lds/update，命中）
      - 中文关键字：中文没有空格分词，直接按子串匹配（鲁大师助手 命中 鲁大师）
    '''
    if not text:
        return False
    low = str(text).lower()
# WARNING: Decompyle incomplete


def match_apps(target_dir = None, signatures = None):
    '''判断"你要清理的这个目录"属于特征库里的哪个软件。

    判据只有一条：目录最后一段的名字命中该软件的 dir_names 或 keywords。
    匹配不到就返回空列表——此时工具退化成纯"按路径反查"，照样能干活，
    只是不会去帮它找这个软件在别处的落地目录。
    '''
    if not target_dir:
        target_dir
    leaf = os.path.basename(os.path.normpath(str(''))).lower()
    if not leaf:
        return []
    matched = None
    if not signatures:
        signatures
    for app in { }.get('apps', []):
        if not app.get('dir_names'):
            app.get('dir_names')
        if not app.get('keywords'):
            app.get('keywords')
        candidates = list([]) + list([])
        for item in candidates:
            name = _entry_name(item).lower()
            if not name:
                continue
            if not name in leaf and leaf in name:
                continue
            matched.append(app)
            candidates
    return matched


def scan_processes(target_norm = None, signatures = None):
    '''扫描 1/5：进程。

    两条判定：
      A. 进程的 exe 路径在目标目录内（主判据，不依赖名字）
      B. 进程名命中特征库（兜底，处理文件装在别处的情况）
    '''
    findings = []
    known_procs = _sig_names(signatures, 'process_names')
    for pid, exe, path in iter_processes():
        if pid == os.getpid():
            continue
        if bool(path):
            bool(path)
        hit_path = is_inside(path, target_norm)
        hit_name = exe.lower() in known_procs
        if not hit_path and hit_name:
            continue
        if not path:
            path
        if not path:
            path
        findings.append(Finding(category = 'process', name = exe, detail = f'''PID {pid}  {'(路径不可读)'}''', reason = reason, payload = {
            'pid': pid,
            'name': exe,
            'path': '' }))
    return findings


def scan_services(target_norm = None, signatures = None):
    '''扫描 2/5：服务与内核驱动。

    为什么直接读注册表而不调 EnumServicesStatusEx：
    ImagePath 本来就在注册表里，读一次就能判定，省掉一层 API 编组。
    驱动是"文件删不掉、杀了又回来"的根，必须优先处理。
    '''
    findings = []
    known_services = _sig_names(signatures, 'service_names')
# WARNING: Decompyle incomplete


def scan_tasks(target_norm = None, signatures = None):
    '''扫描 3/5：计划任务。

    直接翻 C:\\Windows\\System32\\Tasks 下的 XML 文件，而不是调 schtasks：
    省掉一次进程启动，而且能顺便把 XML 内容一起看。
    计划任务多是把删掉的东西再装回来，属于"断回路"的关键一环。
    '''
    findings = []
    known_tasks = _sig_names(signatures, 'task_names')
    keywords = _sig_list(signatures, 'keywords')
    tasks_dir = os.path.join(system_root(), 'System32', 'Tasks')
    if not os.path.isdir(tasks_dir):
        return findings
    for root_dir, _dirs, files in None.walk(tasks_dir):
        for filename in files:
            full = os.path.join(root_dir, filename)
            rel = os.path.relpath(full, tasks_dir)
            task_name = '\\' + rel.replace('/', '\\')
            hit_xml = False
            content = ''
            fh = open(full, 'r', encoding = 'utf-16', errors = 'ignore')
            content = fh.read()
            None(None, None)
            hit_xml = contains_path(content, target_norm)
            base = os.path.splitext(filename)[0]
            if not base.lower() in known_tasks:
                base.lower() in known_tasks
                if not keyword_hit(base, known_tasks):
                    keyword_hit(base, known_tasks)
            hit_name = keyword_hit(base, keywords)
            if not hit_xml and hit_name:
                continue
            reason = '任务动作指向目标目录' if hit_xml else '任务名命中特征库（弱判据，务必确认）'
            task_info = guard.analyze_task_xml(content)
            if task_info['guardian']:
                reason += f'''【会自愈】{task_info['reason']}'''
            elif task_info['level'] == 'weak':
                reason += f'''【定时恢复】{task_info['reason']}'''
            findings.append(Finding(category = 'task', name = task_name, detail = f'''定义文件: {full}''', reason = reason, payload = {
                'task_name': task_name,
                'task_file': full,
                'guardian': task_info['guardian'],
                'guard_level': task_info['level'],
                'guard_reason': task_info['reason'],
                'interval_seconds': task_info['interval_seconds'] }))
    return findings
    with None:
        if not None:
            pass
    continue
    except OSError:
        continue

REG_SCAN_ROOTS = [
    ('HKEY_LOCAL_MACHINE', 'SOFTWARE'),
    ('HKEY_CURRENT_USER', 'SOFTWARE')]

def _decode_value(value = None, value_type = None):
    '''把注册表值转成可读文本，供匹配和展示。'''
    
    try:
        if value_type == winreg.REG_BINARY:
            if isinstance(value, bytes):
                return value.hex()
            return None(value)
        if None(value, (list, tuple)):
            return (lambda .0: pass# WARNING: Decompyle incomplete
)(value())
        return None(value)
    except Exception:
        return ''



def _cheap_contains(value = None, needle = None):
    '''极廉价的预筛：文本里连"目录名"都没出现，就不必跑完整的路径匹配。

    为什么值得单独做这一层：HKLM\\SOFTWARE 下有 50 万个键、140 万个值，
    每个值都走一遍 expandvars + 反斜杠替换 + 大小写转换 + 左右边界判断，
    光这一项就要 5 秒以上。而目录名（比如 ludashi）在绝大多数值里根本不出现，
    用 C 层的 `in` 过一遍就能筛掉 99%，只在真正可能命中的值上做完整判断。

    安全性：目录名是完整路径的子串（c:\\x\\ludashi 一定包含 ludashi），
    所以"筛掉"不会漏；拿不准的类型一律返回 True，宁可慢也不能漏。
    '''
    pass
# WARNING: Decompyle incomplete


def _walk_registry(hive_name, subkey, target_norm = None, out = None, stats = None, needle = ('', None), tick = ('hive_name', 'str', 'subkey', 'str', 'target_norm', 'str', 'out', 'list', 'stats', 'dict', 'needle', 'str', 'tick', 'Optional[Callable]', 'return', 'None')):
    '''递归遍历一个注册表分支，收集命中项。

    坑与对策：
      - 权限不足的键会直接抛 OSError，必须逐个 try 掉，否则整个扫描中断
      - 键数量非常多，靠 stats["scanned"] 计数让界面能显示进度
      - needle / tick 是可选的性能与体验参数：needle 做廉价预筛，
        tick 由外层做进度节流（每扫一个键调一次，内部自己决定要不要真的回报）
    '''
    hive = HIVES[hive_name]
    
    try:
        key = winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ)
        
        try:
            if tick:
                tick()
            0 = None
            
            try:
                (value_name, value, value_type) = winreg.EnumValue(key, index)
                
                try:
                    index += 1
                    if not _cheap_contains(value, needle) and _cheap_contains(value_name, needle):
                        continue
                    text = _decode_value(value, value_type)
                    if contains_path(text, target_norm) or contains_path(value_name, target_norm):
                        if not value_name:
                            value_name
                        out.append(Finding(category = 'registry', name = f'''{HIVE_SHORT[hive_name]}\\{subkey}''', detail = f'''值名: {'(默认)'}  =  {text}''', reason = '值内容包含目标目录路径', payload = {
                            'hive': hive_name,
                            'subkey': subkey,
                            'value_name': value_name,
                            'value_data': text,
                            'value_type': value_type,
                            'scope': 'value' }))
                    continue
                    except OSError:
                        return None
                    except OSError:
                        
                        try:
                            pass
                        try:
                            0 = None
                            subkeys = []
                            
                            try:
                                child = winreg.EnumKey(key, sub_index)
                                
                                try:
                                    pass
                                except OSError:
                                    
                                    try:
                                        pass
                                    try:
                                        sub_index += 1
                                        subkeys.append(child)
                                        if _cheap_contains(child, needle) and contains_path(child, target_norm):
                                            out.append(Finding(category = 'registry', name = f'''{HIVE_SHORT[hive_name]}\\{subkey}\\{child}''', detail = f'''子键名: {child}''', reason = '键名包含目标目录路径', payload = {
                                                'hive': hive_name,
                                                'subkey': subkey,
                                                'value_name': None,
                                                'value_data': '',
                                                'value_type': 0,
                                                'scope': 'keyname' }))
                                        continue
                                        
                                        try:
                                            winreg.CloseKey(key)
                                        except OSError:
                                            pass

                                        for None in subkeys:
                                            _walk_registry(hive_name, subkey + '\\' + child, target_norm, out, stats, needle = needle, tick = tick)
                                        return None










def scan_registry(target_norm = None, progress = None):
    '''扫描 4/5：注册表。

    只扫两个最可能藏路径的根：HKLM\\SOFTWARE 和 HKCU\\SOFTWARE。
    不扫 HKCR / HKU：它们要么与 HKCU\\SOFTWARE 重叠，要么体积巨大收益极低。

    这条路是整套扫描里最慢的一段（实测 15~25 秒，要开 50 万个键）。
    所以它对 progress 的回报做了 3 秒节流：界面能看见"已扫多少键、已用多少秒"，
    既不会让人以为程序卡死，也不会刷出几千行日志。
    '''
    pass
# WARNING: Decompyle incomplete


def scan_startup(target_norm = None):
    '''扫描 5/5：启动文件夹。

    注册表里的 Run 键由第 4 路统一覆盖，这里只管两个启动文件夹里的快捷方式，
    补上"注册表干净但启动文件夹还留着"的情况。
    '''
    findings = []
    folders = [
        os.path.join(os.environ.get('APPDATA', ''), 'Microsoft\\Windows\\Start Menu\\Programs\\Startup'),
        os.path.join(os.environ.get('ProgramData', 'C:\\ProgramData'), 'Microsoft\\Windows\\Start Menu\\Programs\\Startup')]
    for folder in folders:
        if not folder or os.path.isdir(folder):
            continue
        for entry in os.listdir(folder):
            full = os.path.join(folder, entry)
            if not contains_path(entry, target_norm):
                contains_path(entry, target_norm)
            hit = contains_path(full, target_norm)
            if not hit:
                hit = file_mentions_path(full, target_norm)
            if not hit:
                target = _read_lnk_target(full)
                if bool(target):
                    bool(target)
                hit = is_inside(target, target_norm)
            if not hit:
                continue
            findings.append(Finding(category = 'startup', name = entry, detail = full, reason = '启动文件夹中的项指向目标目录', payload = {
                'file_path': full,
                'folder': folder }))
    return findings


def file_mentions_path(path = None, target_norm = None, limit = None):
    '''在一个文件的内容里找目标目录路径，UTF-16LE 与 ANSI 两种编码都试。

    为什么需要它（这是实测踩出来的）：
      启动文件夹里放的是 .lnk 快捷方式或 .bat 批处理，目标路径就明文写在文件里。
      最省事的写法是调 PowerShell 的 WScript.Shell 解析 .lnk —— 但本机安全策略
      会把外部命令拉黑（reg.exe / schtasks.exe 都已被拦），一旦被拦就静默漏检。
      直接读二进制找字符串不依赖任何外部程序，也就不会因策略而失效。

    只读前 limit 字节：启动项文件都很小，设上限是为了万一有人把大文件丢进启动文件夹时不被拖慢。
    '''
    if not target_norm:
        return False
# WARNING: Decompyle incomplete


def _read_lnk_target(lnk_path = None):
    '''读 .lnk 快捷方式的目标路径（兜底路径，主路径是 file_mentions_path）。

    用 PowerShell 解析，避免引入 pywin32 依赖；失败就返回空串（不阻断扫描）。
    '''
    if not lnk_path.lower().endswith('.lnk'):
        return ''
    import subprocess
    script = f'''$s=New-Object -ComObject WScript.Shell;$l=$s.CreateShortcut(\'{lnk_path}\');Write-Output $l.TargetPath'''
    
    try:
        proc = subprocess.run([
            'powershell',
            '-NoProfile',
            '-NonInteractive',
            '-Command',
            script], capture_output = True, text = True, timeout = 10, encoding = 'utf-8', errors = 'ignore')
        if not proc.stdout:
            proc.stdout
        return ''.strip()
    except Exception:
        return ''


RELATED_ROOT_ENV = [
    'PROGRAMDATA',
    'LOCALAPPDATA',
    'APPDATA',
    'TEMP',
    'PROGRAMFILES',
    'PROGRAMFILES(X86)']
MIN_KEYWORD_LEN_FOR_DRIVER = 4

def scan_signature_files(target_dir = None, signatures = None):
    '''扫描 6/7：靠特征库找"文件不在主目录里"的组件，典型是锁文件的驱动。'''
    findings = []
    apps = match_apps(target_dir, signatures)
    if not apps:
        return findings
    drivers_dir = None.path.join(system_root(), 'System32', 'drivers')
    if not os.path.isdir(drivers_dir):
        return findings
    exact = None()
    keywords = []
    for app in apps:
        if not app.get('driver_names'):
            app.get('driver_names')
        for item in []:
            name = _entry_name(item).lower()
            if not name:
                continue
            exact.add(name)
        if not app.get('keywords'):
            app.get('keywords')
        (lambda .0: pass# WARNING: Decompyle incomplete
)([]())
# WARNING: Decompyle incomplete


def scan_signature_registry(target_dir = None, signatures = None):
    '''扫描 8/9：特征库声明的"软件专属注册表键"。

    为什么需要这一路（这是v3补的一个真缺口）：
      注册表扫描的主力判据是"值内容里含目标路径"。但软件的大量设置项长这样：
          [HKLM\\SOFTWARE\\Ludashi]
          Language = "zh-CN"
          InstallDir = "C:\\Program Files (x86)\\Ludashi"   ← 只有这一条含路径
      含路径的那条会被扫到并删掉，可**键本身和一堆不含路径的值会留下来**。
      这正是"用 geek 清完再看，注册表里还是有一堆它的键"的原因。

    安全约束（重要）：
      · 只在"目录名认出了是哪个软件"（match_apps 命中）时才走这一步，
        没认出来就不碰 —— 否则等于按名字瞎删别人的注册表；
      · 键深度必须 >= 2 段，且不能是 SOFTWARE / Microsoft / Windows 这类主干（见 _safe_registry_key）；
      · 结果一律标"弱判据"，最终确认框会单独点名。
    '''
    apps = match_apps(target_dir, signatures)
    if not apps:
        return []
    findings = None
    seen = set()
    for app in apps:
        if not app.get('registry_keys'):
            app.get('registry_keys')
        for item in []:
            raw = _entry_name(item)
            (hive_name, subkey) = _split_registry_path(raw)
            if not _safe_registry_key(subkey):
                continue
            marker = (hive_name, subkey.lower())
            if marker in seen:
                continue
            key = winreg.OpenKey(HIVES[hive_name], subkey, 0, winreg.KEY_READ)
            winreg.CloseKey(key)
            seen.add(marker)
            findings.append(Finding(category = 'registry', name = f'''{HIVE_SHORT[hive_name]}\\{subkey}''', detail = '特征库声明的软件专属键（整个键会被删除）', reason = f'''特征库声明「{app.get('name', '')}」的注册表键（弱判据：按软件识别结果匹配，务必确认）''', payload = {
                'hive': hive_name,
                'subkey': subkey,
                'value_name': None,
                'value_data': '',
                'value_type': 0,
                'scope': 'keyname',
                'source': 'signature' }))
    return findings
    except OSError:
        continue


def _split_registry_path(raw = None):
    '''把特征库里的注册表路径拆成 (hive, subkey)。

    支持写 `HKCU\\...` / `HKEY_CURRENT_USER\\...`，不写 hive 时默认 HKLM。
    '''
    if not raw:
        raw
    text = str('').strip().strip('\\')
    upper = text.upper()
    for prefix, hive_name in (('HKEY_CURRENT_USER\\', 'HKEY_CURRENT_USER'), ('HKCU\\', 'HKEY_CURRENT_USER'), ('HKEY_LOCAL_MACHINE\\', 'HKEY_LOCAL_MACHINE'), ('HKLM\\', 'HKEY_LOCAL_MACHINE')):
        if not upper.startswith(prefix):
            continue
        
        return (('HKEY_CURRENT_USER\\', 'HKEY_CURRENT_USER'), ('HKCU\\', 'HKEY_CURRENT_USER'), ('HKEY_LOCAL_MACHINE\\', 'HKEY_LOCAL_MACHINE'), ('HKLM\\', 'HKEY_LOCAL_MACHINE')), (hive_name, text[len(prefix):])
    return ('HKEY_LOCAL_MACHINE', text)

_BLOCK_ANYWHERE = {
    'system',
    'classes',
    'windows',
    'policies',
    'microsoft',
    'currentcontrolset'}
_BLOCK_AS_LEAF = {
    'run',
    'clients',
    'runonce',
    'policies',
    'services',
    'software',
    'uninstall',
    'wow6432node',
    'currentversion'}

def _safe_registry_key(subkey = None):
    '''判断一条注册表路径"能不能整键删"。

    这不是形式检查，是最后一道安全闸：特征库是纯文本、可手改，
    万一有人写成 "SOFTWARE" 或 "SOFTWARE\\Microsoft"，整键删会把系统干掉。

    规则：
      1) 至少两段（SOFTWARE\\Ludashi 可以；SOFTWARE 不行）
      2) 任何一段都不能是系统结构段（Microsoft / Windows / System / CurrentControlSet …）
      3) 最后一段不能是容器名（SOFTWARE\\...\\Uninstall 这种容器不能删，删它下面的具体项才行）
      4) 不能含通配符
    '''
    pass
# WARNING: Decompyle incomplete


def discover_related_dirs(target_dir = None, signatures = None, roots = None):
    '''扫描 7/7：找出同一软件"在别处"的落地目录。

    做法：先靠目录名认出这是哪个软件，再拿它的目录名去几个常见落脚点碰一碰。
    注意这些目录不在你指定的路径里，所以它们不是"误报"，而是"漏掉的另一半"。
    '''
    apps = match_apps(target_dir, signatures)
    if not apps:
        return []
    target_norm = None(target_dir)
    names = []
    for app in apps:
        for key in ('data_dir_names', 'dir_names'):
            if not app.get(key):
                app.get(key)
            for item in []:
                name = _entry_name(item)
                if not name:
                    continue
                if not name not in names:
                    continue
                names.append(name)
    leaf = os.path.basename(os.path.normpath(target_dir))
    if leaf and leaf not in names:
        names.append(leaf)
# WARNING: Decompyle incomplete


def inspect_target(target_dir = None):
    '''统计目标目录的基本情况，让用户确认"这确实是那个安装目录"。'''
    info = {
        'exists': False,
        'file_count': 0,
        'total_size': 0,
        'top_files': [] }
    if not os.path.isdir(target_dir):
        return info
    info['exists'] = None
    
    try:
        for root_dir, _dirs, files in os.walk(target_dir):
            for filename in files:
                full = os.path.join(root_dir, filename)
                if len(info['top_files']) < 12:
                    info['top_files'].append(os.path.relpath(full, target_dir))
                    
                    try:
                        continue
                        continue
                        return info
                        except OSError:
                            
                            try:
                                continue
                                
                                try:
                                    pass
                                except OSError:
                                    return info






def drop_shadowed_registry_values(findings = None):
    '''把"已经被整键删除覆盖"的单值条目去掉。

    场景：同一个分支既被"整键删除"命中，又被"值里含路径"命中。
    如果两条都留着，执行阶段会先删值、再整键删 —— 删值时键已经没了，
    报告里就会冒出一条假失败，用户会以为清理出错，实际只是重复登记。

    单独抽成函数是为了能直接单测：这段逻辑错了不会崩，只会让报告变得不可信，
    恰恰是必须被测住的那种"沉默错误"。
    '''
    pass
# WARNING: Decompyle incomplete


def scan(target_dir, signatures, progress = None, deep = None, deep_budget = None, deep_roots = (None, None, False, 45, None, None), cancel = ('target_dir', 'str', 'signatures', 'Optional[dict]', 'progress', 'Optional[Callable[[str], None]]', 'deep', 'bool', 'deep_budget', 'float', 'deep_roots', 'Optional[list]', 'cancel', 'Optional[Callable[[], bool]]', 'return', 'ScanResult')):
    '''对目标目录做一次全量只读体检。

    progress 回调接收一句人类可读的进度文字，供界面实时显示。
    deep=True 时额外做一次"按目录名全盘查找"，用来发现装到非常规位置的同款目录；
    它有时间预算（deep_budget 秒）并可通过 cancel 回调中止。
    deep_roots 可指定只扫哪些根（默认系统盘）—— 自测用它把范围限定在沙盒里。
    '''
    pass
# WARNING: Decompyle incomplete


def load_signatures(path = None):
    '''读取特征库；读不到就返回空库，绝不因为缺文件而让程序起不来。'''
    if not path:
        path
    target = os.path.join(resource_dir(), 'signatures.json')
    
    try:
        fh = open(target, 'r', encoding = 'utf-8')
        
        try:
            None(None, None)
            return 
            with None:
                if not None, json.load(fh):
                    pass
            
            try:
                return None
                
                try:
                    pass
                except Exception:
                    return 





if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description = '只读扫描：找出与目标目录相关的所有痕迹')
    parser.add_argument('target', help = '目标目录，例如 C:\\Program Files (x86)\\Ludashi')
    args = parser.parse_args()
    
    def _print(msg):
        print(f'''  {msg}''')

    scanned = scan(args.target, progress = _print)
    print(json.dumps(scanned.to_dict(), ensure_ascii = False, indent = 2))
    return None
