# -*- coding: utf-8 -*-
"""Turn an edited chat CSV into a standalone HTML page."""
import csv
import html
import os
from typing import List


def _open_csv(path: str):
    last_err = None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            f = open(path, newline="", encoding=enc)
            sample = f.read(4096)
            f.seek(0)
            if not sample.strip():
                f.close()
                raise ValueError("CSV 是空的")
            return f
        except UnicodeDecodeError as e:
            last_err = e
            continue
    raise UnicodeDecodeError("csv", b"", 0, 1, str(last_err or "无法识别编码"))


def _is_self(value: str) -> bool:
    return (value or "").strip() in ("是", "1", "true", "True", "YES", "yes")


def _read_rows(path: str) -> List[dict]:
    f = _open_csv(path)
    try:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("CSV 没有表头。请保留导出时的第一行。")
        rows = []
        for row in reader:
            if not row or all(not (v or "").strip() for v in row.values()):
                continue
            content = (row.get("内容") or "").strip()
            if not content:
                continue
            rows.append(row)
        return rows
    finally:
        f.close()


def csv_to_html(csv_path: str, html_path: str = "") -> dict:
    if not os.path.isfile(csv_path):
        raise FileNotFoundError(csv_path)
    rows = _read_rows(csv_path)
    if not html_path:
        html_path = os.path.splitext(csv_path)[0] + ".html"
    os.makedirs(os.path.dirname(os.path.abspath(html_path)) or ".", exist_ok=True)
    title = ""
    names = []
    for row in rows:
        name = (row.get("会话名称") or row.get("会话ID") or "").strip()
        if name and name not in names:
            names.append(name)
    title = "、".join(names[:3]) or os.path.splitext(os.path.basename(csv_path))[0]
    if len(names) > 3:
        title += " 等"

    bubbles = []
    for row in rows:
        mine = _is_self(row.get("是否自己") or "")
        sender = html.escape((row.get("发送者") or row.get("发送者ID") or "").strip() or ("我" if mine else ""))
        time_ = html.escape((row.get("时间") or "").strip())
        kind = html.escape((row.get("消息类型") or "").strip())
        body = html.escape(row.get("内容") or "").replace("\n", "<br>")
        side = "right" if mine else "left"
        meta = " ".join(x for x in (sender, time_, f"[{kind}]" if kind else "") if x)
        bubbles.append(
            f'<div class="row {side}">'
            f'<div class="meta">{meta}</div>'
            f'<div class="bubble">{body}</div>'
            f"</div>"
        )

    page = (
        _PAGE
        .replace("__TITLE__", html.escape(title))
        .replace("__COUNT__", str(len(rows)))
        .replace("__BODY__", "\n".join(bubbles))
    )
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(page)
    return {"path": os.path.abspath(html_path), "count": len(rows)}


_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__TITLE__</title>
<style>
body { margin: 0; background: #ededed; font-family: "Microsoft YaHei", sans-serif; color: #111; }
.wrap { max-width: 720px; margin: 0 auto; min-height: 100vh; background: #f5f5f5; }
header { padding: 16px 20px; background: #ededed; border-bottom: 1px solid #ddd; position: sticky; top: 0; }
header h1 { font-size: 16px; font-weight: 600; margin: 0; }
header p { margin: 4px 0 0; font-size: 12px; color: #888; }
main { padding: 16px 20px 40px; }
.row { display: flex; flex-direction: column; margin: 12px 0; }
.row.left { align-items: flex-start; }
.row.right { align-items: flex-end; }
.meta { font-size: 12px; color: #888; margin-bottom: 4px; }
.bubble { max-width: 72%; padding: 10px 12px; border-radius: 8px; line-height: 1.5; word-break: break-word; white-space: pre-wrap; }
.left .bubble { background: #fff; }
.right .bubble { background: #95ec69; }
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>__TITLE__</h1>
  <p>共 __COUNT__ 条 · 由 CSV 生成</p>
</header>
<main>
__BODY__
</main>
</div>
</body>
</html>
"""
