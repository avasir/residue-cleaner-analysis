# Source Generated with Decompyle++
# File: cleaner_gui.pyc (Python 3.12)

'''图形界面：残留清理工具。

界面职责只有三件事：收路径、把扫描结果摆给人看、把确认后的清单交给执行引擎。
所有真正的判断逻辑都在 scanner.py / executor.py 里，界面不做任何业务决策。
'''
from __future__ import annotations
import ctypes
import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
import traceback
import webbrowser
from datetime import datetime
from tkinter import filedialog, messagebox, ttk
import executor
import scanner
import verify as verify_mod
import winenv
APP_TITLE = '残留清理工具'
APP_VERSION = '3.5'
BG_PAGE = '#F3F5F8'
BG_CARD = '#FFFFFF'
BORDER = '#E3E8EF'
TEXT = '#1F2937'
TEXT_SUB = '#6B7280'
BLUE = '#2563EB'
BLUE_HOVER = '#1D4ED8'
RED = '#DC2626'
RED_HOVER = '#B91C1C'
GREEN = '#16A34A'
AMBER = '#D97706'
CATEGORY_LABELS = [
    ('process', '进程', '正在运行的程序，是「文件被占用」的直接原因'),
    ('service', '服务', '后台常驻程序，会把杀掉的进程重新拉起来'),
    ('driver', '驱动', '内核级组件，锁住文件，是删不掉的根'),
    ('driver_file', '目录外驱动文件', '装在 System32\\drivers 下，不在你给的目录里，只能靠重启删除'),
    ('task', '计划任务', '定时任务，会把删掉的东西装回来'),
    ('registry', '注册表', '卸载信息与路径记录，geek 类工具找不到它多半卡在这'),
    ('startup', '启动项', '开机自启，重启后自动复活'),
    ('related', '关联目录', '同一软件在别处留下的数据/缓存目录，不清就等于没清干净')]

def enable_dpi_awareness():
    '''让界面在高分屏上不发虚。必须在创建窗口之前调用。'''
    
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return None
    except Exception:
        ctypes.windll.user32.SetProcessDPIAware()
        return None
        except Exception:
            return None


LOG_DIR_NAME = 'logs'
_log_lock = threading.Lock()
_log_dir_override = ''

def set_log_dir(path = None):
    '''把日志目录临时改到别处。

    只为自检服务：自检跑完不该在交付目录里留下一个 logs 目录。
    正常运行时不调用它，日志就落在 exe 旁边的 logs\\ 下。
    '''
    global _log_dir_override
    if not path:
        path
    _log_dir_override = ''


def append_log_file(text = None):
    '''把一行日志追加到程序旁边的 logs/app_YYYYMMDD.log。

    为什么界面里已经有日志区、还要落盘：
    这工具是给同事用的。出问题时对方只会说"它报错了"，拿不到任何证据。
    落盘之后，让他把 logs 目录发来就能定位 —— 这是运维工具该有的样子。
    写失败一律静默，日志绝不能变成新的故障源。
    '''
    
    try:
        if not _log_dir_override:
            _log_dir_override
        base = os.path.join(scanner.app_dir(), LOG_DIR_NAME)
        os.makedirs(base, exist_ok = True)
        path = os.path.join(base, datetime.now().strftime('app_%Y%m%d.log'))
        stamp = datetime.now().strftime('%H:%M:%S')
        _log_lock
        fh = open(path, 'a', encoding = 'utf-8')
        fh.write(f'''[{stamp}] {text}\n''')
        None(None, None)
        
        try:
            None(None, None)
            return None
            with None:
                if not None:
                    pass
            continue
            with None:
                if not None:
                    pass
            
            try:
                return None
                
                try:
                    pass
                except OSError:
                    return None






def install_exception_handler(root = None, selftest = None):
    '''接住界面回调里的未捕获异常。

    为什么必须做：Tk 默认只把异常打到 stderr，而打包成 --windowed 的 exe
    根本没有 stderr —— 结果就是"点了没反应，程序还活着"，用户完全无从下手。
    所以这里自己接住：写进日志文件、打印一份、再明确告诉用户证据在哪儿。
    '''
    pass
# WARNING: Decompyle incomplete


