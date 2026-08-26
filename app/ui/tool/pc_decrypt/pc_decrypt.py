import json
import os.path
import traceback

from PyQt5.QtCore import pyqtSignal, QThread, Qt
from PyQt5.QtWidgets import (
    QWidget, QMessageBox, QFileDialog, QTextBrowser,
    QHBoxLayout, QVBoxLayout, QFrame, QSizePolicy, QLabel,
)

from app.DataBase import msg_db, misc_db, close_db
from app.log import logger
from app.util import path
from . import decryptUi
from ...Icon import Icon

GUIDE_HTML = """
<p style="margin:0 0 6px 0;"><b>操作步骤</b></p>
<ol style="margin:0 0 8px 18px; padding:0;">
<li>电脑微信已登录，并用<b>管理员身份</b>运行本程序。</li>
<li>点「获取信息」：从正在运行的微信进程读取密钥。成功后「密钥」一行会显示已匹配的库数量，而不是 None。
微信 4.1.x 可能需要 1～2 分钟。</li>
<li>点「设置微信路径」：选中账号目录（4.x 里面应有 db_storage）。常见位置：<br>
· %USERPROFILE%\\Documents\\xwechat_files\\wxid_xxx<br>
· 旧版 3.x：文档\\WeChat Files\\wxid_xxx（目录内有 Msg）</li>
<li>点「开始解密」。完成后到左侧「聊天」查看；要 CSV 时在聊天页右上角「导出聊天记录」。</li>
</ol>
<p style="margin:0;">密钥一直失败：确认管理员运行、微信已打开过聊天列表；仍不行则退出微信再登录，登录后立刻点「获取信息」。</p>
"""


