import traceback

from PyQt5.QtCore import QThread, QUrl, Qt, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QAction, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton,
    QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from app.DataBase import hard_link_db, msg_db
from app.DataBase.output_pc import Output
from app.components.bubble_message import BubbleMessage, ChatWidget, Notice
from app.person import MePC
from app.ui.Icon import Icon
from app.ui.contact.export_dialog import ExportDialog
from app.util import get_abs_path
from app.util.emoji import get_emoji

HeaderStyle = """
QPushButton, QToolButton {
    background: transparent;
    border: none;
    padding: 6px 10px;
}
QPushButton:hover, QToolButton:hover {
    background: rgb(230, 235, 240);
    border-radius: 4px;
}
"""


class ChatInfo(QWidget):
    def __init__(self, contact, parent=None):
        super().__init__(parent)
        self.last_timestamp = 0
        self.last_str_time = ''
        self.last_pos = 0
        self.contact = contact
        self.outputThread = None
        self.report_thread = None
        self.init_ui()
        self.show_chats()

    def init_ui(self):
        self.label_reamrk = QLabel(self.contact.remark)
        font = self.label_reamrk.font()
        font.setPointSize(12)
        self.label_reamrk.setFont(font)

        self.btn_analysis = QPushButton("统计信息")
        self.btn_emotion = QPushButton("情感分析")
        self.btn_report = QPushButton("年度报告")
        self.btn_analysis.setIcon(Icon.Analysis_Icon)
        self.btn_emotion.setIcon(Icon.Emotion_Icon)
        self.btn_report.setIcon(Icon.Annual_Report_Icon)
        self.btn_analysis.setFlat(True)
        self.btn_emotion.setFlat(True)
        self.btn_report.setFlat(True)
        self.btn_analysis.clicked.connect(self.analysis)
        self.btn_emotion.clicked.connect(self.emotionale_Analysis)
        self.btn_report.clicked.connect(self.annual_report)

        self.toolButton_output = QToolButton()
        self.toolButton_output.setText("导出聊天记录")
        self.toolButton_output.setIcon(Icon.Output)
        self.toolButton_output.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toolButton_output.setPopupMode(QToolButton.MenuButtonPopup)
        self.toolButton_output.setAutoRaise(True)
        menu = QMenu(self)
        self.toCSVAct = QAction(Icon.ToCSV, "导出CSV（当前会话）", self)
        self.toHtmlAct = QAction(Icon.ToHTML, "导出HTML（当前会话）", self)
        self.toTxtAct = QAction(Icon.ToTXT, "导出TXT（当前会话）", self)
        self.toAllCsvAct = QAction(Icon.ToCSV, "导出CSV（全部会话）", self)
        self.toContactsAct = QAction(Icon.Output, "导出联系人", self)
        menu.addAction(self.toCSVAct)
        menu.addAction(self.toHtmlAct)
        menu.addAction(self.toTxtAct)
        menu.addSeparator()
        menu.addAction(self.toAllCsvAct)
        menu.addAction(self.toContactsAct)
        self.toolButton_output.setMenu(menu)
        self.toolButton_output.clicked.connect(self.toolButton_output.showMenu)
        self.toCSVAct.triggered.connect(self.output)
        self.toHtmlAct.triggered.connect(self.output)
        self.toTxtAct.triggered.connect(self.output)
        self.toAllCsvAct.triggered.connect(self.output)
        self.toContactsAct.triggered.connect(self.output)

        self.hBoxLayout = QHBoxLayout()
        self.hBoxLayout.setContentsMargins(8, 4, 8, 4)
        self.hBoxLayout.addWidget(self.label_reamrk)
        self.hBoxLayout.addStretch(1)
        self.hBoxLayout.addWidget(self.btn_analysis)
        self.hBoxLayout.addWidget(self.btn_emotion)
        self.hBoxLayout.addWidget(self.btn_report)
        self.hBoxLayout.addWidget(self.toolButton_output)

        header = QWidget()
        header.setStyleSheet(HeaderStyle)
        header.setLayout(self.hBoxLayout)
        header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

        self.vBoxLayout = QVBoxLayout()
        self.vBoxLayout.setSpacing(0)
        self.vBoxLayout.setContentsMargins(0, 0, 0, 0)
        self.vBoxLayout.addWidget(header)

        self.chat_window = ChatWidget()
        self.chat_window.scrollArea.verticalScrollBar().valueChanged.connect(self.verticalScrollBar)
        self.vBoxLayout.addWidget(self.chat_window)
        self.setLayout(self.vBoxLayout)

    def analysis(self):
        QMessageBox.information(self, "提示", "统计信息功能尚未接入")

    def emotionale_Analysis(self):
        QMessageBox.information(self, "提示", "情感分析功能尚未接入")

    def annual_report(self):
        self.contact.save_avatar()
        self.report_thread = ReportThread(self.contact)
        self.report_thread.okSignal.connect(lambda x: QDesktopServices.openUrl(QUrl("http://127.0.0.1:21314")))
        self.report_thread.start()
        QDesktopServices.openUrl(QUrl("http://127.0.0.1:21314"))

    def output(self):
        sender = self.sender()
        if sender == self.toCSVAct:
            dialog = ExportDialog(self.contact, title="选择导出的消息类型", file_type="csv", parent=self)
            dialog.exec_()
        elif sender == self.toHtmlAct:
            dialog = ExportDialog(self.contact, title="选择导出的消息类型", file_type="html", parent=self)
            dialog.exec_()
        elif sender == self.toTxtAct:
            dialog = ExportDialog(self.contact, title="选择导出的消息类型", file_type="txt", parent=self)
            dialog.exec_()
        elif sender == self.toAllCsvAct:
            self.outputThread = Output(None, type_=Output.CSV_ALL)
            self.outputThread.okSignal.connect(lambda x: QMessageBox.information(self, "提醒", "全部聊天记录导出成功"))
            self.outputThread.start()
        elif sender == self.toContactsAct:
            self.outputThread = Output(None, type_=Output.CONTACT_CSV)
            self.outputThread.okSignal.connect(lambda x: QMessageBox.information(self, "提醒", "联系人导出成功"))
            self.outputThread.start()

    def show_chats(self):
        self.show_chat_thread = ShowChatThread(self.contact)
        self.show_chat_thread.showSingal.connect(self.add_message)
        self.show_chat_thread.finishSingal.connect(self.show_finish)

    def show_finish(self, ok):
        self.setScrollBarPos()
        self.show_chat_thread.quit()

    def verticalScrollBar(self, pos):
        if pos > 0:
            return
        self.last_pos = self.chat_window.verticalScrollBar().maximum()
        self.update_history_messages()

    def update_history_messages(self):
        self.show_chat_thread.start()

    def setScrollBarPos(self):
        self.chat_window.update()
        self.chat_window.show()
        pos = self.chat_window.verticalScrollBar().maximum() - self.last_pos
        self.chat_window.set_scroll_bar_value(pos)

    def is_5_min(self, timestamp):
        if abs(timestamp - self.last_timestamp) > 300:
            self.last_timestamp = timestamp
            return True
        return False

    def add_message(self, message):
        try:
            type_ = message[2]
            str_content = message[7]
            str_time = message[8]
            is_send = message[4]
            avatar = MePC().avatar if is_send else self.contact.avatar
            timestamp = message[5]
            BytesExtra = message[10]
            if type_ == 1:
                if self.is_5_min(timestamp):
                    time_message = Notice(self.last_str_time)
                    self.last_str_time = str_time
                    self.chat_window.add_message_item(time_message, 0)
                bubble_message = BubbleMessage(
                    str_content,
                    avatar,
                    type_,
                    is_send
                )
                self.chat_window.add_message_item(bubble_message, 0)
            elif type_ == 3:
                if self.is_5_min(timestamp):
                    time_message = Notice(self.last_str_time)
                    self.last_str_time = str_time
                    self.chat_window.add_message_item(time_message, 0)
                image_path = hard_link_db.get_image(
                    content=str_content, bytesExtra=BytesExtra, thumb=False
                )
                abs_path = get_abs_path(image_path) if image_path else ""
                if not abs_path or abs_path.startswith(":/") or abs_path.endswith("404.png"):
                    bubble_message = BubbleMessage("[图片]", avatar, 1, is_send)
                else:
                    bubble_message = BubbleMessage(abs_path, avatar, type_, is_send)
                self.chat_window.add_message_item(bubble_message, 0)
            elif type_ == 47:
                return
                if self.is_5_min(timestamp):
                    time_message = Notice(self.last_str_time)
                    self.last_str_time = str_time
                    self.chat_window.add_message_item(time_message, 0)
                image_path = get_emoji(str_content, thumb=True)
                bubble_message = BubbleMessage(
                    image_path,
                    avatar,
                    3,
                    is_send
                )
                self.chat_window.add_message_item(bubble_message, 0)
            elif type_ == 10000:
                str_content = str_content.lstrip('<revokemsg>').rstrip('</revokemsg>')
                message = Notice(str_content)
                self.chat_window.add_message_item(message, 0)
        except Exception:
            print(message)
            traceback.print_exc()


class ShowChatThread(QThread):
    showSingal = pyqtSignal(tuple)
    finishSingal = pyqtSignal(int)
    msg_id = 0

    def __init__(self, contact):
        super().__init__()
        self.last_message_id = 9999999999
        self.wxid = contact.wxid

    def run(self) -> None:
        messages = msg_db.get_message_by_num(self.wxid, self.last_message_id)
        if messages:
            self.last_message_id = messages[-1][0]
        for message in messages:
            self.showSingal.emit(message)
        self.msg_id += 1
        self.finishSingal.emit(1)


class ReportThread(QThread):
    okSignal = pyqtSignal(bool)

    def __init__(self, contact):
        super().__init__()
        self.contact = contact

    def run(self):
        from app.web_ui import web
        web.contact = self.contact
        web.run(port="21314")
        self.okSignal.emit(True)
