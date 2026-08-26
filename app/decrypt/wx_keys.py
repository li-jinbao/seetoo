# -*- coding: utf-8 -*-
"""Extract database keys from a running WeChat / Weixin process."""
import ctypes
import os
import re
import struct
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

import psutil

from app.log import logger

from . import get_wx_info
from .detect import WX4_PROCESS, WxAccount
from .sqlcipher import KEY_SIZE, detect_cipher, parse_key_hex, read_salt, verify_v4

# 4.0.x cached `x'<enc_key_hex><salt_hex>'`; 4.1.11+ often dropped that cache.
KEY_BLOB_RE = re.compile(rb"[xX]'((?:[0-9A-Fa-f]{2}){32,96})'")
CIPHER_NAME = b"com.Tencent.WCDB.Config.Cipher"
# WCDB 4.1.11+ Config.Cipher payload XOR mask (from public wcdb-key-tool)
CIPHER_XOR_MASK = bytes.fromhex(
    "d2c7442458020000004889442450488b"
    "450048844c2448488944254048584c24"
)
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
READABLE = {0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80}
USER_SPACE_LIMIT = 0x00007FFFFFFFFFFF
CONFIG_BLOB_MAX = 1024
Progress = Optional[Callable[[str], None]]
kernel32 = ctypes.windll.kernel32
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.ReadProcessMemory.restype = ctypes.c_int
kernel32.ReadProcessMemory.argtypes = [
    ctypes.c_void_p,
    ctypes.c_uint64,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.VirtualQueryEx.restype = ctypes.c_size_t
kernel32.VirtualQueryEx.argtypes = [
    ctypes.c_void_p,
    ctypes.c_uint64,
    ctypes.c_void_p,
    ctypes.c_size_t,
]


class MEMORY_BASIC_INFORMATION64(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_uint64),
        ("AllocationBase", ctypes.c_uint64),
        ("AllocationProtect", ctypes.c_uint32),
        ("_pad1", ctypes.c_uint32),
        ("RegionSize", ctypes.c_uint64),
        ("State", ctypes.c_uint32),
        ("Protect", ctypes.c_uint32),
        ("Type", ctypes.c_uint32),
        ("_pad2", ctypes.c_uint32),
    ]


def _log(progress: Progress, msg: str):
    logger.info(msg)
    if progress:
        progress(msg)
    else:
        print(msg)


def _probable_key(data: bytes, min_unique: int = 12) -> bool:
    return (
        len(data) == KEY_SIZE
        and len(set(data)) >= min_unique
        and data not in (b"\x00" * KEY_SIZE, b"\xff" * KEY_SIZE)
    )


def _xor_repeat(data: bytes, mask: bytes) -> bytes:
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(data))


