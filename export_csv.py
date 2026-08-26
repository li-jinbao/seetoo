# -*- coding: utf-8 -*-
"""Export WeChat chat history to CSV.

Usage:
  python export_csv.py
  python export_csv.py --export-only
  python export_csv.py --contact 张三
  python export_csv.py --out data/聊天记录
"""
import argparse
import sys
import traceback

from app.export.pipeline import EXPORT_DIR, run


def main():
    parser = argparse.ArgumentParser(description="导出微信聊天记录为 CSV")
    parser.add_argument("--out", default=EXPORT_DIR, help="CSV 输出目录")
    parser.add_argument("--contact", default="", help="只导出某个会话（wxid / 群id）")
    parser.add_argument("--export-only", action="store_true", help="跳过解密，仅从已解密数据库导出")
    args = parser.parse_args()
    try:
        result = run(
            out_dir=args.out,
            username=args.contact or None,
            decrypt=not args.export_only,
        )
    except Exception as e:
        print(f"失败: {e}")
        traceback.print_exc()
        return 1
    export = result.get("export") or {}
    print(f"完成。消息 {export.get('count', 0)} 条")
    print(f"文件: {export.get('path')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
