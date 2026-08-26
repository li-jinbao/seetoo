# -*- coding: utf-8 -*-
import csv
import os
from typing import Optional

from .reader import CSV_COLUMNS, get_reader


def _safe_name(name: str) -> str:
    bad = '\\/:*?"<>|\n\r\t'
    out = "".join("_" if c in bad else c for c in (name or "chat"))
    return out.strip() or "chat"


def export_csv(out_path: str, username: Optional[str] = None, base: str = ".", own_wxid: str = "") -> dict:
    reader = get_reader(base, own_wxid=own_wxid)
    if reader is None:
        raise FileNotFoundError("未找到已解密的数据库。请先登录微信并完成解密。")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    count = 0
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(CSV_COLUMNS)
        for msg in reader.iter_messages(username):
            writer.writerow([
                msg["talker"], msg["talker_name"], msg["sender_id"], msg["sender"],
                "是" if msg["is_self"] else "否",
                msg["time"], msg["type"], msg["type_code"], msg["content"],
            ])
            count += 1
    return {"path": os.path.abspath(out_path), "count": count}


def export_all_csv(out_dir: str, base: str = ".", own_wxid: str = "") -> dict:
    reader = get_reader(base, own_wxid=own_wxid)
    if reader is None:
        raise FileNotFoundError("未找到已解密的数据库。请先登录微信并完成解密。")
    os.makedirs(out_dir, exist_ok=True)
    all_path = os.path.join(out_dir, "全部消息.csv")
    by_talker = {}
    total = 0
    with open(all_path, "w", newline="", encoding="utf-8-sig") as fall:
        wall = csv.writer(fall)
        wall.writerow(CSV_COLUMNS)
        for msg in reader.iter_messages(None):
            row = [
                msg["talker"], msg["talker_name"], msg["sender_id"], msg["sender"],
                "是" if msg["is_self"] else "否",
                msg["time"], msg["type"], msg["type_code"], msg["content"],
            ]
            wall.writerow(row)
            key = msg["talker"] or "unknown"
            if key not in by_talker:
                name = _safe_name(msg["talker_name"] or key)
                path = os.path.join(out_dir, name, f"{name}.csv")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                fh = open(path, "w", newline="", encoding="utf-8-sig")
                w = csv.writer(fh)
                w.writerow(CSV_COLUMNS)
                by_talker[key] = (fh, w, path, 0)
            fh, w, path, n = by_talker[key]
            w.writerow(row)
            by_talker[key] = (fh, w, path, n + 1)
            total += 1
    files = []
    for fh, w, path, n in by_talker.values():
        fh.close()
        files.append({"path": path, "count": n})
    return {"path": os.path.abspath(all_path), "count": total, "chats": files}


def export_contacts_csv(out_path: str, base: str = ".") -> dict:
    reader = get_reader(base)
    if reader is None:
        raise FileNotFoundError("未找到已解密的数据库。请先登录微信并完成解密。")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    contacts = reader.contacts()
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["用户名", "备注", "昵称", "别名", "是否群聊"])
        for uid, info in contacts.items():
            w.writerow([
                uid, info.get("remark", ""), info.get("nick", ""),
                info.get("alias", ""), "是" if info.get("is_group") else "否",
            ])
    return {"path": os.path.abspath(out_path), "count": len(contacts)}
