# Source Generated with Decompyle++
# File: executor.pyc (Python 3.12)

'''执行引擎：按正确的顺序，把扫描出来的东西清掉。

为什么"顺序"是这里的命门
------------------------
如果上来就删文件，结果一定是：
  1) 文件被内核驱动锁着 -> 删不掉
  2) 守护进程把服务重新拉起来 -> 刚停的又回来了
所以必须严格按这个顺序：

    停服务/停驱动  ->  杀进程  ->  删计划任务  ->  备份并清注册表  ->  删文件  ->  剩余项登记重启后删除

其中"停服务"必须在"杀进程"之前：服务是根，进程是叶，先断根叶子才不会重新长出来。
'''
from __future__ import annotations
import ctypes
import json
import os
import shutil
import struct
import subprocess
import time
import winreg
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Callable, Iterable, Optional
import guard
import hardcore
import scanner
import winenv
from scanner import HIVES, HIVE_SHORT, extract_exe_path, is_inside, normalize_path
if os.name != 'nt':
    raise RuntimeError('本工具仅支持 Windows')
kernel32 = ctypes.WinDLL('kernel32', use_last_error = True)
PROCESS_TERMINATE = 1
MOVEFILE_DELAY_UNTIL_REBOOT = 4
kernel32.OpenProcess.argtypes = [
    wintypes.DWORD,
    wintypes.BOOL,
    wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.TerminateProcess.argtypes = [
    wintypes.HANDLE,
    wintypes.UINT]
kernel32.TerminateProcess.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [
    wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.MoveFileExW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD]
kernel32.MoveFileExW.restype = wintypes.BOOL
advapi32 = ctypes.WinDLL('advapi32', use_last_error = True)
SC_MANAGER_CONNECT = 1
SERVICE_QUERY_STATUS = 4
SERVICE_STOP = 32
SERVICE_CHANGE_CONFIG = 2
DELETE = 65536
SERVICE_CONTROL_STOP = 1
SERVICE_DISABLED = 4
SERVICE_NO_CHANGE = 0xFFFFFFFF
SERVICE_ENUMERATE_DEPENDENTS = 1
SERVICE_ACTIVE = 1
ERROR_DEPENDENT_SERVICES_RUNNING = 1051

class SERVICE_STATUS(ctypes.Structure):
    _fields_ = [
        ('dwServiceType', wintypes.DWORD),
        ('dwCurrentState', wintypes.DWORD),
        ('dwControlsAccepted', wintypes.DWORD),
        ('dwWin32ExitCode', wintypes.DWORD),
        ('dwServiceSpecificExitCode', wintypes.DWORD),
        ('dwCheckPoint', wintypes.DWORD),
        ('dwWaitHint', wintypes.DWORD)]

advapi32.OpenSCManagerW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD]
advapi32.OpenSCManagerW.restype = wintypes.HANDLE
advapi32.OpenServiceW.argtypes = [
    wintypes.HANDLE,
    wintypes.LPCWSTR,
    wintypes.DWORD]
advapi32.OpenServiceW.restype = wintypes.HANDLE

class ENUM_SERVICE_STATUSW(ctypes.Structure):
    '''EnumDependentServicesW 的输出结构。字段顺序不能动，动了读出来就是垃圾。'''
    _fields_ = [
        ('lpServiceName', wintypes.LPWSTR),
        ('lpDisplayName', wintypes.LPWSTR),
        ('ServiceStatus', SERVICE_STATUS)]

advapi32.EnumDependentServicesW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(wintypes.DWORD)]
advapi32.EnumDependentServicesW.restype = wintypes.BOOL
advapi32.ControlService.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.POINTER(SERVICE_STATUS)]
advapi32.ControlService.restype = wintypes.BOOL
advapi32.ChangeServiceConfigW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    ctypes.POINTER(wintypes.DWORD),
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR]
advapi32.ChangeServiceConfigW.restype = wintypes.BOOL
advapi32.DeleteService.argtypes = [
    wintypes.HANDLE]
advapi32.DeleteService.restype = wintypes.BOOL
advapi32.CloseServiceHandle.argtypes = [
    wintypes.HANDLE]
advapi32.CloseServiceHandle.restype = wintypes.BOOL
PROTECTED_KEY_NAMES = {
    'run',
    'classes',
    'clients',
    'runonce',
    'windows',
    'policies',
    'software',
    'microsoft',
    'wow6432node',
    'currentversion'}

def _strip_long(path = None):
    '''把扩展长度前缀去掉，用于日志和报告里给人看。'''
    if path.startswith('\\\\?\\UNC\\'):
        return '\\\\' + path[8:]
    if None.startswith('\\\\?\\'):
        return path[4:]


def is_admin():
    '''是否管理员。

    实现在 winenv 里（界面也要用同一个判断，不能两处各写一份 ——
    出现过"界面说已提权、执行却报拒绝访问"就是两处判定不一致导致的）。
    '''
    return winenv.is_admin()


def run_command(cmd = None, timeout = None):
    '''跑一条系统命令，返回 (returncode, 输出文本)。

    编码坑（中文 Windows 必踩）：sc / schtasks / reg 这些命令的输出是 GBK(cp936)，
    若按 UTF-8 解码会得到乱码，于是判断关键词（比如"失败"）永远不成立。
    所以这里固定用 gbk 解码，解不出来的字符直接忽略。
    '''
    
    try:
        proc = subprocess.run(cmd, capture_output = True, timeout = timeout)
        if not proc.stdout:
            proc.stdout
        stdout = b''.decode('gbk', errors = 'ignore')
        if not proc.stderr:
            proc.stderr
        stderr = b''.decode('gbk', errors = 'ignore')
        return (proc.returncode, (stdout + stderr).strip())
    except Exception:
        exc = None
        del exc
        return None
        None = 
        del exc



