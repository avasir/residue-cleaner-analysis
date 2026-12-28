# 残留清理工具 · 逆向解析归档

对桌面 `残留清理工具.exe`（v3.5，10.4 MB）的静态解包与反编译归档。

## 解析结论

- **打包方式**：PyInstaller onefile（CArchive 955 项 + PYZ 128 项），Python 3.12，Windows x64
- **技术栈**：Tkinter / ttk GUI + ctypes 调用 Win32 API（SCM、注册表、进程快照、MoveFileExW）
- **自建模块**：8 个，共 3,769 行还原源码
- **特征库**：`signatures.json` v3.0（2026-10-17），收录鲁大师、2345、360、腾讯电脑管家、驱动精灵 5 款软件

## 目录结构

| 路径 | 说明 |
|------|------|
| `index.html` | 在线解析报告页面（GitHub Pages 入口） |
| `source/*.py` | 8 个反编译还原的 Python 模块（含原始中文注释） |
| `data/signatures.json` | 原始特征库 |

## 模块清单

- `cleaner_gui.py` (779 行) — Tkinter GUI，`CleanerApp`，界面只收路径/展示/递交清单
- `scanner.py` (962 行) — 只读扫描引擎，路径反查为主
- `executor.py` (1314 行) — 顺序执行引擎，含演练、备份、重启删除登记
- `guard.py` (249 行) — 自愈检测与守护源识别
- `verify.py` (222 行) — 清理后只读复检与重启后核销
- `winenv.py` (156 行) — 管理员/安全模式/开机时长探测
- `deepscan.py` (71 行) — 全盘目录名精确匹配（45 秒预算）
- `hardcore.py` (16 行*) — 攻坚删除层；pycdc 对该字节码反编译不完整，仅保留设计文档头

## 解析方法

全程静态分析，未运行目标 EXE，未修改桌面或系统文件：

1. `pyinstxtractor.py` 解包 CArchive，提取入口 `cleaner_gui.pyc` 与 `PYZ.pyz`
2. 手工解析 PYZ 的 TOC（marshal + zlib）提取 7 个业务模块 pyc
3. `pycdc.exe`（Decompyle++，支持 Python 3.12）反编译为可读源码

## 在线页面

https://avasir.github.io/residue-cleaner-analysis/