def _u64(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 8 > len(data):
        return 0
    return struct.unpack_from("<Q", data, offset)[0]


def weixin_pids() -> List[int]:
    found = []
    for proc in psutil.process_iter(["name", "pid", "memory_info"]):
        if (proc.info.get("name") or "") == WX4_PROCESS:
            rss = 0
            try:
                rss = proc.info["memory_info"].rss
            except Exception:
                pass
            found.append((proc.info["pid"], rss))
    found.sort(key=lambda x: -x[1])
    return [pid for pid, _ in found]


def _open_pid(pid: int):
    handle = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    if not handle:
        logger.warning(f"open pid {pid} failed (需要管理员权限)")
        return None
    return handle


def _close_pid(handle):
    if handle:
        kernel32.CloseHandle(handle)


def _read_bytes(handle, addr: int, size: int) -> bytes:
    if size <= 0 or addr <= 0:
        return b""
    buf = ctypes.create_string_buffer(size)
    nread = ctypes.c_size_t(0)
    ok = kernel32.ReadProcessMemory(
        handle,
        ctypes.c_uint64(addr),
        buf,
        ctypes.c_size_t(size),
        ctypes.byref(nread),
    )
    if not ok:
        return b""
    return buf.raw[: nread.value]


def _enum_regions(handle) -> List[Tuple[int, int]]:
    regions = []
    addr = 0
    mbi = MEMORY_BASIC_INFORMATION64()
    while addr < USER_SPACE_LIMIT:
        got = kernel32.VirtualQueryEx(
            handle,
            ctypes.c_uint64(addr),
            ctypes.byref(mbi),
            ctypes.sizeof(mbi),
        )
        if not got:
            break
        protect = int(mbi.Protect)
        size = int(mbi.RegionSize)
        if (
            mbi.State == MEM_COMMIT
            and (protect & 0xFF) in READABLE
            and not (protect & PAGE_GUARD)
            and 0 < size < 500 * 1024 * 1024
        ):
            regions.append((int(mbi.BaseAddress), size))
        nxt = int(mbi.BaseAddress) + size
        if nxt <= addr:
            break
        addr = nxt
    return regions


def _iter_chunks(handle, regions: List[Tuple[int, int]], overlap: int = 0, chunk_size: int = 2 * 1024 * 1024):
    for base, size in regions:
        offset = 0
        tail = b""
        tail_base = base
        while offset < size:
            current = min(chunk_size, size - offset)
            chunk = _read_bytes(handle, base + offset, current)
            data_base = tail_base if tail else base + offset
            data = tail + chunk
            if data:
                yield data_base, data
            if overlap and data:
                tail = data[-overlap:]
                tail_base = data_base + max(0, len(data) - len(tail))
            else:
                tail = b""
                tail_base = base + offset + current
            offset += current


def _find_bytes(handle, regions: List[Tuple[int, int]], needle: bytes, limit: int = 0) -> List[int]:
    if not needle:
        return []
    found: List[int] = []
    seen: Set[int] = set()
    overlap = max(0, len(needle) - 1)
    for data_base, haystack in _iter_chunks(handle, regions, overlap=overlap):
        pos = haystack.find(needle)
        while pos >= 0:
            addr = data_base + pos
            if addr not in seen:
                seen.add(addr)
                found.append(addr)
                if limit and len(found) >= limit:
                    return found
            pos = haystack.find(needle, pos + 1)
    return found


def _extract_hex_keys(blob: bytes, pairs: list, keys: list, seen_keys: set, seen_pairs: set):
    if not blob:
        return
    for m in KEY_BLOB_RE.finditer(blob):
        run = m.group(1).decode("ascii").lower()
        starts = [0]
        if len(run) > 96:
            starts.extend(range(0, len(run) - 63, 32))
            starts.append(len(run) - 64)
        for start in dict.fromkeys(starts):
            if start < 0 or start + 64 > len(run):
                continue
            try:
                key = bytes.fromhex(run[start:start + 64])
            except ValueError:
                continue
            if not _probable_key(key, min_unique=12):
                continue
            if key not in seen_keys:
                seen_keys.add(key)
                keys.append(key)
            if start + 96 <= len(run):
                try:
                    salt = bytes.fromhex(run[start + 64:start + 96])
                except ValueError:
                    continue
                if len(salt) != 16:
                    continue
                tag = salt + key
                if tag not in seen_pairs:
                    seen_pairs.add(tag)
                    pairs.append((salt, key))


def _ingest_blob(blob: bytes, pairs: list, keys: list, passphrases: list, seen_keys: set, seen_pairs: set, seen_pass: set):
    for sample in (blob, _xor_repeat(blob, CIPHER_XOR_MASK)):
        _extract_hex_keys(sample, pairs, keys, seen_keys, seen_pairs)
        if _probable_key(sample[:KEY_SIZE], min_unique=15):
            chunk = sample[:KEY_SIZE]
            if chunk not in seen_pass:
                seen_pass.add(chunk)
                passphrases.append(chunk)


def scan_pid_memory(pid: int) -> Tuple[List[Tuple[bytes, bytes]], List[bytes], List[bytes], dict]:
    """Return (salt,enc_key) pairs, raw enc_key candidates, passphrase candidates, stats."""
    stats = {"cipher_str": 0, "cipher_nodes": 0, "cipher_blobs": 0, "hex_keys": 0, "pairs": 0}
    handle = _open_pid(pid)
    if not handle:
        return [], [], [], stats
    try:
        regions = _enum_regions(handle)
        pairs: List[Tuple[bytes, bytes]] = []
        keys: List[bytes] = []
        passphrases: List[bytes] = []
        seen_keys = set()
        seen_pairs = set()
        seen_pass = set()

        needle_addrs = _find_bytes(handle, regions, CIPHER_NAME, limit=80)
        stats["cipher_str"] = len(needle_addrs)
        needle_set = set(needle_addrs)
        if needle_addrs:
            pair_patterns = [
                struct.pack("<Q", addr) + struct.pack("<Q", len(CIPHER_NAME))
                for addr in needle_addrs
            ]
            seen_config: Set[int] = set()
            overlap = 0x80
            for data_base, data in _iter_chunks(handle, regions, overlap=overlap):
                for pattern in pair_patterns:
                    pos = data.find(pattern)
                    while pos >= 0:
                        qaddr = data_base + pos
                        node = _read_bytes(handle, max(qaddr - 0x10, 0), 0x50)
                        pos = data.find(pattern, pos + 1)
                        if len(node) < 0x40:
                            continue
                        if _u64(node, 0x10) not in needle_set or _u64(node, 0x18) != len(CIPHER_NAME):
                            continue
                        config_ptr = _u64(node, 0x28)
                        if not (0x10000 < config_ptr < USER_SPACE_LIMIT) or config_ptr in seen_config:
                            continue
                        seen_config.add(config_ptr)
                        stats["cipher_nodes"] += 1
                        obj = _read_bytes(handle, config_ptr + 0x88, 0x28)
                        if len(obj) < 0x18:
                            continue
                        data_ptr = _u64(obj, 0x8)
                        data_len = _u64(obj, 0x10)
                        if not (0 < data_len <= CONFIG_BLOB_MAX and 0x10000 < data_ptr < USER_SPACE_LIMIT):
                            continue
                        blob = _read_bytes(handle, data_ptr, int(data_len))
                        if len(blob) != int(data_len):
                            continue
                        stats["cipher_blobs"] += 1
                        _ingest_blob(blob, pairs, keys, passphrases, seen_keys, seen_pairs, seen_pass)

        # 4.0.x：仍可能缓存明文 x'<enc_key><salt>'。4.1.x 的 Cipher blob 已够用时不必再扫。
        if not pairs and not keys:
            for prefix in (b"x'", b"X'"):
                for addr in _find_bytes(handle, regions, prefix, limit=4000):
                    _extract_hex_keys(_read_bytes(handle, addr, 160), pairs, keys, seen_keys, seen_pairs)

        stats["hex_keys"] = len(keys)
        stats["pairs"] = len(pairs)
        return pairs, keys, passphrases, stats
    finally:
        _close_pid(handle)


def scan_salt_neighbors(pid: int, salts: Dict[str, Tuple[str, bytes]]) -> List[bytes]:
    """4.1.x: passphrase may sit near a cached page that starts with the db salt."""
    handle = _open_pid(pid)
    if not handle:
        return []
    try:
        regions = _enum_regions(handle)
        found = []
        seen = set()
        salt_hits = 0
        samples = [salt for _rel, (_path, salt) in list(salts.items())[:6]]
        hits_per_salt = {salt: 0 for salt in samples}
        overlap = 15
        for data_base, haystack in _iter_chunks(handle, regions, overlap=overlap):
            for salt in samples:
                if hits_per_salt[salt] >= 8:
                    continue
                pos = haystack.find(salt)
                while pos >= 0 and hits_per_salt[salt] < 8:
                    addr = data_base + pos
                    salt_hits += 1
                    hits_per_salt[salt] += 1
                    window = _read_bytes(handle, max(addr - 256, 0), 512)
                    for off in range(0, max(0, len(window) - 31), 8):
                        chunk = window[off:off + 32]
                        if _probable_key(chunk, min_unique=15) and chunk not in seen:
                            seen.add(chunk)
                            found.append(chunk)
                    pos = haystack.find(salt, pos + 1)
            if all(n >= 8 for n in hits_per_salt.values()):
                break
        if salt_hits:
            logger.info(f"PID {pid} salt 命中 {salt_hits}，邻近候选 {len(found)}")
        return found
    finally:
        _close_pid(handle)


def iter_db_files(db_dir: str) -> Iterable[Tuple[str, str]]:
    for root, _, files in os.walk(db_dir):
        for name in files:
            if not name.endswith(".db"):
                continue
            if name.endswith(("-wal", "-shm")):
                continue
            if "fts" in name.lower() or name in ("xInfo.db",):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, db_dir).replace("\\", "/")
            yield rel, path