def terminate_process(pid = None):
    '''强杀一个进程。返回 (是否成功, 说明)。'''
    handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not handle:
        return (False, f'''打不开进程（错误码 {ctypes.get_last_error()}，可能权限不足）''')
    
    try:
        if kernel32.TerminateProcess(handle, 1):
            kernel32.CloseHandle(handle)
            return (True, '已强制结束')
            
            try:
                kernel32.CloseHandle(handle)
                return (False, f'''结束失败（错误码 {ctypes.get_last_error()}）''')
            except:
                kernel32.CloseHandle(handle)




def schedule_delete_on_reboot(path = None):
    '''把一个文件/目录登记成"下次开机时删除"。

    原理：写进 PendingFileRenameOperations。系统在开机的极早期（那时第三方驱动还没加载）
    执行删除，所以能从根上干掉被驱动锁死的文件。
    '''
    
    try:
        if kernel32.MoveFileExW(path, None, MOVEFILE_DELAY_UNTIL_REBOOT):
            return (True, '已登记重启后删除')
            
            try:
                return (False, f'''登记失败（错误码 {ctypes.get_last_error()}）''')
            except Exception:
                exc = None
                del exc
                return None
                None = 
                del exc



ERROR_SERVICE_DOES_NOT_EXIST = 1060
ERROR_ACCESS_DENIED_CODE = 5
ERROR_INVALID_NAME_CODE = 123
_WIN32_ERROR_HINTS = {
    1053: '服务没有在规定时间内响应停止指令（可能正忙或已卡死）',
    1052: '这个服务不接受停止指令',
    1051: '还有别的服务依赖它，得先停依赖项',
    1072: '服务已被标记删除，正在等待句柄释放',
    ERROR_INVALID_NAME_CODE: '服务名不合法',
    ERROR_ACCESS_DENIED_CODE: '拒绝访问 —— 需要管理员权限，或者被杀软 / 安全策略拦住了',
    ERROR_SERVICE_DOES_NOT_EXIST: '系统里没有这个服务，可能已经被删掉了（属于正常情况）' }

def explain_error(code = None):
    '''把 Win32 错误码翻译成"能给用户看"的一句话。'''
    hint = _WIN32_ERROR_HINTS.get(int(code))
    if hint:
        return f'''错误码 {code}''' + f'''：{hint}'''
    return None + f'''错误码 {code}'''


def list_dependent_services(name = None, active_only = None):
    '''列出依赖某个服务的服务名（只读）。打不开就返回空列表，不抛异常。

    为什么需要它：一个服务如果还有别的服务在跑着依赖它，ControlService(STOP)
    会直接失败并返回 1051。这时正确的做法不是硬来，而是先看是谁在依赖它。
    '''
    scm = advapi32.OpenSCManagerW(None, None, SC_MANAGER_CONNECT)
    if not scm:
        return []
# WARNING: Decompyle incomplete


def stop_service_only(name = None):
    '''只停服务、不删。返回 (是否成功, 说明)。

    专门用于"停依赖项"：依赖它的那些服务往往是同一个软件自己的组件，
    但**也可能不是**，所以这里只停不删 —— 删别人的服务属于越界。
    '''
    scm = advapi32.OpenSCManagerW(None, None, SC_MANAGER_CONNECT)
    if not scm:
        return (False, f'''打不开服务管理器（{explain_error(ctypes.get_last_error())}）''')
    
    try:
        handle = advapi32.OpenServiceW(scm, name, SERVICE_QUERY_STATUS | SERVICE_STOP)
        if not handle:
            advapi32.CloseServiceHandle(scm)
            return (False, f'''打不开服务 {name}（{explain_error(ctypes.get_last_error())}）''')
        
        try:
            status = SERVICE_STATUS()
            if advapi32.ControlService(handle, SERVICE_CONTROL_STOP, ctypes.byref(status)):
                
                try:
                    advapi32.CloseServiceHandle(handle)
                    advapi32.CloseServiceHandle(scm)
                    return (True, '已停止')
                    
                    try:
                        
                        try:
                            advapi32.CloseServiceHandle(handle)
                            advapi32.CloseServiceHandle(scm)
                            return (False, f'''停止失败（{explain_error(ctypes.get_last_error())}）''')
                            advapi32.CloseServiceHandle(handle)
                            
                            try:
                                pass
                            except:
                                advapi32.CloseServiceHandle(scm)








def clear_failure_actions(name = None, root = None, hive = None):
    '''清掉服务的「失败自动重启」配置。返回 (是否清掉, 说明)。

    为什么必须在"停止"之前做：
      服务的恢复策略就是它的自愈开关 —— 停止失败一次，它就按 FailureActions 自己重启。
      先停再清，很可能停的那一下就被拉回来了，白忙一轮。
      先把这个开关关掉，再停、禁用、删除，复活路径才是真的断的。

    root / hive 可注入，只为让测试能在临时键上验证，不碰真实服务。
    '''
    if not root:
        root
    root = guard.SERVICE_KEY_ROOT
# WARNING: Decompyle incomplete


def stop_and_delete_service(name = None, related_names = None):
    '''停止一个服务/驱动并把它标记删除。返回 (是否成功, 说明)。

    顺序为什么是「清自愈开关 -> 停 -> 禁用 -> 删」：
      - 清自愈开关：FailureActions 会让服务失败后自动重启，先关掉才断得干净
      - 停：不先停的话，删除只是打标记，服务会一直活到下次重启
      - 禁用：防止删除生效前的这段空窗期里被守护进程重新拉起
      - 删：DeleteService 后，等所有句柄关闭，服务项才会真正消失

    related_names：本次要清理的全部服务名（小写比较）。
    当停止被 1051（有依赖服务在跑）挡住时，只停"依赖者也在本次清理清单里"的那些；
    对不相干的依赖者只在结果里点名、绝不动手 —— 这是给别人电脑动刀时应有的分寸。
    '''
    if not related_names:
        related_names
