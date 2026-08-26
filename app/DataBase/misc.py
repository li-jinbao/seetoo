import os.path
import sqlite3
import threading

lock = threading.Lock()
db_path = "./app/DataBase/Msg/Misc.db"
WX4_HEAD_DBS = [
    os.path.join("app", "DataBase", "wx4", "head_image", "head_image.db"),
    os.path.join("app", "DataBase", "wx4", "head_image.db"),
]


def singleton(cls):
    _instance = {}

    def inner():
        if cls not in _instance:
            _instance[cls] = cls()
        return _instance[cls]

    return inner


def _unwrap_image(blob):
    if not blob:
        return None
    if isinstance(blob, memoryview):
        blob = blob.tobytes()
    if not isinstance(blob, (bytes, bytearray)):
        return None
    data = bytes(blob)
    if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"GIF":
        return data
    for mag in (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF89a", b"GIF87a"):
        idx = data.find(mag)
        if idx >= 0:
            return data[idx:]
    return data


def _username_keys(userName: str):
    name = (userName or "").strip()
    if not name:
        return []
    keys = [name]
    if name.startswith("wxid_"):
        parts = name.split("_")
        if len(parts) >= 2:
            short = "_".join(parts[:2])
            if short not in keys:
                keys.append(short)
    return keys


def _query_head_image_db(path: str, userName: str):
    if not os.path.isfile(path):
        return None
    conn = sqlite3.connect(path)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        table = None
        for n in tables:
            if n.lower() in ("head_image", "headimage", "contactheadimg1"):
                table = n
                break
        if not table:
            return None
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info([{table}])")}
        user_col = next((c for c in ("username", "usrName", "user_name", "UserName") if c in cols), None)
        buf_col = next((c for c in ("image_buffer", "smallHeadBuf", "head_buf", "buf") if c in cols), None)
        if not user_col or not buf_col:
            return None
        for key in _username_keys(userName):
            row = conn.execute(
                f"SELECT [{buf_col}] FROM [{table}] WHERE [{user_col}]=? LIMIT 1",
                (key,),
            ).fetchone()
            if row and row[0]:
                return _unwrap_image(row[0])
            row = conn.execute(
                f"SELECT [{buf_col}] FROM [{table}] WHERE [{user_col}] LIKE ? LIMIT 1",
                (key + "%",),
            ).fetchone()
            if row and row[0]:
                return _unwrap_image(row[0])
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return None


def _download_head_url(userName: str):
    contact_db = os.path.join("app", "DataBase", "wx4", "contact", "contact.db")
    if not os.path.isfile(contact_db):
        contact_db = os.path.join("app", "DataBase", "wx4", "contact.db")
    if not os.path.isfile(contact_db):
        return None
    conn = sqlite3.connect(contact_db)
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(contact)")}
        user_col = next((c for c in ("username", "user_name", "UserName") if c in cols), None)
        url_col = next((c for c in ("small_head_url", "smallHeadImgUrl", "big_head_url") if c in cols), None)
        if not user_col or not url_col:
            return None
        url = None
        for key in _username_keys(userName):
            row = conn.execute(
                f"SELECT [{url_col}] FROM contact WHERE [{user_col}]=? LIMIT 1",
                (key,),
            ).fetchone()
            if row and row[0]:
                url = row[0]
                break
            row = conn.execute(
                f"SELECT [{url_col}] FROM contact WHERE [{user_col}] LIKE ? LIMIT 1",
                (key + "%",),
            ).fetchone()
            if row and row[0]:
                url = row[0]
                break
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    if not url or not str(url).startswith("http"):
        return None
    try:
        import urllib.request
        req = urllib.request.Request(str(url), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            return _unwrap_image(resp.read())
    except Exception:
        return None


@singleton
class Misc:
    def __init__(self):
        self.DB = None
        self.cursor = None
        self.open_flag = False
        self.init_database()

    def init_database(self):
        if not self.open_flag:
            if os.path.exists(db_path):
                self.DB = sqlite3.connect(db_path, check_same_thread=False)
                self.cursor = self.DB.cursor()
                self.open_flag = True
                if lock.locked():
                    lock.release()

    def get_avatar_buffer(self, userName):
        if not userName:
            return None
        self.init_database()
        if self.open_flag:
            sql = """
                select smallHeadBuf
                from ContactHeadImg1
                where usrName=?;
            """
            try:
                lock.acquire(True)
                for key in _username_keys(userName):
                    try:
                        self.cursor.execute(sql, [key])
                    except sqlite3.Error:
                        break
                    result = self.cursor.fetchone()
                    if result and result[0]:
                        return _unwrap_image(result[0])
            finally:
                if lock.locked():
                    lock.release()
        for path in WX4_HEAD_DBS:
            buf = _query_head_image_db(path, userName)
            if buf:
                return buf
        return _download_head_url(userName)

    def close(self):
        if self.open_flag:
            try:
                lock.acquire(True)
                self.open_flag = False
                self.DB.close()
            finally:
                if lock.locked():
                    lock.release()

    def __del__(self):
        self.close()


if __name__ == "__main__":
    Misc()
    print(Misc().get_avatar_buffer("wxid_al2oan01b6fn11"))
