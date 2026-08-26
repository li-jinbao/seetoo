# -*- coding: utf-8 -*-
"""Locate WeChat 3.x / 4.x processes and local data directories."""
import os
import winreg
from dataclasses import dataclass, field
from typing import List, Optional

import psutil
from win32com.client import Dispatch

WX3_PROCESS = "WeChat.exe"
WX4_PROCESS = "Weixin.exe"


@dataclass
class WxAccount:
    edition: str  # wx3 | wx4
    pid: int = 0
    version: str = ""
    exe: str = ""
    wxid: str = ""
    name: str = ""
    mobile: str = ""
    account: str = ""
    root: str = ""       # wxid folder
    db_dir: str = ""     # Msg or db_storage
    key: str = ""        # hex, wx3 single key
    keys: dict = field(default_factory=dict)  # relpath -> 32-byte hex, wx4


def _file_version(exe: str) -> str:
    try:
        return Dispatch("Scripting.FileSystemObject").GetFileVersion(exe)
    except Exception:
        return ""


def running_processes():
    found = []
    for proc in psutil.process_iter(["name", "exe", "pid"]):
        name = proc.info.get("name") or ""
        if name in (WX3_PROCESS, WX4_PROCESS):
            found.append(proc)
    return found


def documents_dir() -> str:
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        )
        path, _ = winreg.QueryValueEx(key, "Personal")
        winreg.CloseKey(key)
        if "%" in path:
            parts = os.path.split(path)
            root = os.environ.get(parts[0].replace("%", ""), "")
            path = os.path.join(root, *os.path.split(parts[1])) if root else path
        return os.path.expandvars(path)
    except Exception:
        return os.path.join(os.environ.get("USERPROFILE", ""), "Documents")


def _reg_value(path: str, name: str) -> Optional[str]:
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ)
        value, _ = winreg.QueryValueEx(key, name)
        winreg.CloseKey(key)
        if value and value != "MyDocument:":
            return value
    except OSError:
        return None
    return None


def wx3_files_root() -> str:
    w_dir = _reg_value(r"Software\Tencent\WeChat", "FileSavePath")
    if not w_dir:
        try:
            ini = os.path.join(
                os.environ.get("USERPROFILE", ""),
                "AppData", "Roaming", "Tencent", "WeChat", "All Users", "config", "3ebffe94.ini",
            )
            with open(ini, "r", encoding="utf-8") as f:
                w_dir = f.read().strip()
        except OSError:
            w_dir = ""
    if not w_dir or w_dir == "MyDocument:":
        w_dir = documents_dir()
    return os.path.join(w_dir, "WeChat Files")


def _normalize_xwechat_root(path: str) -> Optional[str]:
    """Return the directory that contains account folders (…/xwechat_files)."""
    if not path:
        return None
    p = os.path.normpath(os.path.expandvars(path))
    lower = p.replace("/", "\\").lower()
    if "db_storage" in lower:
        # .../xwechat_files/wxid_xxx/db_storage[/...]
        while os.path.basename(p).lower() != "db_storage" and os.path.dirname(p) != p:
            p = os.path.dirname(p)
        if os.path.basename(p).lower() == "db_storage":
            p = os.path.dirname(p)  # account folder
            p = os.path.dirname(p)  # xwechat_files
    if os.path.basename(p).lower() == "xwechat_files":
        return p if os.path.isdir(p) else None
    nested = os.path.join(p, "xwechat_files")
    if os.path.isdir(nested):
        return nested
    return None


def _find_xwechat_under(base: str, depth: int = 2) -> List[str]:
    found = []
    if not base or not os.path.isdir(base):
        return found

    def walk(cur: str, left: int):
        try:
            names = os.listdir(cur)
        except OSError:
            return
        if "xwechat_files" in names:
            path = os.path.join(cur, "xwechat_files")
            if os.path.isdir(path) and path not in found:
                found.append(path)
        if left <= 0:
            return
        for name in names:
            child = os.path.join(cur, name)
            if os.path.isdir(child) and name.lower() not in ("windows", "program files", "program files (x86)", "$recycle.bin"):
                walk(child, left - 1)

    walk(base, depth)
    return found


def _wx4_roots_from_processes() -> List[str]:
    roots = []
    for proc in running_processes():
        if (proc.info.get("name") or "") != WX4_PROCESS:
            continue
        exe = proc.info.get("exe") or ""
        if exe:
            roots.extend(_find_xwechat_under(os.path.dirname(os.path.dirname(exe)), 2))
            roots.extend(_find_xwechat_under(os.path.dirname(exe), 1))
        try:
            for f in proc.open_files():
                if "xwechat_files" in (f.path or "").replace("/", "\\").lower():
                    n = _normalize_xwechat_root(f.path)
                    if n:
                        roots.append(n)
        except (psutil.Error, OSError):
            continue
    return roots