# WARNING: Decompyle incomplete

TASK_CACHE_TREE_KEY = 'SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Schedule\\TaskCache\\Tree'

def delete_reg_tree(hive_name = None, subkey = None):
    '''递归删掉一个注册表键（winreg 只能删空键，所以必须自底向上）。

    返回是否删成功了根键本身。删不掉的中间层直接放弃，不抛异常。
    '''
    
    try:
        key = winreg.OpenKey(HIVES[hive_name], subkey, 0, winreg.KEY_READ)
        children = []
        
        try:
            index = 0
            
            try:
                children.append(winreg.EnumKey(key, index))
                
                try:
                    index += 1
                    continue
                    except OSError:
                        return False
                    except OSError:
                        
                        try:
                            pass
                        try:
                            winreg.CloseKey(key)
                        except:
                            winreg.CloseKey(key)

                        for child in children:
                            delete_reg_tree(hive_name, subkey + '\\' + child)
                        
                        try:
                            winreg.DeleteKey(HIVES[hive_name], subkey)
                            return True
                        except OSError:
                            return False







def delete_scheduled_task(name = None, task_file = None, cache_root = None, cache_hive = ('', None, 'HKEY_LOCAL_MACHINE')):
    '''删除一个计划任务，返回 (是否成功, 说明)。不依赖 schtasks.exe。

    为什么两处都要删、而且先删注册表缓存：
      - 注册表 TaskCache\\Tree 是任务计划服务**实际读取**的调度表，删掉它任务立刻不再触发
      - System32\\Tasks 下的 XML 是持久化源，服务会照它重建缓存
      只删文件：任务当场停了，但服务一读文件就"复活"——这就是典型的自愈假象
      只删缓存：任务当场消失，重启后又从文件长回来
      所以顺序是「先摘掉调度表（立即止血），再删定义文件（断根）」。

    实测补充（很重要）：TaskCache 的 ACL 通常只给 SYSTEM / TrustedInstaller，
      管理员也删不动它。所以"调度表未清除"是**正常现象**，不能当失败 ——
      真正断根靠的是删定义文件。cache_root / cache_hive 可注入，只为让测试在临时键上验证逻辑。
    '''
    if not cache_root:
        cache_root
    cache_root = TASK_CACHE_TREE_KEY
    notes = []
    rel = str(name).strip('\\').replace('/', '\\')
    if rel:
        if delete_reg_tree(cache_hive, cache_root + '\\' + rel):
            notes.append('已清除注册表任务调度表')
        else:
            notes.append('注册表任务调度表未清除（该键通常只允许 SYSTEM 写，属正常）')
    file_gone = False
    if task_file:
        if os.path.isfile(task_file):
            
            try:
                os.remove(task_file)
                file_gone = True
                notes.append('已删除任务定义文件')
            file_gone = True
            if file_gone:
                
                try:
                    tasks_dir = os.path.join(scanner.system_root(), 'System32', 'Tasks')
                    current = os.path.dirname(task_file) if task_file else ''
                    if current and os.path.normcase(current) != os.path.normcase(tasks_dir):
                        if os.path.normcase(os.path.dirname(current)) == os.path.normcase(tasks_dir):
                            
                            try:
                                os.rmdir(current)
                                
                                try:
                                    return (True, '；'.join(notes))
                                    (code, out) = run_command([
                                        'schtasks',
                                        '/Delete',
                                        '/TN',
                                        name,
                                        '/F'])
                                    if code == 0:
                                        return (True, '；'.join(notes + [
                                            '已通过 schtasks 删除定义']))
                                    if not None.splitlines():
                                        None.splitlines()
                                    first_line = [
                                        '无输出'][0]
                                    notes.append(f'''schtasks 兜底也失败：{first_line}''')
                                    notes.append('⚠ 定义文件仍在，重启后任务可能重新注册')
                                    return (False, '；'.join(notes))
                                    except OSError:
                                        exc = None
                                        notes.append(f'''删任务定义文件失败：{exc}''')
                                        exc = None
                                        del exc
                                        continue
                                        exc = None
                                        del exc
                                    except OSError:
                                        
                                        try:
                                            continue
                                            
                                            try:
                                                pass
                                            except Exception:
                                                continue







REG_FILE_HEADER = 'Windows Registry Editor Version 5.00'

def _escape_reg_text(text = None):
    '''转义 .reg 字符串：反斜杠和双引号都必须转，否则导出的文件是坏的。'''
    return str(text).replace('\\', '\\\\').replace('"', '\\"')


def _hex_bytes(data = None):
    return (lambda .0: pass# WARNING: Decompyle incomplete
)(data())


def _format_reg_value(name = None, value = None, value_type = None):
    '''把一个注册表值格式化成 .reg 文件里的一行。'''
    label = f'''"{_escape_reg_text(name)}"''' if name else '@'
    if value_type == winreg.REG_SZ:
        return f'''{label}="{_escape_reg_text(value)}"'''
    if None == winreg.REG_EXPAND_SZ:
        return f'''{label}=hex(2):{_hex_bytes(str(value).encode('utf-16-le') + b'\x00\x00')}'''
    if None == winreg.REG_DWORD:
        return f'''{label}=dword:{int(value) & 0xFFFFFFFF:08x}'''
    if None == winreg.REG_QWORD:
        return f'''{label}=hex(b):{_hex_bytes(int(value).to_bytes(8, 'little'))}'''
    if None == winreg.REG_MULTI_SZ:
        joined = (lambda .0: pass# WARNING: Decompyle incomplete
)(value()) + '\x00\x00'
        return f'''{label}=hex(7):{_hex_bytes(joined.encode('utf-16-le'))}'''
    if None == winreg.REG_BINARY:
        data = value if isinstance(value, bytes) else bytes(value)
        return f'''{label}=hex:{_hex_bytes(data)}'''