def export_scan_report(result = None, base_dir = None, version = None):
    '''把一次扫描结果落成体检报告（txt + json），返回 (txt 路径, json 路径)。

    刻意做成**不依赖界面**的纯函数：不弹窗、不开浏览器、不碰全局状态。
    好处有两个：
      1) 自检脚本能直接调它，验证产出的文件内容对不对（否则只能靠人点按钮看）；
      2) 以后要做命令行版，直接复用，不用把界面逻辑抄一遍。
    '''
    os.makedirs(base_dir, exist_ok = True)
# WARNING: Decompyle incomplete


def apply_window_icon(root = None):
    '''给主窗口装上图标，返回实际生效的方式（用于自检断言）。

    为什么要设两次（.ico + .png）：
      - iconbitmap(.ico) 走 Windows 原生路径，标题栏、任务栏、Alt+Tab 都会跟随；
      - iconphoto(.png) 走 Tk 跨平台路径，个别高 DPI 缩放下 ico 会被忽略，png 能兜住。
      两条都设，任意一条生效就不会退回默认图标。

    两个坑：
      1. 路径必须是绝对路径。相对路径按"当前工作目录"解析，用户从别处启动就
         静默失败 —— 不抛异常，图标直接变成系统默认，很难发现。
      2. PhotoImage 必须留一个引用（self._icon_photo）。Tk 的图片对象没人引用
         会被垃圾回收，表现是图标变成一块空白。
    '''
    base = scanner.resource_dir()
    applied = []
    ico_path = os.path.join(base, 'assets', 'app.ico')
    if os.path.isfile(ico_path):
        
        try:
            root.iconbitmap(default = ico_path)
            applied.append('ico')
            png_path = os.path.join(base, 'assets', 'app_64.png')
            if os.path.isfile(png_path):
                
                try:
                    image = tk.PhotoImage(file = png_path)
                    root.iconphoto(True, image)
                    root._icon_photo = image
                    applied.append('png')
                    return '+'.join(applied)
                    except tk.TclError:
                        exc = None
                        print(f'''[图标] iconbitmap 失败：{exc}''')
                        exc = None
                        del exc
                        continue
                        exc = None
                        del exc
                except tk.TclError:
                    exc = None
                    print(f'''[图标] iconphoto 失败：{exc}''')
                    exc = None
                    del exc
                    continue
                    exc = None
                    del exc