def _anchor_db(salts: dict) -> Optional[Tuple[str, str, bytes]]:
    prefer = ("message/message_0.db", "contact/contact.db", "session/session.db")
    for name in prefer:
        if name in salts:
            path, salt = salts[name]
            return name, path, salt
    if salts:
        rel = next(iter(salts))
        path, salt = salts[rel]
        return rel, path, salt
    return None


def _apply_pairs(mapping: Dict[str, bytes], pairs: List[Tuple[bytes, bytes]], salts: dict):
    for salt, key in pairs:
        for rel, (path, fsalt) in salts.items():
            if rel in mapping:
                continue
            if salt == fsalt and verify_v4(key, path, derived=True):
                mapping[rel] = key


def _apply_raw_keys(mapping: Dict[str, bytes], keys: List[bytes], salts: dict):
    unmatched = [rel for rel in salts if rel not in mapping]
    for rel in unmatched:
        path, _ = salts[rel]
        for key in keys:
            if verify_v4(key, path, derived=True):
                mapping[rel] = key
                break


def match_wx4_keys(db_dir: str, process_name: str = WX4_PROCESS, progress: Progress = None) -> Dict[str, bytes]:
    """Map relative db path -> 32-byte key (derived enc_key after verification)."""
    salts = {}
    for rel, path in iter_db_files(db_dir):
        salt = read_salt(path)
        if salt:
            salts[rel] = (path, salt)
    if not salts:
        return {}

    pids = weixin_pids()
    if not pids:
        raise RuntimeError("Weixin.exe 未运行")
    _log(progress, f"扫描 {len(pids)} 个 Weixin.exe 进程（4.1.x 走 Config.Cipher 对象，不再扫 x' 明文密钥）")

    mapping: Dict[str, bytes] = {}
    pairs: List[Tuple[bytes, bytes]] = []
    raw_keys: List[bytes] = []
    passphrases: List[bytes] = []
    seen_keys = set()
    seen_pass = set()

    for pid in pids:
        _log(progress, f"读取 PID {pid}（字面量扫描 Config.Cipher）...")
        p_pairs, p_keys, p_pass, stats = scan_pid_memory(pid)
        _log(
            progress,
            f"PID {pid}: Cipher字符串 {stats['cipher_str']}，对象 {stats['cipher_nodes']}，"
            f"blob {stats['cipher_blobs']}，hex密钥 {stats['hex_keys']}，salt配对 {stats['pairs']}",
        )
        pairs.extend(p_pairs)
        for key in p_keys:
            if key not in seen_keys:
                seen_keys.add(key)
                raw_keys.append(key)
        for key in p_pass:
            if key not in seen_pass:
                seen_pass.add(key)
                passphrases.append(key)

        _apply_pairs(mapping, p_pairs, salts)
        _apply_raw_keys(mapping, p_keys, salts)
        if len(mapping) >= len(salts):
            _log(progress, f"已用 HMAC 匹配全部 {len(mapping)} 个数据库")
            return mapping

        if len(mapping) < len(salts):
            for key in scan_salt_neighbors(pid, salts):
                if key not in seen_pass:
                    seen_pass.add(key)
                    passphrases.append(key)

    _log(progress, f"候选 raw 密钥 {len(raw_keys)} 个，salt 配对 {len(pairs)} 个，口令候选 {len(passphrases)} 个")
    _apply_pairs(mapping, pairs, salts)
    _apply_raw_keys(mapping, raw_keys, salts)

    unmatched = [rel for rel in salts if rel not in mapping]
    if unmatched and passphrases:
        anchor = _anchor_db({k: salts[k] for k in unmatched})
        if anchor:
            rel0, path0, _ = anchor
            _log(progress, f"按口令派生验证 {rel0}（每个候选约 0.2s，共 {len(passphrases)} 个）...")
            hit = None
            for i, key in enumerate(passphrases[:60]):
                kind = detect_cipher(key, path0)
                if kind in ("v4-pass", "v4-pass-64k", "v4-raw"):
                    hit = (key, kind)
                    _log(progress, f"口令命中（{kind}），正在派生其余数据库")
                    break
                if i and i % 10 == 0:
                    _log(progress, f"已试 {i}/{min(60, len(passphrases))} 个口令候选")
            if hit:
                key, kind = hit
                for rel, (path, _) in salts.items():
                    if rel in mapping:
                        continue
                    if detect_cipher(key, path) in ("v4-pass", "v4-pass-64k", "v4-raw", kind):
                        mapping[rel] = key
    return mapping


def extract_wx3_key(account: WxAccount) -> str:
    addr_len = 8
    if account.exe:
        addr_len = get_wx_info.get_exe_bit(account.exe) // 8
    root = account.root or (
        os.path.dirname(account.db_dir) if os.path.basename(account.db_dir).lower() == "msg" else account.db_dir
    )
    key = get_wx_info.get_key(root, addr_len)
    return key if key and key != "None" else ""


def fill_keys(account: WxAccount, progress: Progress = None) -> WxAccount:
    if not account.db_dir or not os.path.isdir(account.db_dir):
        return account
    if account.edition == "wx4":
        mapping = match_wx4_keys(account.db_dir, WX4_PROCESS, progress=progress)
        account.keys = {rel: key.hex() for rel, key in mapping.items()}
        if account.keys:
            account.key = next(iter(account.keys.values()))
        return account
    key = extract_wx3_key(account)
    account.key = key
    if key:
        account.keys = {"MSG": key}
    return account


def parse_user_key(text: str) -> Optional[bytes]:
    return parse_key_hex(text or "")