def _dump_reg_branch(hive_name = None, subkey = None, lines = None, depth = (0,)):
    '''递归收集一条分支下的全部键值，拼成 .reg 文本。

    winreg 本身没有"导出"功能，只能自己按语法拼；
    REG_EXPAND_SZ / REG_MULTI_SZ 若直接写字符串会丢类型，所以统一走 hex(N) 形式。
    '''
    if depth > 24:
        return None
    
    try:
        key = winreg.OpenKey(HIVES[hive_name], subkey, 0, winreg.KEY_READ)
        body = []
        children = []
        
        try:
            (default_value, default_type) = winreg.QueryValueEx(key, '')
            formatted = _format_reg_value('', default_value, default_type)
            if formatted:
                body.append(formatted)
                
                try:
                    index = 0
                    
                    try:
                        (name, value, value_type) = winreg.EnumValue(key, index)
                        
                        try:
                            index += 1
                            formatted = _format_reg_value(name, value, value_type)
                            if formatted:
                                body.append(formatted)
                            continue
                            except OSError:
                                return None
                            except OSError:
                                
                                try:
                                    continue
                                    
                                    try:
                                        except OSError:
                                            
                                            try:
                                                pass
                                            try:
                                                sub_index = 0
                                                
                                                try:
                                                    children.append(winreg.EnumKey(key, sub_index))
                                                    
                                                    try:
                                                        pass
                                                    except OSError:
                                                        
                                                        try:
                                                            pass
                                                        try:
                                                            sub_index += 1
                                                            continue
                                                            winreg.CloseKey(key)
                                                        except:
                                                            winreg.CloseKey(key)

                                                        lines.append(f'''[{hive_name}\\{subkey}]''')
                                                        lines.extend(body)
                                                        lines.append('')
                                                        for child in children:
                                                            _dump_reg_branch(hive_name, subkey + '\\' + child, lines, depth + 1)
                                                        return None












def export_reg_key(hive_name = None, subkey = None, out_file = None):
    '''把一条注册表分支导出成 .reg 文件。返回 (是否成功, 说明)。

    用 UTF-16 写：.reg 的标准编码就是 UTF-16 LE + BOM，写成 UTF-8 双击导不回去。
    '''
    lines = [
        REG_FILE_HEADER,
        '']
    
    try:
        _dump_reg_branch(hive_name, subkey, lines)
        fh = open(out_file, 'w', encoding = 'utf-16', newline = '\r\n')
        fh.write('\n'.join(lines))
        
        try:
            None(None, None)
            return (True, out_file)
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




CleanReport = <NODE:12>()

