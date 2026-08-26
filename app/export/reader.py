# -*- coding: utf-8 -*-
"""Read decrypted WeChat 3.x / 4.x databases into a unified message list."""
import hashlib
import os
import sqlite3
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

from .content import decode_blob, display_content, split_group_sender, type_label

WX3_MSG = os.path.join("app", "DataBase", "Msg", "MSG.db")
WX3_MICRO = os.path.join("app", "DataBase", "Msg", "MicroMsg.db")
WX4_DIR = os.path.join("app", "DataBase", "wx4")

CSV_COLUMNS = [
    "会话ID", "会话名称", "发送者ID", "发送者", "是否自己",
    "时间", "消息类型", "类型代码", "内容",
]


def _connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.text_factory = lambda b: b.decode("utf-8", "replace") if isinstance(b, bytes) else b
    return conn


def _tables(conn: sqlite3.Connection) -> List[str]:
    return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]


def _cols(conn: sqlite3.Connection, table: str) -> set:
    return {r[1] for r in conn.execute(f"PRAGMA table_info([{table}])")}


def _pick(cols: set, *names: str) -> Optional[str]:
    for n in names:
        if n in cols:
            return n
    return None


def detect_layout(base: str = ".") -> str:
    wx4 = os.path.join(base, WX4_DIR, "contact", "contact.db")
    wx4b = os.path.join(base, WX4_DIR, "message")
    if os.path.isfile(wx4) or os.path.isdir(wx4b):
        return "wx4"
    if os.path.isfile(os.path.join(base, WX3_MSG)):
        return "wx3"
    return ""


def display_name(info: dict, username: str) -> str:
    if not info:
        return username
    return info.get("remark") or info.get("nick") or info.get("alias") or username


class Wx3Reader:
    def __init__(self, base: str = "."):
        self.msg_path = os.path.join(base, WX3_MSG)
        self.micro_path = os.path.join(base, WX3_MICRO)
        self.own_wxid = ""
        self._contacts = None

    def contacts(self) -> Dict[str, dict]:
        if self._contacts is not None:
            return self._contacts
        out = {}
        if not os.path.isfile(self.micro_path):
            self._contacts = out
            return out
        conn = _connect(self.micro_path)
        try:
            cols = _cols(conn, "Contact")
            sql = "SELECT UserName, Alias, Remark, NickName FROM Contact"
            if "UserName" not in cols:
                return out
            for row in conn.execute(sql):
                out[row[0]] = {
                    "username": row[0],
                    "alias": row[1] or "",
                    "remark": row[2] or "",
                    "nick": row[3] or "",
                    "is_group": "@chatroom" in (row[0] or ""),
                }
        finally:
            conn.close()
        self._contacts = out
        return out

    def iter_messages(self, username: Optional[str] = None) -> Iterable[dict]:
        if not os.path.isfile(self.msg_path):
            return
        conn = _connect(self.msg_path)
        contacts = self.contacts()
        try:
            if username:
                cur = conn.execute(
                    "SELECT localId, Type, SubType, IsSender, CreateTime, StrContent, StrTalker, "
                    "MsgSvrID FROM MSG WHERE StrTalker=? ORDER BY CreateTime",
                    (username,),
                )
            else:
                cur = conn.execute(
                    "SELECT localId, Type, SubType, IsSender, CreateTime, StrContent, StrTalker, "
                    "MsgSvrID FROM MSG ORDER BY CreateTime"
                )
            for row in cur:
                talker = row[6] or ""
                info = contacts.get(talker, {})
                is_send = int(row[3] or 0)
                content = decode_blob(row[5])
                is_group = "@chatroom" in talker
                sender_id, body = split_group_sender(content, is_group and not is_send)
                if is_send:
                    sender_id = self.own_wxid or "me"
                    sender = "我"
                elif is_group:
                    sender = display_name(contacts.get(sender_id or "", {}), sender_id or "") or (sender_id or "")
                else:
                    sender_id = talker
                    sender = display_name(info, talker)
                ts = int(row[4] or 0)
                local_type = int(row[1] or 0)
                yield {
                    "talker": talker,
                    "talker_name": display_name(info, talker),
                    "sender_id": sender_id or "",
                    "sender": sender,
                    "is_self": is_send,
                    "timestamp": ts,
                    "time": datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else "",
                    "type": type_label(local_type),
                    "type_code": local_type,
                    "content": display_content(local_type, body if sender_id else content),
                }
        finally:
            conn.close()


