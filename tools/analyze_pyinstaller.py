#!/usr/bin/env python3
"""静态解析 PyInstaller EXE，生成源码归档、HTML 报告和 ZIP。

仅读取目标文件，不执行目标程序。依赖 Python 3.9+；反编译使用 pycdc。
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import marshal
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from string import Template
from typing import Optional
import urllib.request
import zipfile
import zlib

COOKIE_MAGIC = b"MEI\x0c\x0b\x0a\x0b\x0e"
COOKIE = struct.Struct("!8sIIII64s")
TOC_ENTRY = struct.Struct("!iIIIBc")
PYZ_MAGIC = b"PYZ\x00"
PYCDC_ASSET_URL = (
    "https://api.github.com/repos/extremecoders-re/decompyle-builds/"
    "releases/assets/432237738"
)
PYCDC_SIZE = 3_613_895
PYCDC_SHA256 = "ee605ef363067e07221e03e15f40c7bff6e1877b10fa552040b5d8c86ce77801"
TEXT_EXTENSIONS = {
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".xml",
    ".csv", ".tsv", ".txt", ".md", ".reg", ".properties",
}
ASSET_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".icns",
    ".webp", ".bmp", ".wav", ".mp3",
}
STDLIB_MODULES = set(getattr(sys, "stdlib_module_names", ())) | {
    "__future__", "_threading_local", "argparse", "ast", "asyncio", "base64",
    "calendar", "concurrent", "contextlib", "copy", "csv", "ctypes", "dataclasses",
    "datetime", "decimal", "email", "encodings", "fnmatch", "functools", "gzip",
    "hashlib", "http", "importlib", "inspect", "io", "ipaddress", "json", "logging",
    "lzma", "multiprocessing", "os", "pathlib", "pickle", "queue", "random", "re",
    "shutil", "signal", "socket", "statistics", "string", "struct", "subprocess",
    "tarfile", "tempfile", "threading", "tkinter", "traceback", "typing", "urllib",
    "webbrowser", "xml", "zipfile", "zlib",
}
COMMON_THIRD_PARTY = {
    "certifi", "charset_normalizer", "cryptography", "cv2", "idna",
    "numpy", "packaging", "pandas", "PIL", "PyQt5", "PyQt6", "PySide2",
    "PySide6", "pythoncom", "pywintypes", "requests", "selenium",
    "setuptools", "urllib3", "win32com", "wx",
}
IMPORT_RE = re.compile(
    r"^\s*(?:from\s+([A-Za-z_][\w.]*)\s+import|import\s+([A-Za-z_][\w.]*))",
    re.MULTILINE,
)


class AnalysisError(RuntimeError):
    pass


def log(message: str) -> None:
    print(f"[analyze] {message}", flush=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_relative(name: str, default_extension: str = "") -> Path:
    """将归档内名称转为不会逃逸输出目录的相对路径。"""
    normalized = name.replace("\\", "/").split("?", 1)[0]
    parts = []
    for part in normalized.split("/"):
        part = part.strip().replace(":", "_")
        if part and part not in {".", ".."}:
            parts.append(part)
    if not parts:
        parts = ["unnamed"]
    result = Path(*parts)
    if default_extension and not result.suffix:
        result = result.with_suffix(default_extension)
    return result


def unique_path(directory: Path, relative: Path, used: set[str]) -> Path:
    candidate = relative
    stem, suffix = relative.stem, relative.suffix
    index = 2
    while candidate.as_posix().lower() in used:
        candidate = relative.with_name(f"{stem}-{index}{suffix}")
        index += 1
    used.add(candidate.as_posix().lower())
    return directory / candidate


def pe_architecture(path: Path) -> str:
    with path.open("rb") as handle:
        if handle.read(2) != b"MZ":
            raise AnalysisError("目标不是有效的 Windows PE 文件（缺少 MZ 头）。")
        handle.seek(0x3C)
        raw = handle.read(4)
        if len(raw) != 4:
            raise AnalysisError("PE 文件头不完整。")
        pe_offset = struct.unpack("<I", raw)[0]
        handle.seek(pe_offset)
        if handle.read(4) != b"PE\x00\x00":
            raise AnalysisError("目标不是有效的 Windows PE 文件（缺少 PE 头）。")
        machine = struct.unpack("<H", handle.read(2))[0]
    return {0x14C: "Windows x86", 0xAA64: "Windows ARM64"}.get(
        machine, "Windows x64" if machine == 0x8664 else f"PE machine 0x{machine:04x}"
    )


def find_cookie(path: Path) -> int:
    """从文件尾向前分块查找，避免把整个 EXE 读入内存。"""
    size = path.stat().st_size
    chunk_size = 8 * 1024 * 1024
    end = size
    with path.open("rb") as handle:
        while end > 0:
            start = max(0, end - chunk_size)
            handle.seek(start)
            data = handle.read(end - start)
            position = data.rfind(COOKIE_MAGIC)
            if position >= 0:
                return start + position
            if start == 0:
                break
            end = start + len(COOKIE_MAGIC) - 1
    raise AnalysisError("未找到 PyInstaller CArchive cookie；该 EXE 可能不是 PyInstaller 打包。")


def read_carchive_index(path: Path) -> tuple[dict, list[dict]]:
    cookie_pos = find_cookie(path)
    with path.open("rb") as handle:
        handle.seek(cookie_pos)
        raw_cookie = handle.read(COOKIE.size)
        if len(raw_cookie) != COOKIE.size:
            raise AnalysisError("PyInstaller cookie 不完整。")
        magic, package_len, toc_offset, toc_len, pyver, pylib = COOKIE.unpack(raw_cookie)
        if magic != COOKIE_MAGIC:
            raise AnalysisError("PyInstaller cookie 校验失败。")
        tail_len = path.stat().st_size - (cookie_pos + COOKIE.size)
        overlay_pos = path.stat().st_size - tail_len - package_len
        toc_pos = overlay_pos + toc_offset
        if overlay_pos < 0 or toc_pos < 0 or toc_pos + toc_len > path.stat().st_size:
            raise AnalysisError("CArchive 偏移超出文件范围，文件可能已损坏。")
        handle.seek(toc_pos)
        toc_data = handle.read(toc_len)

    entries = []
    cursor = 0
    while cursor < len(toc_data):
        if cursor + 4 > len(toc_data):
            raise AnalysisError("CArchive TOC 在条目长度处截断。")
        entry_size = struct.unpack("!i", toc_data[cursor:cursor + 4])[0]
        if entry_size < TOC_ENTRY.size or cursor + entry_size > len(toc_data):
            raise AnalysisError(f"CArchive TOC 条目长度异常：{entry_size}。")
        fields = TOC_ENTRY.unpack(toc_data[cursor:cursor + TOC_ENTRY.size])
        _, entry_pos, compressed_size, original_size, compressed, typecode = fields
        raw_name = toc_data[cursor + TOC_ENTRY.size:cursor + entry_size]
        name = raw_name.rstrip(b"\x00").decode("utf-8", errors="replace")
        if compressed_size < 0 or overlay_pos + entry_pos + compressed_size > path.stat().st_size:
            raise AnalysisError(f"CArchive 条目超出文件范围：{name}")
        entries.append({
            "name": name,
            "position": overlay_pos + entry_pos,
            "compressed_size": compressed_size,
            "original_size": original_size,
            "compressed": bool(compressed),
            "type": typecode,
        })
        cursor += entry_size

    version = f"{pyver // 100}.{pyver % 100}" if pyver else "未知"
    metadata = {
        "cookie_position": cookie_pos,
        "overlay_position": overlay_pos,
        "package_length": package_len,
        "toc_entries": len(entries),
        "python_version": version,
        "python_library": pylib.rstrip(b"\x00").decode("utf-8", errors="replace"),
    }
    return metadata, entries


def read_entry(handle, entry: dict) -> bytes:
    handle.seek(entry["position"])
    data = handle.read(entry["compressed_size"])
    if len(data) != entry["compressed_size"]:
        raise AnalysisError(f"无法完整读取归档条目：{entry['name']}")
    if entry["compressed"]:
        try:
            data = zlib.decompress(data)
        except zlib.error as exc:
            raise AnalysisError(f"zlib 解压失败：{entry['name']}：{exc}") from exc
    if entry["original_size"] and len(data) != entry["original_size"]:
        log(f"警告：{entry['name']} 解压后大小与索引不一致，仍保留实际内容")
    return data


def pyc_header_size(python_version: str) -> int:
    try:
        major, minor = (int(part) for part in python_version.split(".")[:2])
    except (ValueError, TypeError):
        return 16
    if major >= 3 and minor >= 7:
        return 16
    if major >= 3:
        return 12
    return 8


def write_pyc(path: Path, code_data: bytes, magic: bytes, python_version: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if code_data.startswith(magic) and magic != b"\x00" * 4:
        payload = code_data
    else:
        payload = magic + b"\x00" * (pyc_header_size(python_version) - 4) + code_data
    path.write_bytes(payload)


def extract_pyz(data: bytes, destination: Path, python_version: str) -> tuple[dict[str, Path], list[tuple[str, bytes]], bytes]:
    if len(data) < 12 or not data.startswith(PYZ_MAGIC):
        raise AnalysisError("PYZ 归档头无效。")
    pyc_magic = data[4:8]
    toc_pos = struct.unpack("!i", data[8:12])[0]
    if toc_pos < 12 or toc_pos >= len(data):
        raise AnalysisError("PYZ TOC 偏移无效。")
    try:
        toc = marshal.loads(data[toc_pos:])
    except (ValueError, EOFError, TypeError) as exc:
        raise AnalysisError(f"PYZ TOC marshal 解析失败：{exc}") from exc
    if not isinstance(toc, (list, tuple, dict)):
        raise AnalysisError("PYZ TOC 格式不是预期的条目集合。")
    items = list(toc.items()) if isinstance(toc, dict) else toc

    modules: dict[str, Path] = {}
    resources: list[tuple[str, bytes]] = []
    for item in items:
        try:
            name, details = item
            typecode, offset, length = details
            name = str(name)
            if offset < 0 or length < 0 or offset + length > len(data):
                raise ValueError("条目偏移超出 PYZ 范围")
            payload = zlib.decompress(data[offset:offset + length])
        except (ValueError, TypeError, zlib.error) as exc:
            log(f"警告：跳过无法解析的 PYZ 条目：{item!r}（{exc}）")
            continue
        if int(typecode) == 3:
            resources.append((name, payload))
            continue
        relative = safe_relative(name.replace(".", "/"), ".pyc")
        target = destination / relative
        write_pyc(target, payload, pyc_magic, python_version)
        modules[name] = target
    return modules, resources, pyc_magic


def find_pycdc(explicit: Optional[str], cache_dir: Path, allow_download: bool) -> Path:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    which = shutil.which("pycdc") or shutil.which("pycdc.exe")
    if which:
        candidates.append(Path(which))
    candidates.extend([
        Path(__file__).resolve().with_name("pycdc.exe"),
        cache_dir / "pycdc.exe",
    ])
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    if explicit:
        raise AnalysisError(f"找不到指定的 pycdc：{explicit}")
    if not allow_download:
        raise AnalysisError("未找到 pycdc。请用 --pycdc 指定路径，或移除 --no-download 允许自动下载。")
    if os.name != "nt":
        raise AnalysisError("自动下载仅提供 Windows pycdc.exe；其他系统请编译后用 --pycdc 指定。")

    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / "pycdc.exe"
    log("下载固定版本的 pycdc.exe（GitHub Release 资产 432237738）")
    request = urllib.request.Request(
        PYCDC_ASSET_URL,
        headers={"Accept": "application/octet-stream", "User-Agent": "pyinstaller-static-analyzer/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response, target.open("wb") as output:
            shutil.copyfileobj(response, output)
    except Exception as exc:
        raise AnalysisError(
            f"pycdc 自动下载失败：{exc}。可手动下载 Release 资产后使用 --pycdc。"
        ) from exc
    if target.stat().st_size != PYCDC_SIZE or sha256_file(target) != PYCDC_SHA256:
        target.unlink(missing_ok=True)
        raise AnalysisError("pycdc 下载完整性校验失败，文件已移除。")
    return target


def decompile(pycdc: Path, pyc: Path, timeout: int) -> tuple[str, str, int]:
    try:
        result = subprocess.run(
            [str(pycdc), str(pyc)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "", f"反编译超时（{timeout} 秒）", 124
    source = result.stdout.decode("utf-8", errors="replace")
    error = result.stderr.decode("utf-8", errors="replace").strip()
    return source, error, result.returncode


def imported_modules(source: str) -> set[str]:
    return {a or b for a, b in IMPORT_RE.findall(source)}


def should_follow(module: str, available: dict[str, Path], follow_third_party: bool) -> bool:
    if module not in available:
        return False
    root = module.split(".", 1)[0]
    if root in STDLIB_MODULES or re.match(r"^pyi(?:boot|mod|_rth_)", root):
        return False
    if not follow_third_party and root in COMMON_THIRD_PARTY:
        return False
    return True


def decompilation_incomplete(source: str, error: str, returncode: int) -> bool:
    serious_error = re.search(
        r"Unsupported|Something TERRIBLE|Wrong block|unknown opcode|parse error",
        error,
        re.IGNORECASE,
    )
    return returncode != 0 or not source.strip() or bool(serious_error)


def json_for_script(value) -> str:
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


REPORT_TEMPLATE = Template(r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>$title · 静态解析报告</title>
<style>
:root{--bg:#070912;--card:rgba(255,255,255,.045);--border:rgba(255,255,255,.1);--ink:#ecebf5;--muted:#9a98b4;--gold:#e8c66a;--purple:#b48cf2;--blue:#7ea6ff;--green:#5fd39a;--cyan:#6fd6e8}
*{box-sizing:border-box;margin:0;padding:0}body{background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;line-height:1.75;padding-bottom:70px}.nebula{position:fixed;border-radius:50%;filter:blur(110px);pointer-events:none;opacity:.35}.n1{width:520px;height:520px;top:-160px;left:-120px;background:#714b9a}.n2{width:480px;height:480px;right:-140px;bottom:-120px;background:#31578f}.wrap{max-width:1080px;margin:auto;padding:0 22px;position:relative}header{text-align:center;padding:64px 0 34px}.badge{display:inline-block;font-size:.72rem;letter-spacing:2px;color:var(--cyan);border:1px solid #28505c;background:#10252e;padding:5px 16px;border-radius:30px;margin-bottom:18px}h1{font-size:2.55rem;line-height:1.3;background:linear-gradient(135deg,#f5d98a,#c9a0f0 48%,#8ab4ff);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}.sub,.note,.muted{color:var(--muted)}.sub{margin-top:12px}.meta,.actions{display:flex;flex-wrap:wrap;justify-content:center;gap:10px;margin-top:22px}.meta span{font-size:.76rem;background:var(--card);border:1px solid var(--border);padding:6px 14px;border-radius:20px}.meta b{color:var(--gold)}.download{display:inline-flex;padding:11px 22px;border-radius:13px;background:linear-gradient(135deg,#f0d17b,#b99af3);color:#15101f;text-decoration:none;font-weight:700}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:14px;margin:10px 0 40px}.stat,.panel{background:var(--card);border:1px solid var(--border);border-radius:20px;box-shadow:0 18px 50px #0004}.stat{padding:20px;text-align:center}.num{font-size:2rem;font-weight:800;color:var(--gold)}.lbl{font-size:.76rem;color:var(--muted)}section{margin-bottom:38px}.sec-title{font-size:1.25rem;margin-bottom:16px}.sec-title span{color:var(--gold);margin-right:10px}.panel{padding:26px}.kv,.mods,.resources{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:13px}.item,.mod,.resource{background:#0004;border:1px solid var(--border);border-radius:14px;padding:16px}.k,.role{font-size:.74rem;color:var(--muted)}.v{font-weight:650;margin-top:4px;word-break:break-word}.mod{cursor:pointer}.mod:hover{border-color:var(--purple)}.name{color:var(--gold);font-family:Consolas,monospace;font-weight:700}.desc{font-size:.8rem;color:var(--muted);margin-top:5px}.viewer{display:grid;grid-template-columns:220px 1fr;gap:14px}.filelist{background:#0005;border:1px solid var(--border);border-radius:14px;padding:10px;overflow:auto;max-height:540px}.fitem{padding:9px 11px;border-radius:8px;color:var(--muted);font:12px Consolas,monospace;cursor:pointer;word-break:break-all}.fitem:hover,.fitem.active{background:#b48cf222;color:var(--ink)}.codebox{background:#05060e;border:1px solid var(--border);border-radius:14px;overflow:hidden}.codehead{padding:10px 16px;color:var(--gold);font:12px Consolas,monospace;border-bottom:1px solid var(--border)}pre{padding:18px;overflow:auto;max-height:500px;min-height:360px;color:#d6d9e8;font:12px/1.65 Consolas,monospace;white-space:pre-wrap;word-break:break-word}.note{border-left:3px solid var(--gold);background:#e8c66a10;padding:13px 17px;margin-top:16px;font-size:.82rem}footer{text-align:center;color:var(--muted);font-size:.76rem;border-top:1px solid var(--border);padding-top:25px}code{color:var(--cyan)}@media(max-width:720px){h1{font-size:1.85rem}.viewer{grid-template-columns:1fr}.filelist{max-height:180px}}
</style></head>
<body><div class="nebula n1"></div><div class="nebula n2"></div><div class="wrap">
<header><div class="badge">STATIC REVERSE ENGINEERING · 只读静态解析</div><h1>$title · 静态解析报告</h1><div class="sub">目标文件：<code>$original_name</code></div><div class="meta" id="meta"></div>$download</header>
<div class="stats" id="stats"></div>
<section><h2 class="sec-title"><span>01</span>打包与指纹信息</h2><div class="panel"><div class="kv" id="package-info"></div><div class="note">全程只读解析，未执行目标 EXE。反编译结果是源码级近似还原，发布前请复核并检查数据文件中是否含敏感信息。</div></div></section>
<section><h2 class="sec-title"><span>02</span>还原模块</h2><div class="mods" id="modules"></div></section>
<section><h2 class="sec-title"><span>03</span>数据与资源</h2><div class="panel"><div class="resources" id="resources"></div></div></section>
<section><h2 class="sec-title"><span>04</span>文件浏览器</h2><div class="panel"><div class="viewer"><div class="filelist" id="filelist"></div><div class="codebox"><div class="codehead" id="curfile">选择左侧文件</div><pre id="code">源码与文本数据已内嵌，可直接离线查看。</pre></div></div><div class="note" id="warnings"></div></div></section>
<footer>由 analyze_pyinstaller.py 生成 · 原始程序未做任何修改</footer></div>
<script>
const REPORT=$report_json;
const SOURCES=$sources_json;
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
document.getElementById('meta').innerHTML=[['Python',REPORT.python_version],['平台',REPORT.architecture],['CArchive',REPORT.carchive_entries+' 项'],['PYZ',REPORT.pyz_entries+' 项']].map(x=>'<span>'+x[0]+' <b>'+esc(x[1])+'</b></span>').join('');
document.getElementById('stats').innerHTML=[[REPORT.modules.length,'还原模块'],[REPORT.total_lines,'源码行数'],[REPORT.resources.length,'数据 / 资源'],[REPORT.size_mb+' MB','原始 EXE']].map(x=>'<div class="stat"><div class="num">'+x[0]+'</div><div class="lbl">'+x[1]+'</div></div>').join('');
document.getElementById('package-info').innerHTML=[['SHA-256',REPORT.sha256],['Python 库',REPORT.python_library||'未知'],['解析时间',REPORT.generated_at],['反编译器','Decompyle++ / pycdc']].map(x=>'<div class="item"><div class="k">'+x[0]+'</div><div class="v">'+esc(x[1])+'</div></div>').join('');
document.getElementById('modules').innerHTML=REPORT.modules.length?REPORT.modules.map(m=>'<div class="mod" data-path="'+esc(m.path)+'"><div class="name">'+esc(m.name)+'</div><div class="role">'+m.lines+' 行 · '+esc(m.status)+'</div><div class="desc">'+esc(m.error||'已生成可读源码；点击打开文件。')+'</div></div>').join(''):'<div class="muted">未选择或未还原任何模块。</div>';
document.getElementById('resources').innerHTML=REPORT.resources.length?REPORT.resources.map(r=>'<div class="resource"><div class="name">'+esc(r.path)+'</div><div class="desc">'+r.size+' 字节</div></div>').join(''):'<div class="muted">未提取到常见数据或资源文件；完整中间文件可用 --keep-intermediates 保留。</div>';
const files=REPORT.modules.concat(REPORT.resources.filter(r=>SOURCES[r.path]));
document.getElementById('filelist').innerHTML=files.map((f,i)=>'<div class="fitem '+(i===0?'active':'')+'" data-path="'+esc(f.path)+'">'+esc(f.path)+'</div>').join('');
document.querySelectorAll('[data-path]').forEach(el=>el.addEventListener('click',()=>openFile(el.dataset.path)));
window.openFile=function(path){document.querySelectorAll('.fitem').forEach(x=>x.classList.toggle('active',x.dataset.path===path));document.getElementById('curfile').textContent=path;document.getElementById('code').textContent=SOURCES[path]||'# 此资源为二进制文件，请从压缩包目录中查看。';};
document.getElementById('warnings').innerHTML='<b>解析说明：</b>'+(REPORT.warnings.length?REPORT.warnings.map(esc).join('<br>'):'未发现需要特别标注的错误。')+'<br>业务模块默认结合入口、顶层模块和递归引用识别；可用 --modules 补充，或用 --all-modules 全量反编译。';
if(files.length)openFile(files[0].path);
</script></body></html>''')


def render_readme(report: dict, zip_name: str) -> str:
    module_rows = "\n".join(
        f"| `{m['path']}` | {m['lines']} | {m['status']} |" for m in report["modules"]
    ) or "| — | 0 | 未还原 |"
    warnings = "\n".join(f"- {w}" for w in report["warnings"]) or "- 无"
    return f"""# {report['title']} · 静态解析归档

