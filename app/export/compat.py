# -*- coding: utf-8 -*-
"""Build WeChat 3.x-style MSG.db / MicroMsg.db from decrypted WeChat 4.x files so the old UI can open them."""
import hashlib
import os
import sqlite3
from typing import Optional

from .content import decode_blob, split_group_sender
from .reader import WX3_MICRO, WX3_MSG, WX4_DIR, Wx4Reader


def _connect(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    return sqlite3.connect(path)


def _init_msg(path: str):
    if os.path.exists(path):
        os.remove(path)
    conn = _connect(path)
    conn.execute(
        """
        CREATE TABLE MSG (
            localId INTEGER PRIMARY KEY AUTOINCREMENT,
            TalkerId INTEGER DEFAULT 0,
            MsgSvrID INTEGER,
            Type INTEGER,
            SubType INTEGER DEFAULT 0,
            IsSender INTEGER,
            CreateTime INTEGER,
            Sequence INTEGER DEFAULT 0,
            Status INTEGER DEFAULT 0,
            StrTalker TEXT,
            StrContent TEXT,
            DisplayContent TEXT,
            BytesExtra BLOB,
            CompressContent BLOB,
            Reserved0 INTEGER DEFAULT 0,
            Reserved1 INTEGER DEFAULT 0
        )
        """
    )
    conn.execute("CREATE INDEX IDX_Talker ON MSG(StrTalker, CreateTime)")
    conn.commit()
    return conn


def _init_micro(path: str):
    if os.path.exists(path):
        os.remove(path)
    conn = _connect(path)
    conn.execute(
        """
        CREATE TABLE Contact (
            UserName TEXT PRIMARY KEY,
            Alias TEXT,
            Type INTEGER,
            Remark TEXT,
            NickName TEXT,
            PYInitial TEXT,
            RemarkPYInitial TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE ContactHeadImgUrl (
            usrName TEXT PRIMARY KEY,
            smallHeadImgUrl TEXT,
            bigHeadImgUrl TEXT
        )
        """
    )
    conn.commit()
    return conn


def _copy_head_images(base: str, misc_path: str) -> int:
    """Build 3.x Misc.db ContactHeadImg1 from WeChat 4.x head_image.db."""
    src = os.path.join(base, WX4_DIR, "head_image", "head_image.db")
    if not os.path.isfile(src):
        src = os.path.join(base, WX4_DIR, "head_image.db")
    if not os.path.isfile(src):
        return 0
    src_conn = sqlite3.connect(src)
    try:
        tables = [r[0] for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        table = next((t for t in tables if t.lower() in ("head_image", "headimage")), None)
        if not table:
            return 0
        cols = {r[1] for r in src_conn.execute(f"PRAGMA table_info([{table}])")}
        user_col = next((c for c in ("username", "usrName", "user_name") if c in cols), None)
        buf_col = next((c for c in ("image_buffer", "smallHeadBuf", "head_buf") if c in cols), None)
        if not user_col or not buf_col:
            return 0
        rows = list(src_conn.execute(f"SELECT [{user_col}], [{buf_col}] FROM [{table}]"))
    finally:
        src_conn.close()
    if os.path.exists(misc_path):
        os.remove(misc_path)
    conn = _connect(misc_path)
    conn.execute(
        "CREATE TABLE ContactHeadImg1 (usrName TEXT PRIMARY KEY, smallHeadBuf BLOB)"
    )
    n = 0
    for uid, buf in rows:
        if not uid or not buf:
            continue
        conn.execute(
            "INSERT OR REPLACE INTO ContactHeadImg1(usrName, smallHeadBuf) VALUES (?,?)",
            (uid, buf),
        )
        n += 1
    conn.commit()
    conn.close()
    return n


def convert_wx4_to_wx3(base: str = ".", own_wxid: str = "") -> dict:
    reader = Wx4Reader(base)
    reader.own_wxid = own_wxid
    msg_path = os.path.join(base, WX3_MSG)
    micro_path = os.path.join(base, WX3_MICRO)
    contacts = reader.contacts()

    micro = _init_micro(micro_path)
    for uid, info in contacts.items():
        micro.execute(
            "INSERT OR REPLACE INTO Contact(UserName, Alias, Type, Remark, NickName, PYInitial, RemarkPYInitial) "
            "VALUES (?,?,?,?,?,?,?)",
            (uid, info.get("alias", ""), 3, info.get("remark", ""), info.get("nick", ""), "", ""),
        )
        micro.execute(
            "INSERT OR REPLACE INTO ContactHeadImgUrl(usrName, smallHeadImgUrl, bigHeadImgUrl) VALUES (?,?,?)",
            (uid, "", ""),
        )
    micro.commit()
    micro.close()

    misc_n = _copy_head_images(base, os.path.join(base, "app", "DataBase", "Msg", "Misc.db"))

    msg = _init_msg(msg_path)
    rows = []
    for m in reader.iter_messages(None):
        rows.append((
            0,
            0,
            m["type_code"],
            0,
            1 if m["is_self"] else 0,
            m["timestamp"],
            0,
            0,
            m["talker"],
            m["content"],
            "",
            None,
            None,
            0,
            1 if m["is_self"] else 0,
        ))
        if len(rows) >= 5000:
            msg.executemany(
                "INSERT INTO MSG (TalkerId, MsgSvrID, Type, SubType, IsSender, CreateTime, Sequence, Status, "
                "StrTalker, StrContent, DisplayContent, BytesExtra, CompressContent, Reserved0, Reserved1) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
            rows.clear()
    if rows:
        msg.executemany(
            "INSERT INTO MSG (TalkerId, MsgSvrID, Type, SubType, IsSender, CreateTime, Sequence, Status, "
            "StrTalker, StrContent, DisplayContent, BytesExtra, CompressContent, Reserved0, Reserved1) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
    msg.commit()
    n = msg.execute("SELECT count(*) FROM MSG").fetchone()[0]
    msg.close()
    return {
        "msg_db": os.path.abspath(msg_path),
        "micro_db": os.path.abspath(micro_path),
        "messages": n,
        "avatars": misc_n,
    }
