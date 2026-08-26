# -*- coding: utf-8 -*-
"""Detect → extract keys → decrypt → export CSV."""
import os
import shutil
from typing import Callable, Optional

from app.decrypt.detect import WxAccount, pick_default
from app.decrypt.sqlcipher import decrypt_file, parse_key_hex
from app.decrypt.wx_keys import fill_keys, iter_db_files
from app.export.compat import convert_wx4_to_wx3
from app.export.csv_export import export_all_csv, export_contacts_csv, export_csv
from app.export.reader import WX4_DIR

Progress = Optional[Callable[[str], None]]

WX3_OUT = os.path.join("app", "DataBase", "Msg")
WX4_OUT = WX4_DIR
EXPORT_DIR = os.path.join("data", "聊天记录")


def _log(progress: Progress, msg: str):
    if progress:
        progress(msg)
    else:
        print(msg)


def decrypt_account(account: WxAccount, progress: Progress = None) -> dict:
    if not account.db_dir or not os.path.isdir(account.db_dir):
        raise FileNotFoundError("未找到微信数据目录")
    _log(progress, f"正在从进程读取密钥（{account.edition}）...")
    if not account.keys and not account.key:
        fill_keys(account)
    if account.edition == "wx4":
        if not account.keys:
            raise RuntimeError(
                "未从 Weixin.exe 匹配到数据库密钥。请确认：已登录微信4.x、本程序以管理员运行，"
                "并先在微信里打开过聊天列表。"
            )
        out_root = WX4_OUT
        if os.path.isdir(out_root):
            shutil.rmtree(out_root, ignore_errors=True)
        os.makedirs(out_root, exist_ok=True)
        ok = fail = 0
        for rel, path in iter_db_files(account.db_dir):
            hex_key = account.keys.get(rel)
            if not hex_key:
                fail += 1
                _log(progress, f"跳过无密钥: {rel}")
                continue
            key = parse_key_hex(hex_key)
            dest = os.path.join(out_root, rel)
            success, info = decrypt_file(key, path, dest)
            if success:
                ok += 1
            else:
                fail += 1
                _log(progress, f"解密失败 {rel}: {info}")
        _log(progress, f"解密完成: 成功 {ok}，失败 {fail}")
        _log(progress, "正在转换为兼容数据库...")
        conv = convert_wx4_to_wx3(".", own_wxid=account.wxid)
        return {"ok": ok, "fail": fail, "out": out_root, "compat": conv}

    if not account.key or account.key == "None":
        raise RuntimeError(
            "未从 WeChat.exe 读取到密钥。请确认已登录旧版微信 3.x，并以管理员运行。"
        )
    key = parse_key_hex(account.key)
    if not key:
        raise RuntimeError("密钥格式错误")
    os.makedirs(WX3_OUT, exist_ok=True)
    ok = fail = 0
    for rel, path in iter_db_files(account.db_dir):
        dest = os.path.join(WX3_OUT, os.path.basename(path))
        success, info = decrypt_file(key, path, dest)
        if success:
            ok += 1
        else:
            fail += 1
            _log(progress, f"解密失败 {os.path.basename(path)}: {info}")
    _merge_wx3_msg()
    _log(progress, f"解密完成: 成功 {ok}，失败 {fail}")
    return {"ok": ok, "fail": fail, "out": WX3_OUT}


def _merge_wx3_msg():
    from app.DataBase.merge import merge_MediaMSG_databases, merge_databases
    src0 = os.path.join(WX3_OUT, "MSG0.db")
    target = os.path.join(WX3_OUT, "MSG.db")
    if os.path.isfile(src0):
        if os.path.isfile(target):
            os.remove(target)
        shutil.copy2(src0, target)
        sources = [os.path.join(WX3_OUT, f"MSG{i}.db") for i in range(1, 200)]
        try:
            merge_databases(sources, target)
        except FileNotFoundError:
            pass
    media0 = os.path.join(WX3_OUT, "MediaMSG0.db")
    media_t = os.path.join(WX3_OUT, "MediaMSG.db")
    if os.path.isfile(media0):
        if os.path.isfile(media_t):
            os.remove(media_t)
        shutil.copy2(media0, media_t)
        sources = [os.path.join(WX3_OUT, f"MediaMSG{i}.db") for i in range(1, 200)]
        try:
            merge_MediaMSG_databases(sources, media_t)
        except FileNotFoundError:
            pass


def export_messages(out_dir: str = EXPORT_DIR, username: Optional[str] = None,
                    own_wxid: str = "", progress: Progress = None) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    if username:
        path = os.path.join(out_dir, f"{username}.csv")
        result = export_csv(path, username=username, own_wxid=own_wxid)
        _log(progress, f"已导出 {result['count']} 条 -> {result['path']}")
        return result
    result = export_all_csv(out_dir, own_wxid=own_wxid)
    contacts = export_contacts_csv(os.path.join(out_dir, "联系人.csv"))
    result["contacts"] = contacts
    _log(progress, f"已导出全部 {result['count']} 条 -> {result['path']}")
    _log(progress, f"联系人 {contacts['count']} 条 -> {contacts['path']}")
    return result


def run(out_dir: str = EXPORT_DIR, username: Optional[str] = None,
        decrypt: bool = True, account: Optional[WxAccount] = None,
        progress: Progress = None) -> dict:
    info = {}
    acc = account or pick_default()
    if decrypt:
        if acc is None:
            raise RuntimeError("未检测到微信数据和进程。请先登录 PC 微信。")
        _log(progress, f"检测到 {acc.edition}  wxid={acc.wxid or '?'}  version={acc.version or '?'}")
        info["decrypt"] = decrypt_account(acc, progress=progress)
        own = acc.wxid
    else:
        own = (acc.wxid if acc else "")
    info["export"] = export_messages(out_dir, username=username, own_wxid=own, progress=progress)
    info["account"] = {
        "edition": acc.edition if acc else "",
        "wxid": acc.wxid if acc else "",
        "version": acc.version if acc else "",
        "db_dir": acc.db_dir if acc else "",
    }
    return info