class CleanerApp:
    
    def __init__(self = None, root = None):
        self.root = root
        self.icon_mode = apply_window_icon(root)
        self.scan_result = None
        self.checked = set()
        self.message_queue = queue.Queue()
        self.busy = False
        self._item_index = { }
        self._cat_nodes = { }
        self.last_target = ''
        self._busy_started = 0
        self._busy_hint = '处理中'
        self.selftest = '--selftest' in sys.argv
        self._setup_style()
        self._build_ui()
        install_exception_handler(self.root, self.selftest)
        self._poll_queue()
        self._tick_busy()
        self._log(f'''{APP_TITLE} v{APP_VERSION} 已就绪''')
        self._log(f'''运行环境：{winenv.windows_label()} · {winenv.safe_mode_label()}''')
        if not executor.is_admin():
            self._log('当前不是管理员权限：可以扫描，但停机/删服务/清注册表会失败。', 'error')
            self._log('请关掉本程序，右键 exe 选择「以管理员身份运行」。', 'warn')
        else:
            self._log('已获得管理员权限，可以执行完整清理。', 'ok')
        if winenv.is_safe_mode():
            self._log('当前是安全模式 —— 这正是清理自保护类软件最有效的环境（第三方驱动不加载，文件不会被锁）。', 'ok')
        self.root.after(600, self._check_pending_after_reboot)

    
    def _env_text(self = None):
        if winenv.is_admin():
            return ' · '.join([
                winenv.windows_label(),
                winenv.safe_mode_label(),
                '管理员权限'])
        return None([
            ' · '.join,
            winenv.windows_label(),
            winenv.safe_mode_label()])

    
    def _env_color(self = None):
        '''横幅配色：非管理员是硬伤（红），安全模式是好事（绿），其余平常色。'''
        if not winenv.is_admin():
            return RED
        if None.is_safe_mode():
            return GREEN

    
    def _setup_style(self = None):
        style = ttk.Style()
        
        try:
            style.theme_use('clam')
            style.configure('Result.Treeview', background = BG_CARD, fieldbackground = BG_CARD, foreground = TEXT, rowheight = 26, borderwidth = 0, font = ('Microsoft YaHei', 10))
            style.configure('Result.Treeview.Heading', background = '#F8FAFC', foreground = TEXT_SUB, relief = 'flat', font = ('Microsoft YaHei', 10))
            style.map('Result.Treeview', background = [
                ('selected', '#DBEAFE')], foreground = [
                ('selected', TEXT)])
            style.configure('Vertical.TScrollbar', background = '#E5E7EB', troughcolor = BG_CARD, borderwidth = 0, arrowsize = 12)
            style.configure('Busy.Horizontal.TProgressbar', troughcolor = '#EEF2F7', background = BLUE, borderwidth = 0, thickness = 4)
            return None
        except tk.TclError:
            continue


    
    def _make_card(self = None, parent = None, title = None):
        '''做一个白底卡片：外层负责边距，内层负责内容。'''
        outer = tk.Frame(parent, bg = BG_PAGE)
        outer.pack(fill = 'x', padx = 16, pady = (0, 10))
        card = tk.Frame(outer, bg = BG_CARD, highlightbackground = BORDER, highlightthickness = 1)
        card.pack(fill = 'x')
        if title:
            bar = tk.Frame(card, bg = BG_CARD)
            bar.pack(fill = 'x', padx = 14, pady = (10, 0))
            tk.Label(bar, text = title, bg = BG_CARD, fg = TEXT, font = ('Microsoft YaHei', 10, 'bold')).pack(side = 'left')
        return card

    
    def _make_button(self, parent, text, command, kind, width = ('primary', 12)):
        pass
    # WARNING: Decompyle incomplete

    
    def _build_ui(self = None):
        self.root.configure(bg = BG_PAGE)
        self.root.title(f'''{APP_TITLE} v{APP_VERSION}''')
        self.root.geometry('1060x800')
        self.root.minsize(940, 700)
        header = tk.Frame(self.root, bg = BG_PAGE)
        header.pack(fill = 'x', padx = 16, pady = (14, 10))
        tk.Label(header, text = APP_TITLE, bg = BG_PAGE, fg = TEXT, font = ('Microsoft YaHei', 15, 'bold')).pack(side = 'left')
        tk.Label(header, text = '按目录反查 · 先体检后动手', bg = BG_PAGE, fg = TEXT_SUB, font = ('Microsoft YaHei', 10)).pack(side = 'left', padx = (10, 0), pady = (4, 0))
        self.env_var = tk.StringVar(value = self._env_text())
        self.env_label = tk.Label(self.root, textvariable = self.env_var, bg = BG_CARD, fg = self._env_color(), font = ('Microsoft YaHei', 9), anchor = 'w', padx = 10, pady = 5, highlightbackground = BORDER, highlightthickness = 1)
        self.env_label.pack(fill = 'x', padx = 16, pady = (0, 10))
        card1 = self._make_card(self.root, '① 目标目录（要清理的软件安装目录）')
        row = tk.Frame(card1, bg = BG_CARD)
        row.pack(fill = 'x', padx = 14, pady = (8, 4))
        self.path_var = tk.StringVar()
        entry = tk.Entry(row, textvariable = self.path_var, font = ('Microsoft YaHei', 10), relief = 'flat', bg = '#F9FAFB', fg = TEXT, insertbackground = TEXT, highlightbackground = BORDER, highlightthickness = 1)
        entry.pack(side = 'left', fill = 'x', expand = True, ipady = 6, padx = (0, 8))
        self._make_button(row, '浏览…', self.browse_dir, kind = 'ghost', width = 8).pack(side = 'left')
        opts = tk.Frame(card1, bg = BG_CARD)
        opts.pack(fill = 'x', padx = 14, pady = (2, 2))
        self.deep_var = tk.BooleanVar(value = False)
        tk.Checkbutton(opts, text = '深度扫描（按目录名全盘查找同款目录，较慢，默认 45 秒上限）', variable = self.deep_var, bg = BG_CARD, fg = TEXT, activebackground = BG_CARD, selectcolor = BG_CARD, font = ('Microsoft YaHei', 9), anchor = 'w', highlightthickness = 0, bd = 0).pack(side = 'left')
        opts2 = tk.Frame(card1, bg = BG_CARD)
        opts2.pack(fill = 'x', padx = 14, pady = (0, 6))
        self.auto_verify_var = tk.BooleanVar(value = True)
        tk.Checkbutton(opts2, text = '清理后自动复检（推荐）', variable = self.auto_verify_var, bg = BG_CARD, fg = TEXT, activebackground = BG_CARD, selectcolor = BG_CARD, font = ('Microsoft YaHei', 9), anchor = 'w', highlightthickness = 0, bd = 0).pack(side = 'left')
        self.watch_var = tk.BooleanVar(value = True)
        tk.Checkbutton(opts2, text = '清理后观察 20 秒（检测是否被软件自动重建）', variable = self.watch_var, bg = BG_CARD, fg = TEXT, activebackground = BG_CARD, selectcolor = BG_CARD, font = ('Microsoft YaHei', 9), anchor = 'w', highlightthickness = 0, bd = 0).pack(side = 'left', padx = (18, 0))
        tk.Label(card1, text = '例：C:\\Program Files (x86)\\Ludashi     提示：先填目录 → 点扫描 → 看清清单 → 再清理', bg = BG_CARD, fg = TEXT_SUB, font = ('Microsoft YaHei', 9)).pack(anchor = 'w', padx = 14, pady = (0, 10))
        card2 = self._make_card(self.root, '')
        actions = tk.Frame(card2, bg = BG_CARD)
        actions.pack(fill = 'x', padx = 14, pady = (10, 6))
        self.btn_scan = self._make_button(actions, '开始扫描', self.start_scan, 'primary', 12)
        self.btn_scan.pack(side = 'left')
        self.btn_clean = self._make_button(actions, '执行清理', self.start_clean, 'danger', 12)
        self.btn_clean.pack(side = 'left', padx = 8)
        self.btn_dry = self._make_button(actions, '演练一次', self.start_dry_run, 'ghost', 10)
        self.btn_dry.pack(side = 'left')
        self.btn_verify = self._make_button(actions, '复检残留', self.start_verify, 'ghost', 10)
        self.btn_verify.pack(side = 'left', padx = 8)
        self.summary_var = tk.StringVar(value = '尚未扫描')
        tk.Label(actions, textvariable = self.summary_var, bg = BG_CARD, fg = TEXT_SUB, font = ('Microsoft YaHei', 10)).pack(side = 'right')
        actions2 = tk.Frame(card2, bg = BG_CARD)
        actions2.pack(fill = 'x', padx = 14, pady = (0, 10))
        self.btn_export = self._make_button(actions2, '导出体检报告', self.export_report, 'ghost', 12)
        self.btn_export.pack(side = 'left')
        self.btn_open = self._make_button(actions2, '打开报告目录', self.open_backups, 'ghost', 12)
        self.btn_open.pack(side = 'left', padx = 8)
        tk.Label(actions2, text = '「复检残留」只读：清完再扫一遍，告诉你还剩什么', bg = BG_CARD, fg = TEXT_SUB, font = ('Microsoft YaHei', 9)).pack(side = 'right')
        self.btn_clean.config(state = 'disabled')
        self.btn_dry.config(state = 'disabled')
        self.btn_export.config(state = 'disabled')
        self.btn_verify.config(state = 'disabled')
        self.progress = ttk.Progressbar(card2, mode = 'indeterminate', style = 'Busy.Horizontal.TProgressbar')
        card3 = self._make_card(self.root, '② 扫描结果（单击一行可勾选/取消，不勾的不会被清理）')
        wrapper = tk.Frame(card3, bg = BG_CARD)
        wrapper.pack(fill = 'both', expand = True, padx = 14, pady = (8, 12))
        columns = ('name', 'detail', 'reason')
        self.tree = ttk.Treeview(wrapper, columns = columns, show = 'tree headings', style = 'Result.Treeview', height = 12, selectmode = 'browse')
        self.tree.heading('#0', text = '类别 / 项目')
        self.tree.heading('name', text = '名称')
        self.tree.heading('detail', text = '详情')
        self.tree.heading('reason', text = '判定依据')
        self.tree.column('#0', width = 250, anchor = 'w')
        self.tree.column('name', width = 180, anchor = 'w')
        self.tree.column('detail', width = 380, anchor = 'w')
        self.tree.column('reason', width = 200, anchor = 'w')
        scroll = ttk.Scrollbar(wrapper, orient = 'vertical', command = self.tree.yview, style = 'Vertical.TScrollbar')
        self.tree.configure(yscrollcommand = scroll.set)
        self.tree.pack(side = 'left', fill = 'both', expand = True)
        scroll.pack(side = 'right', fill = 'y')
        self.tree.bind('<Button-1>', self.on_tree_click)
        self.tree.bind('<Double-1>', self.on_tree_click)
        card4 = self._make_card(self.root, '③ 运行日志')
        log_wrap = tk.Frame(card4, bg = BG_CARD)
        log_wrap.pack(fill = 'both', expand = True, padx = 14, pady = (8, 12))
        self.log_text = tk.Text(log_wrap, height = 9, wrap = 'word', bg = '#F9FAFB', fg = TEXT, relief = 'flat', font = ('Consolas', 9), padx = 8, pady = 6, highlightbackground = BORDER, highlightthickness = 1)
        log_scroll = ttk.Scrollbar(log_wrap, orient = 'vertical', command = self.log_text.yview, style = 'Vertical.TScrollbar')
        self.log_text.configure(yscrollcommand = log_scroll.set, state = 'disabled')
        self.log_text.pack(side = 'left', fill = 'both', expand = True)
        log_scroll.pack(side = 'right', fill = 'y')
        self.log_text.tag_config('info', foreground = TEXT_SUB)
        self.log_text.tag_config('ok', foreground = GREEN)
        self.log_text.tag_config('warn', foreground = AMBER)
        self.log_text.tag_config('error', foreground = RED)

    
    def _log(self = None, message = None, level = None):
        self.message_queue.put(('log', (message, level)))
        append_log_file(f'''[{level}] {message}''')

    
    def _poll_queue(self = None):
        '''从后台线程收消息。

        tkinter 不是线程安全的，所有界面更新必须回到主线程做，
        所以后台只往队列里丢消息，由这里统一消费。
        '''
        
        try:
            (kind, payload) = self.message_queue.get_nowait()
            if kind == 'log':
                (message, level) = payload
                self.log_text.config(state = 'normal')
                self.log_text.insert('end', message + '\n', level)
                self.log_text.see('end')
                self.log_text.config(state = 'disabled')
            elif kind == 'scan_done':
                self.on_scan_done(payload)
            elif kind == 'watch_tick':
                (elapsed, regrown) = payload
                text = f'''观察中 · 已用 {elapsed:.0f}s'''
                if regrown:
                    text += f''' · 已发现 {regrown} 项被重建'''
                self.summary_var.set(text)
            elif kind == 'clean_done':
                self.on_clean_done(payload)
            elif kind == 'verify_done':
                self.on_verify_done(payload)
            elif kind == 'error':
                self.set_busy(False)
                self._raw_log(f'''[异常] {payload}''', 'error')
                if not self.selftest:
                    messagebox.showerror('出错了', str(payload))
            continue
        except queue.Empty:
            pass

        self.root.after(120, self._poll_queue)

    
    def _raw_log(self, message, level):
        self.log_text.config(state = 'normal')
        self.log_text.insert('end', message + '\n', level)
        self.log_text.see('end')
        self.log_text.config(state = 'disabled')

    
    def set_busy(self = None, busy = None, hint = None):
        '''进入/退出忙碌态。

        hint 是给人看的一句话（"扫描中""清理中""复检中"），
        配合 _tick_busy 每 0.5 秒刷出已用秒数——比一个转圈的鼠标指针有用得多。
        '''
        self.busy = busy
        state = 'disabled' if busy else 'normal'
        self.btn_scan.config(state = state)
        has_result = self.scan_result is not None
        self.btn_clean.config(state = 'normal' if not has_result and busy else 'disabled')
        self.btn_dry.config(state = 'normal' if not has_result and busy else 'disabled')
        self.btn_export.config(state = 'normal' if not has_result and busy else 'disabled')
        self.btn_verify.config(state = 'normal' if not has_result and busy else 'disabled')
        if busy:
            self._busy_started = time.time()
            if not hint:
                hint
            self._busy_hint = '处理中'
            self.summary_var.set(f'''{self._busy_hint} · 已用 0s''')
            self.progress.pack(fill = 'x', padx = 14, pady = (0, 10))
            self.progress.start(12)
            return None
        
        try:
            self.progress.stop()
            self.progress.pack_forget()
            return None
        except tk.TclError:
            return None


    
    def _tick_busy(self = None):
        '''忙碌期间每 0.5 秒刷一次"已用 Xs"。

        为什么需要：扫描注册表 15~25 秒、深度扫描最长 45 秒，这期间主线程本来就该空闲，
        但"界面不动"和"程序卡死"在用户眼里长得一模一样。让数字一直跳，
        用户立刻就能分辨——这也是把"鼠标转圈"换掉的直接原因。
        '''
        if self.busy:
            secs = int(time.time() - self._busy_started)
            self.summary_var.set(f'''{self._busy_hint} · 已用 {secs}s''')
        self.root.after(500, self._tick_busy)

    
    def browse_dir(self = None):
        chosen = filedialog.askdirectory(title = '选择要清理的软件安装目录')
        if chosen:
            self.path_var.set(os.path.normpath(chosen))
            return None

    
    def start_scan(self = None):
        if self.busy:
            return None
        target = self.path_var.get().strip().strip('"')
        if not target:
            messagebox.showwarning('请先填目录', '请填写或选择要清理的软件安装目录。')
            return None
        if not os.path.isdir(target) and messagebox.askyesno('目录不存在', f'''这个路径不是已存在的目录：\n{target}\n\n仍要继续扫描吗？\n（目录已被删掉、只剩注册表残留时，选「是」）'''):
            return None
        self.path_var.set(os.path.normpath(target))
        self.clear_tree()
        self.scan_result = None
        self.set_busy(True, '扫描中')
        self._log('========================================================')
        self._log(f'''开始扫描：{target}''', 'ok')
        deep = bool(self.deep_var.get())
        if deep:
            self._log('已开启深度扫描：会按目录名全盘查找同款目录（有 45 秒上限，可能没扫完）。', 'warn')
        threading.Thread(target = self._scan_worker, args = (target, deep), daemon = True).start()

    
    def _scan_worker(self = None, target = None, deep = None):
        pass
    # WARNING: Decompyle incomplete

    
    def on_scan_done(self = None, result = None):
        self.scan_result = result
        self.checked = set()
        self.render_result(result)
        self.set_busy(False)
        if result.count == 0:
            self.summary_var.set('未发现相关痕迹')
            self._log('未发现与该目录相关的痕迹。若确定装了该软件，请核对目录是否填对。', 'warn')
        else:
            self.summary_var.set(f'''共发现 {result.count} 项（已全部勾选）''')
            self._log(f'''扫描完成，共发现 {result.count} 项，用时 {result.elapsed}s。''', 'ok')
            self._log('请在上方清单里核对，确认无误后点「执行清理」。', 'warn')
        related = result.by_category('related')
        if related:
            self._log(f'''另发现 {len(related)} 个「关联目录」——不在你填的路径里，是同一软件在别处的落地目录。不清它们等于没清干净，默认已勾选。''', 'warn')
            for item in related:
                self._log(f'''    · {item.name}（{item.detail}）''')
        driver_files = result.by_category('driver_file')
        if driver_files:
            self._log(f'''另发现 {len(driver_files)} 个目录外驱动文件（在 System32\\drivers 下），当场删不掉，会被登记为「重启后删除」。''', 'warn')
        if result.deep:
            if result.deep_truncated:
                self._log(f'''深度扫描未跑完：{result.deep_note}。已查看 {result.deep_visited} 个目录，结果不完整。''', 'warn')
            else:
                self._log(f'''深度扫描完成：查看了 {result.deep_visited} 个目录，没发现更多同款目录。''', 'ok')
        for err in result.errors:
            self._log(err, 'error')

    
    def clear_tree(self = None):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._item_index = { }
        self._cat_nodes = { }

    
    def render_result(self = None, result = None):
        self.clear_tree()
        index = 0
    # WARNING: Decompyle incomplete

    
    def on_tree_click(self = None, event = None):
        pass
    # WARNING: Decompyle incomplete

    
    def _refresh_leaf_mark(self = None, item = None):
        index = self._item_index.get(item)
    # WARNING: Decompyle incomplete

    
    def _sync_category_marks(self = None):
        pass
    # WARNING: Decompyle incomplete

    
    def _selected_findings(self = None):
        if not self.scan_result:
            return []
    # WARNING: Decompyle incomplete

    
    def start_dry_run(self = None):
        self._run_clean(dry_run = True)

    
    def start_clean(self = None):
        self._run_clean(dry_run = False)

    
    def _run_clean(self = None, dry_run = None):
        pass
    # WARNING: Decompyle incomplete

    
    def _clean_worker(self, target, findings = None, dry_run = None, auto_verify = None, watch_seconds = ('target', 'str', 'findings', 'list', 'dry_run', 'bool', 'auto_verify', 'bool', 'watch_seconds', 'float', 'return', 'None')):
        '''清理 + 自愈观察 + （可选）复检，全部在后台线程里跑。

        为什么把复检放在同一个线程里跑，而不是清理完再起一个：
        复检必须在"清理确实跑完之后"立刻做，中间不能让用户点到别的按钮改变状态。
        跑完一次性把两个结果丢回主线程，界面才好统一展示。
        '''
        pass
    # WARNING: Decompyle incomplete

    
    def on_clean_done(self = None, payload = None):
        (report, verify_result) = payload
        self.set_busy(False)
        if report.dry_run:
            messagebox.showinfo('演练完成', '演练结束，系统没有被改动。\n详细内容见下方日志。')
            return None
        self.last_target = report.target_dir
        lines = (lambda .0: pass# WARNING: Decompyle incomplete
)(report.summary_lines()())
        tail = ''
        if report.need_reboot:
            tail = f'''\n\n有 {len(report.pending_reboot)} 项被占用、删不掉，已登记为「重启后删除」。\n请重启电脑，系统会在开机早期自动清掉它们 —— 这才是彻底干净。\n（本工具不常驻、不开机自启，也不用再打开它：\n 这条登记写在 Windows 自己的开机队列里，由系统在开机时执行。）'''
        if report.failures:
            tail += f'''\n\n另有 {len(report.failures)} 项失败，详见日志与报告文件。'''
        if report.watch_seconds:
            pass
    # WARNING: Decompyle incomplete

    
    def start_verify(self = None):
        '''手动复检：清完之后（或任何时候）问一句"现在还剩什么"。'''
        if self.busy:
            return None
        if not self.scan_result.target_dir if self.scan_result else '':
            self.scan_result.target_dir if self.scan_result else ''
        target = self.path_var.get().strip()
        if not target:
            messagebox.showinfo('还没有目标', '请先填目录或先扫描一次。')
            return None
        self._start_verify(target, bool(self.deep_var.get()))

    
    def _start_verify(self = None, target = None, deep = None):
        self.set_busy(True, '复检中')
        self.summary_var.set('复检中…')
        self._log('========================================================')
        self._log(f'''开始复检（只读，不改动系统）：{target}''', 'ok')
        threading.Thread(target = self._verify_worker, args = (target, deep), daemon = True).start()

    
    def _verify_worker(self = None, target = None, deep = None):
        pass
    # WARNING: Decompyle incomplete

    
    def on_verify_done(self = None, result = None):
        self.set_busy(False)
        self._show_verify_result(result, after_clean = False)

    
    def _show_verify_result(self = None, result = None, after_clean = None, base_dir = ('',)):
        '''把复检结论摆出来：日志 + 落盘报告 + 摘要栏。

        结论用颜色区分（干净=绿、基本=黄、有残留=红），
        因为"还剩多少"这件事，用户扫一眼就该知道，不用去读数字。
        '''
        level = {
            verify_mod.VERDICT_RESIDUAL: 'error',
            verify_mod.VERDICT_ALMOST: 'warn',
            verify_mod.VERDICT_CLEAN: 'ok' }.get(result.verdict, 'info')
        self._log(f'''复检结论：{result.verdict_text}''', level)
        for line in result.summary_lines():
            self._log('  ' + line)
        if result.target_exists:
            self._log('目标目录还在。常见原因是它的驱动仍在锁文件：① 先重启再复检一次；② 重启后仍不行，就进安全模式再清理一次。', 'warn')
        elif result.residual_count:
            self._log('目录已删除，但仍有注册表/计划任务等残留。多数情况下不影响使用；若想彻底清掉，可再执行一次清理（此时只剩少量项）。', 'warn')
        for item in result.findings[:20]:
            self._log(f'''    · [{verify_mod.category_label(item.category)}] {item.name}''')
        if result.residual_count > 20:
            self._log(f'''    · …另有 {result.residual_count - 20} 条，见报告文件''')
        (path, error) = verify_mod.write_report(result, base_dir)
        if path:
            self._log(f'''复检报告已保存：{path}''', 'ok')
        elif error:
            self._log(f'''复检报告保存失败：{error}''', 'warn')
        self.summary_var.set('复检：' if after_clean else '复检：' + result.verdict_text)

    
    def _check_pending_after_reboot(self = None):
        '''启动时的"重启后核销"。

        只在"上次清理完确实重启过"的情况下触发（判据见 verify.rebooted_since）——
        没重启就反复弹窗问，用户会觉得这程序很烦。
        '''
        state = verify_mod.pending_after_reboot()
        if not state:
            return None
        target = state.get('target_dir', '')
        cleaned_at = state.get('cleaned_at', '')
        was_healing = bool(state.get('self_healing'))
        if not state.get('regrown'):
            state.get('regrown')
        regrown = []
        self._log(f'''检测到上次清理（{cleaned_at}）之后重启过：{target}''', 'ok')
        if was_healing:
            self._log(f'''上次清理检测到自愈：{len(regrown)} 项曾被重新创建''', 'warn')
        if self.selftest:
            verify_mod.clear_pending()
            return None
        if was_healing:
            question = f'''上次清理的是：\n{target}\n\n⚠ 上次清理时发现 {len(regrown)} 项被软件重新创建（有守护机制）。\n重启之后它很可能又被装回来了。\n\n现在复检一次，看看实际情况？\n（只读扫描，不会改动任何东西，大约十几秒）'''
        else:
            question = f'''上次清理的是：\n{target}\n\n之后电脑重启过了。\n\n现在复检一次，确认那些「重启后删除」的文件真的清掉了吗？\n（只读扫描，不会改动任何东西，大约十几秒）'''
        if not messagebox.askyesno('重启后核销', question):
            verify_mod.clear_pending()
            return None
        self.path_var.set(target)
        verify_mod.clear_pending()
        self._start_verify(target, deep = False)

    
    def export_report(self = None):
        '''把这次扫描结果导出成报告（只读取样的载体）。

        它解决的是一个很实际的问题：手上没有装了该软件的电脑时，
        可以让同事在他那台机器上跑一次「扫描 → 导出体检报告」（全程只读、不改系统），
        把报告发回来。有了真实的进程名/服务名/注册表键/目录结构，
        特征库就能从"推测"升级成"实测"，第一次清理的命中率才上得来。
        '''
        if not self.scan_result:
            messagebox.showinfo('还没有结果', '请先点「开始扫描」，扫完再导出。')
            return None
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        candidates = [
            os.path.join(scanner.app_dir(), 'backups', f'''scan_{stamp}'''),
            os.path.join(tempfile.gettempdir(), f'''rc_scan_{stamp}''')]
        base = ''
        txt_path = ''
        json_path = ''
        last_error = None
        for candidate in candidates:
            (txt_path, json_path) = export_scan_report(self.scan_result, candidate)
            base = candidate
            candidates
        if not base:
            messagebox.showerror('导出失败', str(last_error))
            return None
        self._log(f'''体检报告已导出：{txt_path}''', 'ok')
        self._log('  这份报告可以直接发给别人，用来补准特征库。', 'info')
        messagebox.showinfo('导出完成', f'''报告已生成（扫描本身没有改动系统任何内容）：\n\n{txt_path}\n{json_path}\n\n把这两个文件发回来，就能把特征库从「推测」升级成「实测」。''')
        webbrowser.open('file://' + base.replace('\\', '/'))
        return None
        except OSError:
            exc = None
            last_error = exc
            exc = None
            del exc
            continue
            exc = None
            del exc

    
    def open_backups(self = None):
        candidates = [
            os.path.join(scanner.app_dir(), 'backups'),
            os.path.join(os.environ.get('TEMP', '.'), 'residue_cleaner_backups')]
        for path in candidates:
            if not os.path.isdir(path):
                continue
            webbrowser.open('file://' + path.replace('\\', '/'))
            candidates
            return None
        messagebox.showinfo('还没有报告', '还没有生成过备份或报告。')



def main():
    enable_dpi_awareness()
    root = tk.Tk()
    CleanerApp(root)
    root.mainloop()


def run_gui_selftest():
    '''界面自检：把界面搭起来，喂一个假目录跑一次真扫描，确认流程不报错。

    为什么必须做：GUI 的坑（样式主题、线程通信、Treeview 渲染）光看代码看不出来，
    必须让它自己走一遍完整流程才算验证过。
    '''
    pass
# WARNING: Decompyle incomplete

if __name__ == '__main__':
    if '--selftest' in sys.argv:
        sys.exit(run_gui_selftest())
    main()
    return None