- 原始文件：`{report['original_name']}`（{report['size_mb']} MB）
- SHA-256：`{report['sha256']}`
- 打包：PyInstaller onefile，Python {report['python_version']}，{report['architecture']}
- CArchive：{report['carchive_entries']} 项；PYZ：{report['pyz_entries']} 项
- 还原模块：{len(report['modules'])} 个，共 {report['total_lines']} 行

## 使用

用浏览器打开 `index.html`；源码与文本数据已内嵌，无需启动服务器。完整文件同时保留在 `source/`、`data/`、`assets/`。

## 模块

| 文件 | 行数 | 状态 |
|---|---:|---|
{module_rows}

## 注意

{warnings}

反编译结果是源码级近似还原，不保证可直接运行。全程未执行目标 EXE。公开上传前请审查 `data/` 中的敏感信息。

ZIP：`{zip_name}`
"""


def analyze(args: argparse.Namespace) -> tuple[Path, Path]:
    exe = Path(args.exe).expanduser().resolve()
    if not exe.is_file():
        raise AnalysisError(f"目标文件不存在：{exe}")
    if exe.suffix.lower() != ".exe":
        log("警告：目标扩展名不是 .exe，仍尝试按 PE/PyInstaller 解析")

    output = Path(args.output).expanduser().resolve() if args.output else Path.cwd() / f"{exe.stem}-analysis"
    if output.exists() and not output.is_dir():
        raise AnalysisError(f"输出路径是文件而不是目录：{output}")
    if output.exists() and any(output.iterdir()) and not args.force:
        raise AnalysisError(f"输出目录非空：{output}。请换目录，或使用 --force 覆盖本次生成的文件。")
    output.mkdir(parents=True, exist_ok=True)
    zip_path = Path(args.zip).expanduser().resolve() if args.zip else output.parent / f"{output.name}.zip"
    if output == zip_path or output in zip_path.parents:
        raise AnalysisError("ZIP 必须输出到报告目录之外，避免将正在写入的压缩包打入自身。")

    log(f"读取 PE 与 PyInstaller 索引：{exe.name}")
    architecture = pe_architecture(exe)
    archive_meta, entries = read_carchive_index(exe)
    pyz_entry = next((e for e in entries if e["type"] in (b"z", b"Z")), None)
    if not pyz_entry:
        raise AnalysisError("找到 CArchive，但没有 PYZ 归档；暂不支持该变体。")

    temp_context = None
    if args.keep_intermediates:
        work = output / "_intermediates"
        work.mkdir(parents=True, exist_ok=True)
    else:
        temp_context = tempfile.TemporaryDirectory(prefix="pyinstaller-static-analysis-")
        work = Path(temp_context.name)

    try:
        with exe.open("rb") as handle:
            pyz_data = read_entry(handle, pyz_entry)
            pyz_modules, pyz_resources, pyc_magic = extract_pyz(
                pyz_data, work / "pyz", archive_meta["python_version"]
            )
            log(f"PYZ 解包完成：{len(pyz_modules)} 个模块，{len(pyz_resources)} 个数据项")

            carchive_modules: dict[str, Path] = {}
            roots: list[str] = []
            for entry in entries:
                typecode = entry["type"]
                if typecode not in (b"s", b"m", b"M"):
                    continue
                name = entry["name"]
                module_name = re.sub(r"\.(?:py|pyc)$", "", name).replace("/", ".").replace("\\", ".")
                payload = read_entry(handle, entry)
                target = work / "carchive" / safe_relative(name, ".pyc")
                write_pyc(target, payload, pyc_magic, archive_meta["python_version"])
                carchive_modules[module_name] = target
                if typecode == b"s" and not re.match(r"^pyi(?:boot|mod|_rth_)", module_name):
                    roots.append(module_name)

            available = {**pyz_modules, **carchive_modules}
            explicit_modules = [m.strip() for item in args.modules for m in item.split(",") if m.strip()]
            likely_local = [
                name for name in pyz_modules
                if "." not in name and should_follow(name, available, args.include_third_party)
            ]
            pending = list(available) if args.all_modules else list(dict.fromkeys(roots + likely_local + explicit_modules))
            if not pending and not args.all_modules:
                log("未识别到入口模块；可用 --modules 指定业务模块，或 --all-modules 全量反编译")

            pycdc = find_pycdc(args.pycdc, output.parent / ".pyinstaller-analyzer-tools", not args.no_download)
            log(f"使用反编译器：{pycdc}")
            source_dir = output / "source"
            used_sources: set[str] = set()
            modules_report = []
            sources: dict[str, str] = {}
            warnings = []
            seen = set()

            while pending:
                module = pending.pop(0)
                if module in seen:
                    continue
                seen.add(module)
                pyc = available.get(module)
                if not pyc:
                    warnings.append(f"未在归档中找到指定模块：{module}")
                    continue
                log(f"反编译 {module}")
                source, error, returncode = decompile(pycdc, pyc, args.timeout)
                incomplete = decompilation_incomplete(source, error, returncode)
                if not source.strip():
                    source = "# 反编译未产出源码。请查看同目录反汇编或保留的中间 pyc。\n"
                if incomplete:
                    header = "# 警告：此模块反编译不完整；以下内容仅供静态分析。\n"
                    if error:
                        header += "# " + error.replace("\n", "\n# ") + "\n"
                    source = header + source
                    warnings.append(f"{module} 反编译不完整{('：' + error.splitlines()[0]) if error else ''}")

                relative = safe_relative(module.replace(".", "/"), ".py")
                target = unique_path(source_dir, relative, used_sources)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(source, encoding="utf-8")
                rel_path = target.relative_to(output).as_posix()
                line_count = len(source.splitlines())
                modules_report.append({
                    "name": module, "path": rel_path, "lines": line_count,
                    "status": "不完整" if incomplete else "已还原",
                    "error": error,
                })
                sources[rel_path] = source

                if not args.all_modules:
                    discovered = set()
                    for imported in imported_modules(source):
                        candidates = [imported]
                        if imported in available and "." not in imported:
                            candidates.extend(n for n in available if n.startswith(imported + "."))
                        discovered.update(candidates)
                    for candidate in available:
                        if "." not in candidate and re.search(rf"\b{re.escape(candidate)}\b", source):
                            discovered.add(candidate)
                    for candidate in sorted(discovered):
                        if should_follow(candidate, available, args.include_third_party) and candidate not in seen:
                            pending.append(candidate)

            if args.pycdas and any(m["status"] == "不完整" for m in modules_report):
                pycdas = Path(args.pycdas).expanduser().resolve()
                if pycdas.is_file():
                    for module in modules_report:
                        if module["status"] != "不完整":
                            continue
                        result = subprocess.run(
                            [str(pycdas), str(available[module["name"]])],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=args.timeout, check=False,
                        )
                        disasm_path = output / "source" / (module["name"].replace(".", "_") + ".disasm.txt")
                        disasm_path.write_bytes(result.stdout)
                    log("已为不完整模块补充 pycdas 反汇编")

            resources_report = []
            used_resources: set[str] = set()

            def save_resource(name: str, payload: bytes) -> None:
                relative = safe_relative(name)
                normalized = relative.as_posix().lower()
                if normalized.startswith(("_tk_data/", "_tcl_data/", "tcl8/", "tcl/", "tk/")):
                    return
                extension = relative.suffix.lower()
                if extension in ASSET_EXTENSIONS:
                    directory = output / "assets"
                elif extension in TEXT_EXTENSIONS:
                    directory = output / "data"
                else:
                    return
                if len(payload) > args.max_resource_mb * 1024 * 1024:
                    warnings.append(f"资源超过大小上限，未复制：{name}")
                    return
                if relative.parts and relative.parts[0].lower() == directory.name:
                    relative = Path(*relative.parts[1:]) if len(relative.parts) > 1 else Path(relative.name)
                target = unique_path(directory, relative, used_resources)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                rel_path = target.relative_to(output).as_posix()
                resources_report.append({"path": rel_path, "size": len(payload)})
                if directory.name == "data":
                    sources[rel_path] = payload.decode("utf-8", errors="replace")

            for entry in entries:
                relative = safe_relative(entry["name"])
                if relative.suffix.lower() not in TEXT_EXTENSIONS | ASSET_EXTENSIONS:
                    continue
                save_resource(entry["name"], read_entry(handle, entry))
            for name, payload in pyz_resources:
                save_resource(name, payload)

        title = args.title or exe.stem
        generated_at = dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")
        report = {
            "title": title,
            "original_name": exe.name,
            "size_bytes": exe.stat().st_size,
            "size_mb": round(exe.stat().st_size / 1024 / 1024, 2),
            "sha256": sha256_file(exe),
            "architecture": architecture,
            **archive_meta,
            "carchive_entries": len(entries),
            "pyz_entries": len(pyz_modules),
            "generated_at": generated_at,
            "modules": sorted(modules_report, key=lambda item: item["name"]),
            "resources": sorted(resources_report, key=lambda item: item["path"]),
            "total_lines": sum(m["lines"] for m in modules_report),
            "warnings": list(dict.fromkeys(warnings)),
        }
        (output / "analysis.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        download_html = ""
        if args.download_url:
            download_html = f'<div class="actions"><a class="download" href="{html.escape(args.download_url, quote=True)}">打包下载完整解析包（ZIP）</a></div>'
        html = REPORT_TEMPLATE.substitute(
            title=title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
            original_name=exe.name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
            download=download_html,
            report_json=json_for_script(report),
            sources_json=json_for_script(sources),
        )
        (output / "index.html").write_text(html, encoding="utf-8")
        (output / "README.md").write_text(render_readme(report, zip_path.name), encoding="utf-8")

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path in sorted(output.rglob("*")):
                if path.is_file() and "_intermediates" not in path.relative_to(output).parts:
                    archive.write(path, Path(output.name) / path.relative_to(output))
        log(f"报告：{output / 'index.html'}")
        log(f"ZIP：{zip_path}")
        log(f"完成：{len(modules_report)} 个模块，{len(resources_report)} 个资源，{len(report['warnings'])} 条提示")
        return output, zip_path
    finally:
        if temp_context is not None:
            temp_context.cleanup()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="静态解析 PyInstaller EXE，输出还原源码、离线 HTML 报告和 ZIP。不会运行目标 EXE。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例：
  python analyze_pyinstaller.py app.exe --pycdc C:\\tools\\pycdc.exe
  python analyze_pyinstaller.py app.exe --modules cleaner_gui,scanner --output report
  python analyze_pyinstaller.py app.exe --all-modules --keep-intermediates

默认结合入口、顶层模块与递归引用识别业务模块；自动下载 pycdc 失败时，可手动指定 --pycdc。""",
    )
    parser.add_argument("exe", help="待分析的 PyInstaller EXE 路径")
    parser.add_argument("-o", "--output", help="报告输出目录，默认 <EXE名称>-analysis")
    parser.add_argument("--zip", help="ZIP 输出路径，默认与报告目录同级")
    parser.add_argument("--title", help="报告标题，默认使用 EXE 文件名")
    parser.add_argument("--pycdc", help="pycdc / pycdc.exe 路径；缺省时自动查找或下载固定版本")
    parser.add_argument("--pycdas", help="可选 pycdas 路径，为不完整模块生成反汇编")
    parser.add_argument("--modules", action="append", default=[], help="补充业务模块，逗号分隔；可重复使用")
    parser.add_argument("--all-modules", action="store_true", help="反编译 PYZ 与入口中的全部模块，而非仅业务模块")
    parser.add_argument("--include-third-party", action="store_true", help="递归时包含常见第三方依赖模块")
    parser.add_argument("--download-url", help="报告中的 ZIP 下载地址（例如 GitHub Release 资产 URL）")
    parser.add_argument("--timeout", type=int, default=90, help="单模块反编译超时秒数，默认 90")
    parser.add_argument("--max-resource-mb", type=int, default=50, help="单个资源复制上限 MB，默认 50")
    parser.add_argument("--keep-intermediates", action="store_true", help="保留解包后的 pyc 等中间文件（不放入 ZIP）")
    parser.add_argument("--no-download", action="store_true", help="禁止自动下载 pycdc")
    parser.add_argument("--force", action="store_true", help="允许覆盖输出目录中本次生成的同名文件")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.timeout <= 0 or args.max_resource_mb <= 0:
        print("错误：--timeout 和 --max-resource-mb 必须大于 0。", file=sys.stderr)
        return 2
    try:
        analyze(args)
        return 0
    except AnalysisError as exc:
        print(f"解析失败：{exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("用户中止。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