class Cleaner:
    '''按 findings 执行清理。只处理传进来的项，不做任何"自作主张"的删除。'''
    
    def __init__(self, target_dir, findings, dry_run = None, log = None, watch_seconds = None, on_watch = (False, None, 20, None, None), cancel = ('target_dir', 'str', 'findings', 'list', 'dry_run', 'bool', 'log', 'Optional[Callable]', 'watch_seconds', 'float', 'on_watch', 'Optional[Callable]', 'cancel', 'Optional[Callable]')):
        self.target_dir = target_dir
        self.target_norm = normalize_path(target_dir)
        self.findings = list(findings)
        self.dry_run = dry_run
        if not log:
            log
        
        self._log_cb = lambda message, level = ('info',): pass
        self.report = CleanReport(target_dir = target_dir, dry_run = dry_run)
        self._pending = []
        self._unremovable = []
        self._confirmed_absent = set()
        self._rebuild_seen = []
        self._last_delete_ts = 0
        self.extra_dirs = []
        self._started = time.time()
        self._stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        self.backup_dir = self._make_backup_dir()
        if not watch_seconds:
            watch_seconds
        self.watch_seconds = max(0, float(0))
        self._on_watch = on_watch
        self._cancel = cancel
        self._task_files = { }

    
    def _log(self = None, message = None, level = None):
        
        try:
            self._log_cb(message, level)
            return None
        except Exception:
            return None


    
    def _fail(self = None, item = None, reason = None):
        self.report.failures.append({
            'item': item,
            'reason': reason })
        self._log(f'''失败：{item} —— {reason}''', 'error')

    
    def _make_backup_dir(self = None):
        '''备份目录优先放在程序旁边；程序目录不可写（例如放在 Program Files）就退到 %TEMP%。

        注意这里必须用 app_dir() 而不是 __file__：打包成 exe 后 __file__ 指向临时解压目录，
        写在那里的备份在程序退出时就没了。
        '''
        candidates = [
            os.path.join(scanner.app_dir(), 'backups'),
            os.path.join(os.environ.get('TEMP', '.'), 'residue_cleaner_backups')]
        for base in candidates:
            path = os.path.join(base, self._stamp)
            os.makedirs(path, exist_ok = True)
            probe = os.path.join(path, '.write_test')
            fh = open(probe, 'w', encoding = 'utf-8')
            fh.write('ok')
            None(None, None)
            os.remove(probe)
            
            return candidates, path
        return ''
        with None:
            if not None:
                pass
        continue
        except OSError:
            continue

    
    def run(self = None):
        grouped = self._group_findings()
    # WARNING: Decompyle incomplete

    
    def _group_findings(self = None):
        pass
    # WARNING: Decompyle incomplete

    _payload = (lambda item = None: if isinstance(item, dict):
item.get('payload', { })None(item, 'payload', { }))()
    _label = (lambda item = None: if isinstance(item, dict):
item.get('name', '?')None(item, 'name', '?'))()
    
    def _step_stop_services(self = None, services = None):
        if not services:
            return None
        self._log('【1/7】停止并移除服务与驱动…')
        related = []
        for item in services:
            payload = self._payload(item)
            if not payload.get('service_name'):
                payload.get('service_name')
            related.append(self._label(item))
        for item in services:
            payload = self._payload(item)
            if not payload.get('service_name'):
                payload.get('service_name')
            name = self._label(item)
            kind = '驱动' if payload.get('is_driver') else '服务'
            if self.dry_run:
                self._log(f'''  [演练] 将停止并删除{kind}：{name}''', 'warn')
                continue
            (ok, note) = stop_and_delete_service(name, related_names = related)
            image = scanner.resolve_service_path(payload.get('image_path', ''))
            if not image:
                continue
            if not os.path.isfile(image):
                continue
            self._pending.append(image)
        time.sleep(0.5)

    
    def _step_driver_files(self = None, driver_files = None):
        '''处理装在 System32\\drivers 下的驱动文件（不在安装目录里，按路径反查找不到它们）。

        为什么不尝试当场删：它正被系统加载着，当场删一定失败，白费力气。
        所以直接登记成"重启后删除" —— 系统会在开机极早期（那时第三方驱动还没加载）
        把它干掉，这才是唯一能真正清掉它的办法。
        '''
        if not driver_files:
            return None
        self._log('【附加】目标目录之外的驱动文件（在 System32\\drivers 下，只能靠重启删除）…')
        for item in driver_files:
            payload = self._payload(item)
            path = payload.get('file_path', '')
            if not path or os.path.exists(path):
                continue
            if self.dry_run:
                self._log(f'''  [演练] 将登记重启后删除：{path}''', 'warn')
                continue
            self._pending.append(path)
            self._log(f'''  已排入重启后删除：{path}''', 'warn')

    
    def _step_kill_processes(self = None, processes = None):
        if not processes:
            return None
        self._log('【2/7】结束进程…')
        target_pids = set()
        target_names = set()
        for item in processes:
            payload = self._payload(item)
            if not payload.get('pid', 0):
                payload.get('pid', 0)
            pid = int(0)
            if not payload.get('name'):
                payload.get('name')
                if not self._label(item):
                    self._label(item)
            name = ''.lower()
            if pid:
                target_pids.add(pid)
            if not name:
                continue
            target_names.add(name)
        for round_index in range(1, 4):
            alive = []
            for current_pid, current_name, current_path in scanner.iter_processes():
                if current_pid == os.getpid():
                    continue
                hit = current_pid in target_pids
                if hit and current_name.lower() in target_names:
                    if bool(current_path):
                        bool(current_path)
                    hit = is_inside(current_path, self.target_norm)
                if not hit:
                    continue
                alive.append((current_pid, current_name))
            alive = list(dict.fromkeys(alive))
            if not alive:
                if round_index > 1:
                    self._log(f'''  第 {round_index} 轮：已无残留进程''', 'ok')
                return None
            self._log(f'''  第 {round_index} 轮：发现 {len(alive)} 个进程''')
            for pid, name in alive:
                if self.dry_run:
                    self._log(f'''  [演练] 将结束进程：{name} (PID {pid})''', 'warn')
                    continue
                (ok, note) = terminate_process(pid)
                if ok:
                    self.report.terminated_processes.append(f'''{name} (PID {pid})''')
                    self._log(f'''  已结束 {name} (PID {pid})''', 'ok')
                    continue
                self._log(f'''  结束 {name} (PID {pid}) 失败：{note}''', 'warn')
            time.sleep(0.8)

    
    def _step_delete_tasks(self = None, tasks = None):
        if not tasks:
            return None
        self._log('【3/7】删除计划任务…')
        for item in tasks:
            payload = self._payload(item)
            if not payload.get('task_name'):
                payload.get('task_name')
            name = self._label(item)
            task_file = payload.get('task_file', '')
            if self.dry_run:
                self._log(f'''  [演练] 将删除计划任务：{name}''', 'warn')
                continue
            (ok, note) = delete_scheduled_task(name, task_file)
            if ok:
                self.report.deleted_tasks.append(name)
                self._confirmed_absent.add(('计划任务', name))
                self._last_delete_ts = time.time()
                self._log(f'''  已删除计划任务：{name}（{note}）''', 'ok')
                continue
            self._fail(f'''计划任务 {name}''', note)

    
    def _step_handle_startup(self = None, startups = None):
        if not startups:
            return None
        self._log('【4/7】清理启动文件夹…')
        for item in startups:
            payload = self._payload(item)
            path = payload.get('file_path', '')
            if not path or os.path.exists(path):
                continue
            if self.dry_run:
                self._log(f'''  [演练] 将删除启动项：{path}''', 'warn')
                continue
            os.remove(path)
            self._log(f'''  已删除启动项：{path}''', 'ok')
        return None
        except OSError:
            None = None
            self._fail(f'''启动项 {path}''', str(exc))
            self._pending.append(path)
            exc = None
            del exc
            continue
            exc = None
            del exc

    
    def _step_backup_registry(self = None, registry = None):
        if registry or self.dry_run:
            return None
        self._log('【5/7】备份注册表…')
        done = set()
        for item in registry:
            payload = self._payload(item)
            hive = payload.get('hive', '')
            subkey = payload.get('subkey', '')
            if hive and subkey or (hive, subkey) in done:
                continue
            done.add((hive, subkey))
            if not self.backup_dir:
                self._log('  备份目录不可写，跳过注册表备份（清理仍会继续）', 'warn')
                registry
            else:
                safe = (HIVE_SHORT.get(hive, hive) + '_' + subkey).replace('\\', '_')
                safe = (lambda .0: pass# WARNING: Decompyle incomplete
)(safe())
                out_file = os.path.join(self.backup_dir, f'''{safe}.reg''')
                (ok, note) = export_reg_key(hive, subkey, out_file)
                if ok:
                    self._log(f'''  已备份：{HIVE_SHORT.get(hive, hive)}\\{subkey}''', 'ok')
                    continue
                self._log(f'''  备份 {subkey} 失败（不影响继续清理）：{note}''', 'warn')
        self.report.backup_dir = self.backup_dir

    
    def _step_clean_registry(self = None, registry = None):
        if not registry:
            return None
        self._log('【6/7】清除注册表项…')
        touched_keys = []
    # WARNING: Decompyle incomplete

    
    def _delete_value(self = None, hive = None, subkey = None, value_name = ('hive', 'str', 'subkey', 'str', 'value_name', 'str', 'return', 'None')):
        key = winreg.OpenKey(HIVES[hive], subkey, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE)
        winreg.DeleteValue(key, value_name)
        None(None, None)
        return None
        with None:
            if not None:
                pass

    
    def _delete_value_hard(self = None, hive = None, subkey = None, value_name = ('hive', 'str', 'subkey', 'str', 'value_name', 'str')):
        '''删单个注册表值，权限不够就先夺所有权再删。

        这里**绝不能**升级成"删整个键"：同一个键下面常常还有别的软件的值，
        删错一个别人就废了。删值和删键是两件事，必须分开。
        '''
        full = f'''{hive}\\{subkey}'''
        (ok, note) = hardcore.take_ownership(full, is_registry = True)
        if not ok:
            return hardcore.DeleteResult(f'''{full} -> {value_name}''', False, 'failed', note)
        
        try:
            self._delete_value(hive, subkey, value_name)
            return hardcore.DeleteResult(f'''{full} -> {value_name}''', True, 'ownership', f'''夺取所有权后删除值（{note}）''')
        except OSError:
            exc = None
            del exc
            return None
            None = 
            del exc


    
    def _delete_key_tree(self = None, hive = None, subkey = None):
        '''递归删除一个键及其全部子键（实现见模块级 delete_reg_tree）。'''
        delete_reg_tree(hive, subkey)

    
    def _prune_empty_key(self = None, hive = None, subkey = None):
        '''向上清理"已无值、也无子键"的空键。

        安全闸：碰到受保护的名字（SOFTWARE / Microsoft / Windows 等）立即停手，
        绝不让递归删到系统主干上。
        '''
        current = subkey
        if '\\' in current:
            leaf = current.rsplit('\\', 1)[-1].lower()
            if leaf in PROTECTED_KEY_NAMES:
                return None
            if len(current.split('\\')) < 3:
                return None
            
            try:
                key = winreg.OpenKey(HIVES[hive], current, 0, winreg.KEY_READ)
                
                try:
                    value_count = winreg.QueryInfoKey(key)[1]
                    subkey_count = winreg.QueryInfoKey(key)[0]
                    winreg.CloseKey(key)
                    if value_count or subkey_count:
                        return None
                    
                    try:
                        winreg.DeleteKey(HIVES[hive], current)
                        self._log(f'''  已移除空键：{HIVE_SHORT.get(hive, hive)}\\{current}''', 'ok')
                        current = current.rsplit('\\', 1)[0]
                        if '\\' in current:
                            continue
                        return None
                        return None
                        except OSError:
                            return None
                        except OSError:
                            winreg.CloseKey(key)
                            return None
                    except OSError:
                        return None




    
    def _step_remove_files(self = None):
        pass
    # WARNING: Decompyle incomplete

    
    def _remove_tree(self = None, path = None):
        '''自底向上删一棵树，每一项删不掉就地攻坚。

        两个关键点：
        1) 必须用长路径前缀遍历。os.walk 走普通路径时，只要某层路径超过 MAX_PATH
           就直接返回空 —— 树里有什么都不知道，更别说删。
        2) 不能一失败就推给"重启后删除"。绝大多数失败是权限/属性问题，
           当场能解决；只有真被句柄占住的才值得等重启。
        '''
        for attempt in range(3):
            if not hardcore.exists_hard(path):
                range(3)
                return None
            self._remove_tree_once(path)
            if not hardcore.exists_hard(path):
                if not attempt == 0 and self.watch_seconds > 0 and self.dry_run:
                    time.sleep(0.4)
                    if not hardcore.exists_hard(path):
                        pass
                    
                elif not attempt < 2:
                    continue
            self._log(f'''  {path} 复查发现仍有残留，再删一轮…''', 'warn')
        if not hardcore.exists_hard(path):
            self._confirmed_absent.add(('目录', path))
            if path == self.target_dir:
                self._log('  目标目录已彻底删除', 'ok')
                return None
            self._log(f'''  关联目录已彻底删除：{path}''', 'ok')
            return None
    # WARNING: Decompyle incomplete

    
    def _remove_tree_once(self = None, path = None):
        '''走一遍完整的"由深到浅"删除。'''
        scan_root = hardcore.long_path(path)
        for root_dir, sub_dirs, files in os.walk(scan_root, topdown = False):
            for filename in files:
                full = os.path.join(root_dir, filename)
                self._note_rebuilt(full)
                result = hardcore.delete_file_hard(full)
                if result.ok:
                    self._note_hardcore(result, full)
                    continue
                if not hardcore.exists_hard(full):
                    continue
                self._pending.append(_strip_long(full))
            for None in sub_dirs:
                full = os.path.join(root_dir, dirname)
                result = hardcore.delete_dir_hard(full)
                if result.ok:
                    self._note_hardcore(result, full)
                    continue
                if not hardcore.exists_hard(full):
                    continue
                self._pending.append(_strip_long(full))
        self._sweep_rebuilt_tasks()
        hardcore.delete_dir_hard(path) = None
        if result.ok:
            self._note_hardcore(result, path)
            return None

    
    def _sweep_rebuilt_tasks(self = None):
        '''把"删掉之后又出现"的任务定义文件逮住：记一笔，再删一次。'''
        for name, task_file in list(self._task_files.items()):
            if not task_file:
                continue
            if not hardcore.exists_hard(task_file):
                continue
            self._note_rebuilt(task_file)
            hardcore.delete_file_hard(task_file)

    
    def _note_rebuilt(self = None, path = None):
        '''删之前先看一眼：这东西是不是刚被我们删过、又长出来了。

        为什么非要在删除时判断：
          守护进程写回文件的时间点，可能正好落在"删完任务"和"删目录"之间。
          这时第二遍删除会顺手把它清掉，观察期自然什么也看不到，
          用户会以为"没有守护"，实际是守护刚出手就被按住了。
          记录下来，反制逻辑才知道该去拆谁。
        '''
        pass
    # WARNING: Decompyle incomplete

    
    def _note_hardcore(self = None, result = None, path = None):
        '''记录"一级手段没删掉、靠攻坚删掉"的项，方便用户知道哪里卡过。'''
        if result.method in ('normal', 'pending'):
            return None
        self.report.hardcore_fixed.append({
            'path': _strip_long(path),
            'method': result.method,
            'detail': result.detail })
        self._log(f'''    攻坚[{result.method}] {_strip_long(path)} —— {result.detail}''', 'warn')

    
    def _step_schedule_reboot(self = None):
        pass
    # WARNING: Decompyle incomplete

    
    def _has_process_from_target(self = None):
        '''目标目录（或关联目录）里的可执行文件是不是又跑起来了。'''
        for pid, _name, path in scanner.iter_processes():
            if not pid == os.getpid() or path:
                continue
            if is_inside(path, self.target_norm):
                scanner.iter_processes()
                return True
            for extra in self.extra_dirs:
                if not is_inside(path, normalize_path(extra)):
                    continue
                self.extra_dirs
                return True
        return False

    
    def _step_watch(self = None):
        '''清理完成后盯一段时间：有没有东西被重新创建。

        为什么这一步不能省：
          「删除成功」只代表那一刻删掉了。如果还有守护任务在跑，
          几秒后它就会把注册表、计划任务甚至整个目录重建回来。
          不盯着看，用户只能在下次重启后自己发现"又有了" ——
          而那时候程序已经退出，什么都查不到了。
        '''
        if self.dry_run or self.watch_seconds <= 0:
            return None
        items = guard.build_watch_list(self.target_dir, self.findings, self.extra_dirs, process_checker = self._has_process_from_target)
        if not items:
            return None
        self._log(f'''【观察】清理完成，盯 {self.watch_seconds:.0f} 秒看有没有东西被重建…''')
        first = guard.watch(items, seconds = self.watch_seconds, on_tick = self._watch_tick, cancel = self._cancel, assume_absent = self._confirmed_absent)
        if self._rebuild_seen:
            first.regrown = list(self._rebuild_seen) + list(first.regrown)
        self.report.watch_seconds = first.seconds
        self.report.watch_rounds = 1
        if not first.self_healing:
            self._log(f'''  观察 {first.seconds:.0f}s：没有发现重建，源头确实断了''', 'ok')
            return None
        self._log(f'''  ⚠ 观察到 {len(first.regrown)} 项被重新创建：''', 'warn')
        for item in first.regrown:
            self._log(f'''    · {item['kind']} {item['name']} —— {item['detail']}''', 'warn')
        acted = self._counter_regrow(first.regrown)
        if not acted:
            self.report.self_healing = True
            self.report.regrown = first.regrown
            self._log('  重建来源不是服务/任务（可能是有进程在写），建议进安全模式后再清一次', 'error')
            return None
        self._purge_regrown_paths()
        self._log('  反制完成，再观察一轮确认…')
        second = guard.watch(items, seconds = min(self.watch_seconds, 15), on_tick = self._watch_tick, cancel = self._cancel, assume_absent = self._confirmed_absent)
        self.report.watch_seconds = round(first.seconds + second.seconds, 1)
        self.report.watch_rounds = 2
        if second.self_healing:
            self.report.self_healing = True
            self.report.regrown = second.regrown
            self._log(f'''  反制后仍有 {len(second.regrown)} 项被重建：''', 'error')
            for item in second.regrown:
                self._log(f'''    · {item['kind']} {item['name']} —— {item['detail']}''', 'error')
            self._log('  这是顽固守护（常见于安全软件保护或驱动守卫）。建议重启进安全模式再清一次 —— 安全模式下第三方驱动和服务都不加载，源头是断的。', 'error')
            return None
        self.report.self_healing = False
        self.report.regrown = first.regrown
        self._log('  反制成功：断掉守护源之后，东西没有再回来', 'ok')

    
    def _watch_tick(self = None, elapsed = None, regrown = None):
        if self._on_watch:
            
            try:
                self._on_watch(elapsed, regrown)
                return None
                return None
            except Exception:
                return None


    
    def _counter_regrow(self = None, regrown = None):
        '''针对"又长回来"的服务/任务，把源头再断一次。返回是否执行了反制。

        为什么反制只认服务/任务：
          目录和注册表被重建，是"结果"不是"原因"。真正在重建它们的是某个服务或任务，
          把那个东西断掉，重建才会停止。
        '''
        pass
    # WARNING: Decompyle incomplete

    
    def _purge_regrown_paths(self = None):
        '''反制之后，把重新长出来的目录再删一遍。

        只是"再删一次"，不做任何额外判断 —— 目录既然被重建，
        说明守护源刚才确实在工作，现在源头断了，再删就是终局。
        '''
        for path in [
            self.target_dir] + list(self.extra_dirs):
            if not path or os.path.exists(path):
                continue
            self._log(f'''  二次删除被重建的目录：{path}''', 'warn')
            self._remove_tree(path)

    
    def _step_diagnose_residual(self = None):
        '''把最终没清掉的项逐条诊断：为什么删不掉、下一步该做什么。

        这一步是"一点不剩"承诺的兜底。做不到"全清"的时候，
        至少要让用户手里有一份明确的清单，而不是一句"有 8 项失败"。
        '''
        leftovers = []
        for path in list(self.report.pending_reboot) + list(self._pending):
            if path in leftovers:
                continue
            if not hardcore.exists_hard(path):
                continue
            leftovers.append(path)
        for entry in self._unremovable:
            self.report.residual.append({
                'path': entry,
                'reason': '注册表项无法删除（受系统保护）',
                'hint': '重启后再跑一次；仍失败说明该键被系统组件占用，通常不影响软件卸载结果',
                'error_code': 5,
                'lockers': [] })
        if not leftovers:
            if self._unremovable:
                self._log('【收尾】注册表侧仍有删不掉的项：', 'warn')
                for entry in self._unremovable:
                    self._log(f'''    · {entry}''', 'warn')
            return None
        self._log('【收尾】下面这些暂时没清掉，逐条说明原因与处理办法：', 'warn')
        if self.report.need_reboot:
            self._log('  （其中已登记「重启后删除」的，重启时会由系统在开机早期自动删掉）', 'warn')
        for path in leftovers:
            item = hardcore.diagnose(path)
            self.report.residual.append({
                'path': _strip_long(path),
                'reason': item.reason,
                'hint': item.hint,
                'error_code': item.error_code,
                'lockers': item.lockers })
            self._log(f'''    · {_strip_long(path)}''', 'warn')
            self._log(f'''      原因：{item.reason}｜处理：{item.hint}''', 'warn')

    
    def _write_logs(self = None):
        if self.dry_run:
            return None
        if not self.backup_dir:
            self.backup_dir
        base_dir = os.path.join(os.environ.get('TEMP', '.'), 'residue_cleaner_logs')
        
        try:
            os.makedirs(base_dir, exist_ok = True)
            json_path = os.path.join(base_dir, f'''clean_report_{self._stamp}.json''')
            txt_path = os.path.join(base_dir, f'''clean_report_{self._stamp}.txt''')
            
            try:
                fh = open(json_path, 'w', encoding = 'utf-8')
                json.dump(self.report.to_dict(), fh, ensure_ascii = False, indent = 2)
                
                try:
                    None(None, None)
                    fh = open(txt_path, 'w', encoding = 'utf-8')
                    fh.write(f'''清理报告  目标目录：{self.target_dir}\n''')
                    fh.write(f'''生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n''')
                    fh.write('------------------------------------------------------------\n')
                    for line in self.report.summary_lines():
                        fh.write(line + '\n')
                    if self.report.related_dirs:
                        fh.write('\n[连带清理的其它落地目录]\n')
                        for path in self.report.related_dirs:
                            fh.write(f'''  {path}\n''')
                    if self.report.guard_sources:
                        fh.write('\n[扫描阶段识别出的自愈源]\n')
                        for source in self.report.guard_sources:
                            fh.write(f'''  {source['kind']} {source['name']} —— {source['reason']}\n''')
                    if self.report.watch_seconds:
                        fh.write('\n[自愈检测]\n')
                        fh.write(f'''  观察时长：{self.report.watch_seconds}s，轮次：{self.report.watch_rounds}\n''')
                        if self.report.self_healing:
                            fh.write(f'''  结论：仍有 {len(self.report.regrown)} 项被重建\n''')
                            for item in self.report.regrown:
                                fh.write(f'''    {item['kind']} {item['name']} —— {item['detail']}\n''')
                            fh.write('  建议：重启进安全模式后再清一次（安全模式下第三方驱动/服务不加载）\n')
                        else:
                            fh.write('  结论：没有发现重建，源头已断\n')
                    if self.report.pending_reboot:
                        fh.write('\n[需重启后删除]\n')
                        for path in self.report.pending_reboot:
                            fh.write(f'''  {path}\n''')
                    if self.report.failures:
                        fh.write('\n[失败项]\n')
                        for failure in self.report.failures:
                            fh.write(f'''  {failure['item']} —— {failure['reason']}\n''')
                        
                        try:
                            None(None, None)
                            self.report.log_file = txt_path
                            self._log(f'''  报告已生成：{txt_path}''', 'ok')
                            return None
                            except OSError:
                                return None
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
                                    return None









def clean(target_dir, findings, dry_run = None, log = dataclass, watch_seconds = None, on_watch = (False, None, 20, None, None), cancel = ('target_dir', 'str', 'findings', 'list', 'dry_run', 'bool', 'watch_seconds', 'float', 'return', 'CleanReport')):
    '''对外入口。'''
    return Cleaner(target_dir, findings, dry_run = dry_run, log = log, watch_seconds = watch_seconds, on_watch = on_watch, cancel = cancel).run()

