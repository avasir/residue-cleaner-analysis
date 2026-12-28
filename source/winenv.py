# Source Generated with Decompyle++
# File: winenv.pyc (Python 3.12)

'''系统环境探测：本文件只读，不修改任何东西。

为什么单独成一个文件
--------------------
界面、扫描、执行三处都需要回答同样几个问题：
  · 现在是不是管理员？
  · 现在是不是安全模式？（决定了"删不掉"时该不该引导用户换环境）
  · 系统开机多久了？（用来判断"上次清理之后有没有重启过"）
把它们收在一处，比在三个文件里各抄一遍 ctypes 调用靠谱 —— 这些调用的
argtypes/restype 一旦漏写，64 位下返回值会被截断，症状是"偶尔判断错"，极难查。

调用约定上的坑（都踩过）
------------------------
1) 所有 Win32 函数必须显式声明 argtypes/restype。HANDLE 在 64 位下是 8 字节，
   不声明会被当成 32 位 int 截断。
2) 用 use_last_error=True 打开 DLL，配合 ctypes.get_last_error() 取错误码；
   直接读 errno 拿到的是 Python 自己的，不是 Win32 的。
3) GetTickCount64 的返回值是 64 位毫秒，restype 必须写 c_ulonglong，
   否则运行 49.7 天以上会回绕（GetTickCount 的经典坑）。
'''
from __future__ import annotations
import ctypes
import os
import sys
from ctypes import wintypes
user32 = ctypes.WinDLL('user32', use_last_error = True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error = True)
shell32 = ctypes.WinDLL('shell32', use_last_error = True)
SM_CLEANBOOT = 67
user32.GetSystemMetrics.argtypes = [
    ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
kernel32.GetTickCount64.argtypes = []
kernel32.GetTickCount64.restype = ctypes.c_ulonglong
shell32.IsUserAnAdmin.argtypes = []
shell32.IsUserAnAdmin.restype = wintypes.BOOL

def is_admin():
    '''当前进程是否以管理员身份运行。

    很多动作（停服务、写 HKLM、删 System32\\drivers 下的文件）没有它一定失败，
    所以界面要在动手前就明确告诉用户，而不是等失败了才报"拒绝访问"。
    '''
    
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False



def safe_mode_state():
    '''返回 0（正常启动）/ 1（安全模式）/ 2（带网络的安全模式）。

    为什么关心这个：自保护强的软件（360 系最典型）在正常模式下，
    它的驱动会拦住对自身文件的删除，连管理员也删不掉。
    安全模式下第三方驱动不加载，才是真正能清干净的环境。
    '''
    
    try:
        return int(user32.GetSystemMetrics(SM_CLEANBOOT))
    except Exception:
        return 0



def is_safe_mode():
    return safe_mode_state() != 0


def safe_mode_label():
    '''给界面用的一句话说明。'''
    state = safe_mode_state()
    if state == 1:
        return '安全模式'
    if state == 2:
        return '带网络的安全模式'
    return '正常模式'


def uptime_seconds():
    '''系统已经开机多少秒。

    用途：判断"上次清理之后有没有重启过"。做法是比较两次开机时长：
    如果这次读到的时间比记录里的小，说明中间重启过（开机时长被清零了）。
    这比"看时间戳差几分钟"可靠 —— 用户完全可能清理完过一小时才重启。
    '''
    
    try:
        return kernel32.GetTickCount64() / 1000
    except Exception:
        return 0



def system_drive():
    '''系统盘根目录，例如 C:\\。

    深度扫描默认只扫这个盘：其它盘要么是数据盘（不该有安装目录），
    要么是移动硬盘（扫起来极慢且随时可能拔掉）。
    '''
    root = os.environ.get('SystemDrive')
    if root and len(root) == 2 and root[1] == ':':
        return root + '\\'
    if not None.environ.get('SystemRoot'):
        None.environ.get('SystemRoot')
    return 'C:\\Windows'[:3]


def windows_label():
    '''给报告用的系统版本描述，例如 "Windows 11 (build 26100, 64 位)"。'''
    
    try:
        info = sys.getwindowsversion()
        names = {
            10: 'Windows 10/11',
            6: 'Windows 7/8' }
        family = names.get(info.major, f'''Windows {info.major}.{info.minor}''')
        if info.major == 10 and info.build >= 22000:
            family = 'Windows 11'
        elif info.major == 10:
            family = 'Windows 10'
        bits = '64 位' if ctypes.sizeof(ctypes.c_void_p) == 8 else '32 位'
        return f'''{family} (build {info.build}, {bits})'''
    except Exception:
        return '未知'



def environment_summary():
    '''一次性把界面/报告需要的环境信息打包，省得各处分别调用。'''
    if is_admin():
        return {
            'admin': is_admin(),
            'safe_mode': safe_mode_state(),
            'safe_mode_label': safe_mode_label(),
            'uptime_seconds': round(uptime_seconds(), 1),
            'system_drive': system_drive(),
            'windows': windows_label(),
            'elevated_hint': '' }
    return {
        'admin': None,
        'safe_mode': is_admin(),
        'safe_mode_label': safe_mode_state(),
        'uptime_seconds': safe_mode_label(),
        'system_drive': round(uptime_seconds(), 1),
        'windows': system_drive(),
        'elevated_hint': windows_label() }

if __name__ == '__main__':
    import json
    print(json.dumps(environment_summary(), ensure_ascii = False, indent = 2))
    return None