class Wx4Reader:
    def __init__(self, base: str = "."):
        self.root = os.path.join(base, WX4_DIR)
        self.own_wxid = ""
        self._contacts = None

    def _message_dbs(self) -> List[str]:
        folder = os.path.join(self.root, "message")
        if not os.path.isdir(folder):
            # flattened decrypt output
            return [
                os.path.join(self.root, n) for n in os.listdir(self.root)
                if n.startswith("message_") and n.endswith(".db")
            ] if os.path.isdir(self.root) else []
        paths = []
        for n in sorted(os.listdir(folder)):
            if n.startswith("message_") and n.endswith(".db") and "fts" not in n:
                paths.append(os.path.join(folder, n))
        return paths

    def contacts(self) -> Dict[str, dict]:
        if self._contacts is not None:
            return self._contacts
        out = {}
        path = os.path.join(self.root, "contact", "contact.db")
        if not os.path.isfile(path):
            flat = os.path.join(self.root, "contact.db")
            path = flat if os.path.isfile(flat) else ""
        if not path:
            self._contacts = out
            return out
        conn = _connect(path)
        try:
            tables = _tables(conn)
            table = "contact" if "contact" in tables else ("Contact" if "Contact" in tables else None)
            if not table:
                return out
            cols = _cols(conn, table)
            username = _pick(cols, "username", "user_name", "UserName")
            nick = _pick(cols, "nick_name", "nickname", "NickName")
            remark = _pick(cols, "remark", "Remark")
            alias = _pick(cols, "alias", "Alias")
            fields = [c for c in (username, alias, remark, nick) if c]
            sql = f"SELECT {', '.join(fields)} FROM [{table}]"
            for row in conn.execute(sql):
                data = dict(zip(fields, row))
                uid = data.get(username) or ""
                if not uid:
                    continue
                out[uid] = {
                    "username": uid,
                    "alias": data.get(alias) or "",
                    "remark": data.get(remark) or "",
                    "nick": data.get(nick) or "",
                    "is_group": "@chatroom" in uid,
                }
        finally:
            conn.close()
        self._contacts = out
        return out

    def _name2id(self, conn: sqlite3.Connection) -> Dict[int, str]:
        if "Name2Id" not in _tables(conn):
            return {}
        cols = _cols(conn, "Name2Id")
        name_col = _pick(cols, "user_name", "username", "usrName", "UserName")
        if not name_col:
            return {}
        mapping = {}
        for row in conn.execute(f"SELECT rowid, [{name_col}] FROM Name2Id"):
            mapping[int(row[0])] = row[1] or ""
        return mapping

    def iter_messages(self, username: Optional[str] = None) -> Iterable[dict]:
        contacts = self.contacts()
        for db_path in self._message_dbs():
            conn = _connect(db_path)
            try:
                name2id = self._name2id(conn)
                tables = [t for t in _tables(conn) if t.startswith("Msg_")]
                wanted = None
                if username:
                    wanted = "Msg_" + hashlib.md5(username.encode("utf-8")).hexdigest()
                    tables = [t for t in tables if t.lower() == wanted.lower()]
                    if not tables:
                        continue
                inv = {v: k for k, v in name2id.items()}
                for table in tables:
                    talker = ""
                    if table.startswith("Msg_") and len(table) == 4 + 32:
                        # reverse lookup via Name2Id md5
                        digest = table[4:].lower()
                        for uid in name2id.values():
                            if hashlib.md5(uid.encode("utf-8")).hexdigest() == digest:
                                talker = uid
                                break
                    if not talker:
                        talker = table
                    cols = _cols(conn, table)
                    c_type = _pick(cols, "local_type", "Type")
                    c_time = _pick(cols, "create_time", "CreateTime")
                    c_sender = _pick(cols, "real_sender_id", "sender_id")
                    c_body = _pick(cols, "message_content", "StrContent")
                    c_ct = _pick(cols, "WCDB_CT_message_content")
                    if not (c_type and c_time and c_body):
                        continue
                    select = [c_type, c_time, c_body]
                    if c_sender:
                        select.append(c_sender)
                    if c_ct:
                        select.append(c_ct)
                    sql = f"SELECT {', '.join(select)} FROM [{table}] ORDER BY [{c_time}]"
                    for row in conn.execute(sql):
                        local_type = int(row[0] or 0)
                        ts = int(row[1] or 0)
                        flag = row[4] if c_sender and c_ct else (row[3] if (c_ct and not c_sender) else None)
                        raw = decode_blob(row[2], flag)
                        sender_rowid = int(row[3]) if c_sender else 0
                        sender_id = name2id.get(sender_rowid, "")
                        is_group = "@chatroom" in (talker or "")
                        prefix, body = split_group_sender(raw, is_group)
                        if prefix:
                            sender_id = prefix
                        is_self = 0
                        if self.own_wxid and sender_id and (
                            sender_id == self.own_wxid
                            or self.own_wxid.startswith(sender_id + "_")
                            or sender_id in self.own_wxid
                        ):
                            is_self = 1
                        elif not is_group and sender_id and talker and sender_id != talker:
                            is_self = 1
                        info = contacts.get(talker, {})
                        if is_self:
                            sender = "我"
                        elif is_group:
                            sender = display_name(contacts.get(sender_id, {}), sender_id or "")
                        else:
                            sender = display_name(info, talker or sender_id)
                        yield {
                            "talker": talker or username or "",
                            "talker_name": display_name(info, talker or username or ""),
                            "sender_id": sender_id or "",
                            "sender": sender,
                            "is_self": is_self,
                            "timestamp": ts,
                            "time": datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else "",
                            "type": type_label(local_type),
                            "type_code": local_type,
                            "content": display_content(local_type, body),
                        }
            finally:
                conn.close()


def get_reader(base: str = ".", own_wxid: str = ""):
    layout = detect_layout(base)
    if layout == "wx4":
        r = Wx4Reader(base)
        r.own_wxid = own_wxid
        return r
    if layout == "wx3":
        r = Wx3Reader(base)
        r.own_wxid = own_wxid
        return r
    return None