def wx4_files_roots() -> List[str]:
    seeds = []
    for reg_path in (
        r"Software\Tencent\Weixin",
        r"Software\Tencent\WeChatAppEx",
        r"Software\Tencent\xwechat",
    ):
        for name in ("FileSavePath", "InstallPath", "DataPath"):
            val = _reg_value(reg_path, name)
            if val:
                seeds.append(val)
    docs = documents_dir()
    profile = os.environ.get("USERPROFILE", "")
    seeds.extend([
        docs,
        os.path.join(docs, "xwechat_files"),
        os.path.join(profile, "xwechat_files"),
        os.path.join(profile, "Documents", "xwechat_files"),
        os.path.join(profile, "AppData", "Roaming", "Tencent", "xwechat"),
        r"D:\xwechat_files",
        r"C:\xwechat_files",
    ])
    seeds.extend(_wx4_roots_from_processes())

    found: List[str] = []

    def add(path: Optional[str]):
        n = _normalize_xwechat_root(path) if path else None
        if n and n not in found:
            found.append(n)

    for seed in seeds:
        if not seed:
            continue
        add(seed)
        add(os.path.join(seed, "xwechat_files"))
        parent = os.path.dirname(seed)
        add(os.path.join(parent, "xwechat_files"))
        for hit in _find_xwechat_under(seed, 2):
            add(hit)
    return found


def list_wx3_accounts() -> List[WxAccount]:
    root = wx3_files_root()
    accounts = []
    if not os.path.isdir(root):
        return accounts
    for name in os.listdir(root):
        if name in ("All Users", "Applet", "WMPF"):
            continue
        msg = os.path.join(root, name, "Msg")
        if os.path.isdir(msg):
            accounts.append(WxAccount(
                edition="wx3", wxid=name,
                root=os.path.join(root, name), db_dir=msg,
            ))
    return accounts


def list_wx4_accounts() -> List[WxAccount]:
    accounts = []
    for base in wx4_files_roots():
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for name in names:
            if name.lower() in ("all_users", "all users", "backup"):
                continue
            db = os.path.join(base, name, "db_storage")
            if os.path.isdir(db):
                # folder is usually wxid_xxx_<hash>
                wxid = name
                if name.startswith("wxid_"):
                    parts = name.split("_")
                    if len(parts) >= 2:
                        wxid = "_".join(parts[:2])
                accounts.append(WxAccount(
                    edition="wx4", wxid=wxid,
                    root=os.path.join(base, name), db_dir=db,
                ))
    # de-dup by db_dir
    uniq = {}
    for acc in accounts:
        uniq[acc.db_dir] = acc
    return list(uniq.values())


def _open_db_dirs(proc) -> List[str]:
    dirs = []
    try:
        for f in proc.open_files():
            path = f.path or ""
            if "db_storage" in path.replace("/", "\\").lower():
                n = path
                while os.path.basename(n).lower() != "db_storage" and os.path.dirname(n) != n:
                    n = os.path.dirname(n)
                if os.path.basename(n).lower() == "db_storage" and n not in dirs:
                    dirs.append(n)
    except (psutil.Error, OSError):
        pass
    return dirs


def attach_running(accounts: List[WxAccount]) -> List[WxAccount]:
    procs = running_processes()
    used_acc = set()
    for proc in procs:
        name = proc.info.get("name") or ""
        edition = "wx4" if name == WX4_PROCESS else "wx3"
        exe = proc.info.get("exe") or ""
        ver = _file_version(exe) if exe else ""
        db_dirs = _open_db_dirs(proc)
        matched = False
        for acc in accounts:
            if acc.edition != edition:
                continue
            if db_dirs and acc.db_dir and os.path.normcase(acc.db_dir) in {os.path.normcase(d) for d in db_dirs}:
                acc.pid = proc.pid
                acc.version = ver
                acc.exe = exe
                used_acc.add(id(acc))
                matched = True
                break
        if matched:
            continue
        for acc in accounts:
            if acc.edition == edition and not acc.pid and acc.db_dir:
                acc.pid = proc.pid
                acc.version = ver
                acc.exe = exe
                used_acc.add(id(acc))
                matched = True
                break
        # helper processes without an account folder are ignored
    return accounts


def detect() -> List[WxAccount]:
    accounts = list_wx3_accounts() + list_wx4_accounts()
    return attach_running(accounts)


def pick_default(accounts: Optional[List[WxAccount]] = None) -> Optional[WxAccount]:
    accounts = accounts if accounts is not None else detect()
    ready = [a for a in accounts if a.db_dir]
    running = [a for a in ready if a.pid]
    if running:
        wx4 = [a for a in running if a.edition == "wx4"]
        return wx4[0] if wx4 else running[0]
    if ready:
        wx4 = [a for a in ready if a.edition == "wx4"]
        return wx4[0] if wx4 else ready[0]
    return None
