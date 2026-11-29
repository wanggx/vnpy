import atexit
import ctypes
import os
import platform
import sys
import traceback
import webbrowser
import types
import threading

import qdarkstyle  # type: ignore
from PySide6 import QtGui, QtWidgets, QtCore
from loguru import logger

from ..setting import SETTINGS
from ..utility import get_icon_path
from ..locale import _


Qt = QtCore.Qt

_MUTEX_HANDLE: int | None = None
_ERROR_ALREADY_EXISTS = 183
# 与 launch_trader.pyw 共用：启动器已拿锁时置位，避免同进程二次 CreateMutex 误判。
_INSTANCE_LOCK_ENV = "VNPY_TRADER_INSTANCE_LOCK"
_MUTEX_NAME = "Local\\VeighNaTrader_launch_trader"


def ensure_single_instance(app_name: str = "VeighNa Trader") -> None:
    """Windows 命名互斥锁：已有实例则激活窗口并退出，禁止再起一个。"""
    global _MUTEX_HANDLE

    if "Windows" not in platform.uname():
        return

    # 本进程已持锁（create_qapp 重复调用，或 launch_trader 已拿锁并设置环境变量）
    if _MUTEX_HANDLE is not None or os.environ.get(_INSTANCE_LOCK_ENV) == "1":
        logger.info(
            "single-instance already held in this process, skip re-check"
        )
        return

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
    if not handle:
        logger.warning(
            "single-instance CreateMutex failed: {}",
            kernel32.GetLastError(),
        )
        return

    if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
        activated = _activate_existing_window()
        kernel32.CloseHandle(handle)
        if activated:
            # 已切到前台，静默退出（不弹系统风提示）
            logger.info("another instance active, switched to existing window")
        else:
            qapp = QtWidgets.QApplication.instance()
            if qapp is not None:
                qapp.setStyleSheet(qdarkstyle.load_stylesheet(qt_api="pyside6"))
            QtWidgets.QMessageBox.warning(
                None,
                app_name,
                _(
                    "检测到交易端已在运行，但找不到主窗口。\n"
                    "请在任务管理器结束 launch_trader / pythonw 后再启动。"
                ),
            )
        sys.exit(0)

    _MUTEX_HANDLE = handle
    os.environ[_INSTANCE_LOCK_ENV] = "1"

    def _release() -> None:
        if _MUTEX_HANDLE:
            kernel32.CloseHandle(_MUTEX_HANDLE)

    atexit.register(_release)
    logger.info(
        "single-instance mutex acquired, app={}, pid={}",
        app_name,
        kernel32.GetCurrentProcessId(),
    )


def _activate_existing_window() -> bool:
    """把标题含 VeighNa Trader 的窗口拉到前台。"""
    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def enum_proc(hwnd, _lparam):  # noqa: ANN001
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if "VeighNa Trader" in (buf.value or ""):
            found.append(int(hwnd))
            return False
        return True

    user32.EnumWindows(enum_proc, 0)
    if not found:
        return False

    hwnd = found[0]
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    return True


def create_qapp(
    app_name: str = "VeighNa Trader",
    single_instance: bool = True,
) -> QtWidgets.QApplication:
    """
    Create Qt Application.

    ``single_instance=True``（默认）时 Windows 下只允许一个交易端进程；
    需要并行开多个时传 ``single_instance=False``。
    """
    qapp = QtWidgets.QApplication.instance()
    if qapp is None:
        qapp = QtWidgets.QApplication(sys.argv)

    # 先套深色样式，再做单实例检查，保证告警框与主界面一致。
    qapp.setStyleSheet(qdarkstyle.load_stylesheet(qt_api="pyside6"))

    # 重复启动时退出，避免再占管道 / DuckDB。
    if single_instance:
        ensure_single_instance(app_name)

    # Set up font
    font: QtGui.QFont = QtGui.QFont(SETTINGS["font.family"], SETTINGS["font.size"])
    qapp.setFont(font)

    # Set up icon
    icon: QtGui.QIcon = QtGui.QIcon(get_icon_path(__file__, "vnpy.ico"))
    qapp.setWindowIcon(icon)

    # Set up windows process ID
    if "Windows" in platform.uname():
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            app_name
        )

    # Exception Handling
    exception_widget: ExceptionWidget = ExceptionWidget()

    def excepthook(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_traceback: types.TracebackType | None
    ) -> None:
        """Show exception detail with QMessageBox."""
        logger.opt(exception=(exc_type, exc_value, exc_traceback)).critical("Main thread exception")
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

        msg: str = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        exception_widget.signal.emit(msg)

    sys.excepthook = excepthook

    def threading_excepthook(args: threading.ExceptHookArgs) -> None:
        """Show exception detail from background threads with QMessageBox."""
        if args.exc_value and args.exc_traceback:
            logger.opt(exception=(args.exc_type, args.exc_value, args.exc_traceback)).critical("Background thread exception")
            sys.__excepthook__(args.exc_type, args.exc_value, args.exc_traceback)

        msg: str = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        exception_widget.signal.emit(msg)

    threading.excepthook = threading_excepthook

    return qapp


class ExceptionWidget(QtWidgets.QWidget):
    """"""
    signal: QtCore.Signal = QtCore.Signal(str)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        """"""
        super().__init__(parent)

        self.init_ui()
        self.signal.connect(self.show_exception)

    def init_ui(self) -> None:
        """"""
        self.setWindowTitle(_("触发异常"))
        self.setFixedSize(600, 600)

        self.msg_edit: QtWidgets.QTextEdit = QtWidgets.QTextEdit()
        self.msg_edit.setReadOnly(True)
        self.msg_edit.setStyleSheet(
            "QTextEdit { background-color: #19232d; color: #e6e6e6; }"
        )

        copy_button: QtWidgets.QPushButton = QtWidgets.QPushButton(_("复制"))
        copy_button.clicked.connect(self._copy_text)

        community_button: QtWidgets.QPushButton = QtWidgets.QPushButton(_("求助"))
        community_button.clicked.connect(self._open_community)

        close_button: QtWidgets.QPushButton = QtWidgets.QPushButton(_("关闭"))
        close_button.clicked.connect(self.close)

        hbox: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        hbox.addWidget(copy_button)
        hbox.addWidget(community_button)
        hbox.addWidget(close_button)

        vbox: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout()
        vbox.addWidget(self.msg_edit)
        vbox.addLayout(hbox)

        self.setLayout(vbox)

    def show_exception(self, msg: str) -> None:
        """"""
        self.msg_edit.setText(msg)
        self.show()

    def _copy_text(self) -> None:
        """"""
        self.msg_edit.selectAll()
        self.msg_edit.copy()

    def _open_community(self) -> None:
        """"""
        webbrowser.open("https://www.vnpy.com/forum/forum/2-ti-wen-qiu-zhu")
