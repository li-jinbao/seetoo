# -*- coding: utf-8 -*-
"""Normalize WeChat message payloads into readable text."""
import re
from typing import Optional

TYPE_LABELS = {
    1: "文本",
    3: "图片",
    34: "语音",
    42: "名片",
    43: "视频",
    47: "表情",
    48: "位置",
    49: "链接/文件/引用",
    50: "通话",
    10000: "系统",
    10002: "系统",
}

_ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
_USER_RE = re.compile(r"^[\w.\-]+(@[\w]+)?$")


def decode_blob(value, compress_flag=None) -> str:
    if value is None:
        return ""
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, bytes):
        if not value:
            return ""
        if compress_flag == 4 or value.startswith(_ZSTD_MAGIC):
            try:
                import zstandard
                value = zstandard.ZstdDecompressor().decompress(value)
            except Exception:
                pass
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return value.decode("utf-8", errors="replace")
    return str(value)


def split_group_sender(content: str, is_group: bool):
    if not is_group or not content:
        return None, content
    if "\n" not in content:
        return None, content
    first, rest = content.split("\n", 1)
    first = first.strip().rstrip(":")
    if _USER_RE.match(first) and (first.startswith("wxid_") or "@" in first or first.startswith("gh_")):
        return first, rest
    if _USER_RE.match(first) and len(first) >= 6:
        return first, rest
    return None, content


def xml_field(content: str, tag: str) -> str:
    m = re.search(rf"<{tag}><!\[CDATA\[(.*?)]]></{tag}>", content, re.S)
    if m:
        return m.group(1).strip()
    m = re.search(rf"<{tag}>(.*?)</{tag}>", content, re.S)
    return m.group(1).strip() if m else ""


def display_content(local_type: int, content: str) -> str:
    if not content:
        return {
            3: "[图片]", 34: "[语音]", 43: "[视频]", 47: "[表情]",
            42: "[名片]", 48: "[位置]", 50: "[通话]",
        }.get(local_type, "")
    if local_type in (1, 10000, 10002):
        return content
    if local_type == 3:
        return content if content.startswith("[") else "[图片]"
    if local_type == 34:
        return "[语音]"
    if local_type == 43:
        return "[视频]"
    if local_type == 47:
        return "[表情]"
    if local_type == 42:
        nick = xml_field(content, "nickname") or xml_field(content, "nickname")
        return f"[名片]{nick}" if nick else "[名片]"
    if local_type == 48:
        return xml_field(content, "label") or "[位置]"
    if local_type == 49 or "<appmsg" in content or "<msg>" in content:
        title = xml_field(content, "title")
        app = xml_field(content, "appname")
        url = xml_field(content, "url")
        if title and url:
            return f"{title} {url}"
        if title:
            return f"[{app}] {title}".strip() if app else title
        return content[:500]
    label = TYPE_LABELS.get(local_type)
    if label and local_type not in (1,):
        return f"[{label}] {content[:200]}".strip()
    return content


def type_label(local_type: int) -> str:
    return TYPE_LABELS.get(local_type, f"类型{local_type}")