class DecryptControl(QWidget, decryptUi.Ui_Dialog):
    DecryptSignal = pyqtSignal(bool)
    get_wxidSignal = pyqtSignal(str)

    def __init__(self, parent=None):
        super(DecryptControl, self).__init__(parent)
        self.setupUi(self)
        self.btn_start.clicked.connect(self.decrypt)
        self.btn_getinfo.clicked.connect(self.get_info)
        self.btn_db_dir.clicked.connect(self.select_db_dir)
        self.lineEdit.returnPressed.connect(self.set_wxid)
        self.lineEdit.textChanged.connect(self.set_wxid_)
        self.btn_getinfo.setIcon(Icon.Get_info_Icon)
        self.btn_db_dir.setIcon(Icon.Folder_Icon)
        self.btn_start.setIcon(Icon.Start_Icon)
        self.checkBox.hide()
        self.checkBox_2.hide()
        self._setup_layout()
        self.info = {}
        self.ready = False
        self.wx_dir = None
        self.account = None
        self.busy = False
        self._refresh_status()

    def _setup_layout(self):
        self.label_9.hide()
        self.progressBar.hide()
        self.guide = QTextBrowser(self)
        self.guide.setReadOnly(True)
        self.guide.setOpenExternalLinks(False)
        self.guide.setMinimumHeight(180)
        self.guide.setMaximumHeight(260)
        self.guide.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.guide.setStyleSheet(
            "QTextBrowser { background: #fafbfc; border: 1px solid #d0d7de; border-radius: 6px; padding: 8px; }"
        )
        self.guide.setHtml(GUIDE_HTML)
        self.verticalLayout.insertWidget(self.verticalLayout.indexOf(self.label_9), self.guide)

        for layout, widget in (
            (self.gridLayout_2, self.btn_getinfo),
            (self.gridLayout_2, self.btn_db_dir),
            (self.gridLayout_2, self.checkBox),
            (self.gridLayout_2, self.checkBox_2),
            (self.horizontalLayout_2, self.btn_start),
            (self.horizontalLayout_2, self.label_tip),
            (self.horizontalLayout, self.label_ready),
        ):
            layout.removeWidget(widget)

        self._take_layout(self.horizontalLayout_2)
        self._take_layout(self.horizontalLayout)
        for i in range(self.verticalLayout_2.count() - 1, -1, -1):
            item = self.verticalLayout_2.itemAt(i)
            if item and item.spacerItem():
                self.verticalLayout_2.takeAt(i)

        self.btn_getinfo.setText("1. 获取信息")
        self.btn_db_dir.setText("2. 设置微信路径")
        self.btn_start.setText("3. 开始解密")
        self.btn_start.setMaximumWidth(16777215)
        for btn in (self.btn_getinfo, self.btn_db_dir, self.btn_start):
            btn.setMinimumHeight(42)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        steps = QHBoxLayout()
        steps.setSpacing(12)
        steps.addWidget(self.btn_getinfo)
        steps.addWidget(self.btn_db_dir)
        steps.addWidget(self.btn_start)
        self.verticalLayout.insertLayout(self.verticalLayout.indexOf(self.guide) + 1, steps)

        self.label_ready.setWordWrap(True)
        self.label_ready.setObjectName("label_ready")
        self.label_tip.setWordWrap(True)
        self.label_tip.setObjectName("label_tip")
        self.label_tip.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.label_tip.setProperty("kind", "idle")

        status = QFrame(self)
        status.setObjectName("statusBar")
        box = QVBoxLayout(status)
        box.setContentsMargins(10, 8, 10, 8)
        box.setSpacing(6)
        head = QLabel("运行状态", status)
        head.setObjectName("statusTitle")
        box.addWidget(head)
        box.addWidget(self.label_ready)
        box.addWidget(self.label_tip)
        self.verticalLayout.addStretch(1)
        self.verticalLayout.addWidget(status)

        self.setStyleSheet(self.styleSheet() + """
QPushButton#btn_getinfo {
    background: #eef4f9;
    border: 1px solid #c5d4e3;
    border-radius: 6px;
    color: #1f3a56;
    font-weight: 600;
    padding: 6px 12px;
}
QPushButton#btn_getinfo:hover { background: #dce8f2; }
QPushButton#btn_db_dir {
    background: #eef6ee;
    border: 1px solid #c3d6c4;
    border-radius: 6px;
    color: #24532a;
    font-weight: 600;
    padding: 6px 12px;
}
QPushButton#btn_db_dir:hover { background: #dcefdc; }
QPushButton#btn_start {
    background: #2b6cb0;
    border: 1px solid #2b6cb0;
    border-radius: 6px;
    color: #ffffff;
    font-weight: 600;
    padding: 6px 12px;
}
QPushButton#btn_start:hover { background: #245ea0; }
QPushButton:disabled { color: #8b949e; background: #f0f2f4; border-color: #d0d7de; }
QFrame#statusBar {
    background: #f6f8fa;
    border: 1px solid #d0d7de;
    border-radius: 6px;
}
QLabel#statusTitle {
    color: #57606a;
    font-size: 12px;
    font-weight: 600;
}
QLabel#label_ready {
    color: #24292f;
    font-size: 13px;
}
QLabel#label_tip {
    border-radius: 4px;
    padding: 6px 8px;
    min-height: 22px;
}
QLabel#label_tip[kind="idle"] { color: #57606a; background: #eaeef2; }
QLabel#label_tip[kind="info"] { color: #0969da; background: #ddf4ff; }
QLabel#label_tip[kind="ok"] { color: #1a7f37; background: #dafbe1; }
QLabel#label_tip[kind="warn"] { color: #9a6700; background: #fff8c5; }
""")

    def _take_layout(self, layout):
        for i in range(self.verticalLayout.count()):
            item = self.verticalLayout.itemAt(i)
            if item and item.layout() is layout:
                self.verticalLayout.takeAt(i)
                return

    def _has_decrypted_db(self) -> bool:
        return os.path.isfile(os.path.join("app", "DataBase", "Msg", "MSG.db")) or os.path.isdir(
            os.path.join("app", "DataBase", "wx4")
        )

    def _has_key(self) -> bool:
        acc = self.account
        return bool(acc and (acc.key or acc.keys))

    def _set_busy(self, on: bool):
        self.busy = on
        self.btn_getinfo.setEnabled(not on)
        self.btn_db_dir.setEnabled(not on)
        self.btn_start.setEnabled(not on)

    def _set_tip(self, text: str, kind: str = "idle"):
        idle = "按上方 1 → 2 → 3 操作，进度会显示在这里。"
        self.label_tip.setText(text or idle)
        self.label_tip.setProperty("kind", kind)
        self.label_tip.style().unpolish(self.label_tip)
        self.label_tip.style().polish(self.label_tip)

    def _refresh_status(self, detail: str = "", kind: str = ""):
        decrypted = self._has_decrypted_db()
        has_key = self._has_key()
        has_path = bool(self.wx_dir and os.path.isdir(self.wx_dir))
        self.ready = has_key and has_path
        key_txt = "已获取" if has_key else "缺少"
        path_txt = "已设置" if has_path else "未设置"
        db_txt = "已解密" if decrypted else "未解密"
        summary = f"密钥{key_txt}  ·  路径{path_txt}  ·  数据库{db_txt}"
        if has_key and has_path:
            self.label_ready.setText(summary + "  ·  就绪，可以开始解密")
        elif decrypted and not has_key:
            self.label_ready.setText(summary + "  ·  可直接打开「聊天」")
        else:
            self.label_ready.setText(summary)
        if kind:
            tip_kind = kind
        elif self.busy:
            tip_kind = "info"
        elif detail and ("失败" in detail or "未读" in detail):
            tip_kind = "warn"
        elif detail and ("已获取" in detail or "已设置" in detail or "完成" in detail):
            tip_kind = "ok"
        elif decrypted and not has_key:
            tip_kind = "ok"
        else:
            tip_kind = "idle"
        if detail:
            self._set_tip(detail, tip_kind)
        elif decrypted and not has_key:
            self._set_tip("本地已有解密结果。若聊天能打开，不必重复解密。", "ok")
        elif self.busy:
            pass
        else:
            self._set_tip("", "idle")

    def get_info(self):
        try:
            from app.decrypt.detect import pick_default
            acc = pick_default()
            if acc is None or not acc.pid:
                QMessageBox.critical(self, "错误", "请先登录 PC 微信（支持 3.x WeChat.exe / 4.x Weixin.exe）")
                return
            self.account = acc
            self._apply_account(acc)
            self._set_busy(True)
            self.label_ready.setText("正在读取密钥…")
            self._set_tip("正在扫描微信进程内存，4.1.x 可能需要一两分钟，请勿重复点击", "info")
            self.thread_info = GetInfoThread(acc)
            self.thread_info.progressSignal.connect(self._on_info_progress)
            self.thread_info.okSignal.connect(self._on_keys_done)
            self.thread_info.errorSignal.connect(self._on_keys_error)
            self.thread_info.start()
        except Exception as e:
            self._set_busy(False)
            QMessageBox.critical(self, "未知错误", str(e))
            logger.error(traceback.format_exc())

    def _on_info_progress(self, msg: str):
        self._set_tip(msg, "info")

    def _apply_account(self, acc):
        self.info = {
            "pid": acc.pid,
            "version": acc.version or acc.edition,
            "wxid": acc.wxid,
            "name": acc.name or acc.edition,
            "mobile": acc.mobile,
            "key": acc.key or ("已匹配%d个库" % len(acc.keys) if acc.keys else "None"),
            "filePath": acc.root,
            "edition": acc.edition,
            "keys": acc.keys,
        }
        self.label_key.setText(str(self.info["key"]))
        self.lineEdit.setText(acc.wxid or "")
        self.label_name.setText(acc.name or acc.edition)
        self.label_phone.setText(acc.mobile or "")
        self.label_pid.setText(str(acc.pid))
        self.label_version.setText(acc.version or acc.edition)
        if acc.wxid:
            self.get_wxidSignal.emit(acc.wxid)

    def _on_keys_done(self):
        self._set_busy(False)
        acc = self.account
        self._apply_account(acc)
        if self._has_key():
            hint = "密钥已获取。请点击「设置微信路径」选择账号目录。"
            if acc and acc.root:
                hint += f" 检测到：{acc.root}"
            self._refresh_status(hint, "ok")
            return
        self._refresh_status("未读到密钥", "warn")
        QMessageBox.warning(
            self, "提示",
            "没有读到数据库密钥。\n\n"
            "请确认：1) 本程序以管理员运行  2) 微信已登录并打开过聊天列表\n"
            "若仍失败，退出微信再登录，登录后立刻点「获取信息」。",
        )

    def _on_keys_error(self, msg):
        self._set_busy(False)
        self._refresh_status("读取密钥失败", "warn")
        QMessageBox.critical(self, "读取密钥失败", msg)

    def set_wxid_(self):
        self.info['wxid'] = self.lineEdit.text()

    def set_wxid(self):
        self.info['wxid'] = self.lineEdit.text()
        QMessageBox.information(self, "ok", f"wxid修改成功{self.info['wxid']}")

    def select_db_dir(self):
        start = (self.account.root if self.account and self.account.root else None) or path.wx_path()
        directory = QFileDialog.getExistingDirectory(
            self, "选取微信账号目录（4.x 含 db_storage，3.x 含 Msg）",
            start,
        )
        if not directory:
            return
        db_dir = os.path.join(directory, "db_storage")
        if not os.path.isdir(db_dir):
            db_dir = os.path.join(directory, "Msg")
        if not os.path.exists(db_dir):
            QMessageBox.critical(
                self, "错误",
                "文件夹选择错误。\n4.x 请选含 db_storage 的账号目录\n3.x 请选含 Msg 的 wxid 目录",
            )
            return
        self.label_db_dir.setText(directory)
        self.wx_dir = directory
        if self.account:
            self.account.root = directory
            self.account.db_dir = db_dir
        self._refresh_status("路径已设置" + ("，可以开始解密" if self._has_key() else "。还需要先点「获取信息」拿到密钥"))

    def decrypt(self):
        if not self._has_key():
            QMessageBox.critical(self, "错误", "还没有密钥，请先点「获取信息」")
            return
        if not self.wx_dir:
            QMessageBox.critical(self, "错误", "还没有数据路径，请先点「设置微信路径」")
            return
        if self.lineEdit.text() == "None":
            QMessageBox.critical(self, "错误", "请填入 wxid")
            return
        acc = self.account
        if acc is None:
            QMessageBox.critical(self, "错误", "请先点击「获取信息」")
            return
        if self.lineEdit.text():
            acc.wxid = self.lineEdit.text()
        close_db()
        self._set_busy(True)
        self.label_ready.setText("正在解密…")
        self._set_tip("正在解密数据库，请稍候", "info")
        self.thread2 = DecryptThread(acc)
        self.thread2.statusSignal.connect(self._on_info_progress)
        self.thread2.okSignal.connect(self.btnExitClicked)
        self.thread2.errorSignal.connect(self._on_decrypt_error)
        self.thread2.start()

    def _on_decrypt_error(self, msg):
        self._set_busy(False)
        self._refresh_status("解密失败", "warn")
        QMessageBox.critical(self, "错误", msg if isinstance(msg, str) else "解密失败")

    def btnExitClicked(self):
        self._set_busy(False)
        self.label_ready.setText("解密完成")
        self._set_tip("数据库已写入本地，请到左侧「聊天」查看。程序即将提示重启。", "ok")
        dic = {
            'wxid': self.info.get('wxid'),
            'wx_dir': self.wx_dir,
            'name': self.info.get('name'),
            'mobile': self.info.get('mobile'),
            'edition': self.info.get('edition'),
        }
        try:
            os.makedirs('./app/data', exist_ok=True)
            with open('./app/data/info.json', 'w', encoding='utf-8') as f:
                f.write(json.dumps(dic, ensure_ascii=False))
        except Exception:
            with open('./info.json', 'w', encoding='utf-8') as f:
                f.write(json.dumps(dic, ensure_ascii=False))
        self.DecryptSignal.emit(True)


class GetInfoThread(QThread):
    okSignal = pyqtSignal()
    errorSignal = pyqtSignal(str)
    progressSignal = pyqtSignal(str)

    def __init__(self, account):
        super().__init__()
        self.account = account

    def run(self):
        from app.decrypt.wx_keys import fill_keys
        try:
            fill_keys(self.account, progress=self.progressSignal.emit)
            self.okSignal.emit()
        except Exception as e:
            logger.error(traceback.format_exc())
            self.errorSignal.emit(str(e))


class DecryptThread(QThread):
    statusSignal = pyqtSignal(str)
    okSignal = pyqtSignal(str)
    errorSignal = pyqtSignal(str)

    def __init__(self, account):
        super(DecryptThread, self).__init__()
        self.account = account

    def run(self):
        from app.export.pipeline import decrypt_account
        misc_db.close()
        msg_db.close()
        try:
            decrypt_account(self.account, progress=self.statusSignal.emit)
        except Exception as e:
            self.errorSignal.emit(str(e))
            return
        self.okSignal.emit("ok")
