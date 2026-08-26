# -*- coding: utf-8 -*-
"""
@File    : mainview.py
@Author  : Shuaikang Zhou
@Time    : 2022/12/13 15:07
@IDE     : Pycharm
@Version : Python3.10
@comment : 主窗口
"""
import json
import os.path

from PyQt5.QtCore import pyqtSignal, QSize
from PyQt5.QtGui import QPixmap, QIcon
from PyQt5.QtWidgets import QMainWindow, QLabel, QListWidgetItem, QMessageBox

from app import config
from app.DataBase import msg_db, misc_db, micro_msg_db, hard_link_db, close_db
from app.ui.Icon import Icon
from . import mainwindow
from .chat import ChatWindow
from .tool.tool_window import ToolWindow
from ..person import MePC

# 美化样式表
Stylesheet = """
QWidget{
    background: rgb(238,244,249);
}
/*去掉item虚线边框*/
QListWidget, QListView, QTreeWidget, QTreeView {
    outline: 0px;
}
QPushButton:menu-indicator {
}
QMenu::item:selected {
      color: black;
      background: rgb(230, 235, 240);
}
#frame_info {
    min-width: 80px;
    max-width: 80px;
}
#frame_info QListWidget {
    min-width: 80px;
    max-width: 80px;
    color: black;
    border: none;
}
#frame_info QListWidget::item {
    min-width: 80px;
    max-width: 80px;
    min-height: 60px;
    max-height: 60px;
}
QListWidget {
    color: black;
    border: none;
}
QListWidget::item {
    padding: 0px;
}
QListWidget::item:hover {
    background: rgb(230, 235, 240);
}
/*被选中时的背景颜色和左边框颜色*/
QListWidget::item:selected {
    background: rgb(230, 235, 240);
    border-left: 2px solid rgb(62, 62, 62);
    color: black;
    font-weight: bold;
}
/*鼠标悬停颜色*/
HistoryPanel::item:hover {
    background: rgb(52, 52, 52);
}
"""


class MainWinController(QMainWindow, mainwindow.Ui_MainWindow):
    exitSignal = pyqtSignal(bool)
    okSignal = pyqtSignal(bool)

    # username = ''
    def __init__(self, username, parent=None):
        super(MainWinController, self).__init__(parent)
        self.outputThread0 = None
        self.outputThread = None
        self.setupUi(self)
        # self.setWindowIcon(Icon.MainWindow_Icon)
        pixmap = QPixmap(Icon.logo_ico_path)
        icon = QIcon(pixmap)
        self.setWindowIcon(icon)
        self.setStyleSheet(Stylesheet)
        self.listWidget.clear()
        self.resize(QSize(800, 600))
        self.menuBar().hide()
        self.myavatar.setText("")
        self.myavatar.setScaledContents(True)
        self.myavatar.setPixmap(QPixmap(Icon.Default_avatar_path))
        self.load_flag = False
        self.load_data()
        self.load_num = 0
        self.label = QLabel(self)
        self.label.setGeometry((self.width() - 300) // 2, (self.height() - 100) // 2, 300, 100)
        self.label.setPixmap(QPixmap(':/icons/icons/loading.svg'))

    def load_data(self, flag=True):
        wxid = ""
        dic = {}
        if os.path.exists('./app/data/info.json'):
            with open('./app/data/info.json', 'r', encoding='utf-8') as f:
                dic = json.loads(f.read())
                wxid = dic.get('wxid') or ""
        if wxid:
            me = MePC()
            me.wxid = wxid
            me.name = dic.get('name')
            me.mobile = dic.get('mobile')
            me.wx_dir = dic.get('wx_dir')
            self.load_flag = True
            self.set_my_info(wxid)

    def init_ui(self):
        self.listWidget.setVisible(False)
        self.stackedWidget.setVisible(False)
        self.listWidget.currentRowChanged.connect(self.setCurrentIndex)
        QListWidgetItem(Icon.Tool_Icon, '工具', self.listWidget)
        QListWidgetItem(Icon.Chat_Icon, '聊天', self.listWidget)
        tool_window = ToolWindow()
        tool_window.get_info_signal.connect(self.set_my_info)
        tool_window.decrypt_success_signal.connect(self.decrypt_success)
        tool_window.load_finish_signal.connect(self.loading)
        self.stackedWidget.addWidget(tool_window)
        self.chat_window = ChatWindow()
        self.stackedWidget.addWidget(self.chat_window)
        self.statusbar.showMessage(f"{config.app_name}  ·  {config.author}    聊天窗口上划到顶部会加载更早的记录")
        self.chat_window.load_finish_signal.connect(self.loading)

    def setCurrentIndex(self, row):
        self.stackedWidget.setCurrentIndex(row)
        if row == 1:
            self.stackedWidget.currentWidget().show_chats()

    def setWindow(self, window):
        try:
            window.load_finish_signal.connect(self.loading)
        except:
            pass
        self.stackedWidget.addWidget(window)

    def set_my_info(self, wxid):
        if not wxid:
            return
        me = MePC()
        me.wxid = wxid
        self.myavatar.setText("")
        self.myavatar.setScaledContents(True)
        img_bytes = None
        try:
            misc_db.init_database()
            img_bytes = misc_db.get_avatar_buffer(wxid)
        except Exception:
            img_bytes = None
        if not img_bytes:
            self.myavatar.setPixmap(QPixmap(Icon.Default_avatar_path))
            return
        self.avatar = QPixmap()
        if img_bytes[:8] == b'\x89PNG\r\n\x1a\n':
            self.avatar.loadFromData(img_bytes, format='PNG')
        else:
            self.avatar.loadFromData(img_bytes)
        if self.avatar.isNull():
            self.myavatar.setPixmap(QPixmap(Icon.Default_avatar_path))
            return
        me.set_avatar(img_bytes)
        self.myavatar.setPixmap(self.avatar)

    def stop_loading(self, a0):
        self.label.setVisible(False)

    def loading(self, a0):
        self.load_num += 1
        if self.load_num == 1:
            self.label.clear()
            self.label.hide()
            self.okSignal.emit(True)
            self.listWidget.setVisible(True)
            self.stackedWidget.setVisible(True)
            if self.load_flag:
                self.listWidget.setCurrentRow(1)
                self.stackedWidget.setCurrentIndex(1)
            else:
                self.listWidget.setCurrentRow(0)
                self.stackedWidget.setCurrentIndex(0)

    def decrypt_success(self):
        QMessageBox.about(self, "解密成功", "请重新启动")
        self.close()

    def closeEvent(self, event):
        reply = QMessageBox.question(self, '确认退出', '确定要退出吗？',
                                     QMessageBox.Yes | QMessageBox.No,
                                     QMessageBox.No)

        if reply == QMessageBox.Yes:
            close_db()
            event.accept()
        else:
            event.ignore()

    def close(self) -> bool:
        close_db()
        super().close()
        self.exitSignal.emit(True)
