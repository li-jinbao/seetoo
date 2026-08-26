from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .pc_decrypt import DecryptControl

Stylesheet = """
QPushButton{
    background-color: rgb(250,252,253);
}
QPushButton:hover {
    background-color: lightgray;
}
"""


class ToolWindow(QWidget):
    get_info_signal = pyqtSignal(str)
    decrypt_success_signal = pyqtSignal(bool)
    load_finish_signal = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(Stylesheet)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.decrypt_window = DecryptControl()
        self.decrypt_window.get_wxidSignal.connect(self.get_info_signal)
        self.decrypt_window.DecryptSignal.connect(self.decrypt_success_signal)
        layout.addWidget(self.decrypt_window)
        self.load_finish_signal.emit(True)
