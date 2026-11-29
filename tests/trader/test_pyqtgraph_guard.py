"""pyqtgraph 在控件还没初始化完时就会被 Qt 回调。"""

from PySide6 import QtCore

from vnpy.trader.ui.qt import install_pyqtgraph_lifecycle_guards


class _HalfInit:
    """没有 pyqtgraph 私有属性的半成品。"""


def test_guards_survive_half_initialized_items() -> None:
    install_pyqtgraph_lifecycle_guards()
    from pyqtgraph.graphicsItems.GraphicsWidget import GraphicsWidget
    from pyqtgraph.graphicsItems.LabelItem import LabelItem
    from pyqtgraph.graphicsItems.PlotCurveItem import PlotCurveItem

    item = _HalfInit()
    hint = QtCore.Qt.SizeHint.PreferredSize
    size = LabelItem.sizeHint(item, hint, QtCore.QSizeF())
    assert size.width() == 0
    assert size.height() == 0
    assert GraphicsWidget.boundingRect(item).isNull()
    assert PlotCurveItem.boundingRect(item).isNull()


def test_label_size_hint_still_uses_real_cache() -> None:
    install_pyqtgraph_lifecycle_guards()
    from pyqtgraph.graphicsItems.LabelItem import LabelItem

    class _Ready:
        _sizeHint = {
            QtCore.Qt.SizeHint.PreferredSize: (12.0, 8.0),
        }

    size = LabelItem.sizeHint(
        _Ready(),
        QtCore.Qt.SizeHint.PreferredSize,
        QtCore.QSizeF(),
    )
    assert size.width() == 12
    assert size.height() == 8


def test_curve_bounds_returns_cached_rect() -> None:
    install_pyqtgraph_lifecycle_guards()
    from pyqtgraph.graphicsItems.PlotCurveItem import PlotCurveItem

    class _Ready:
        _boundingRect = QtCore.QRectF(1, 2, 3, 4)

    rect = PlotCurveItem.boundingRect(_Ready())
    assert rect.x() == 1
    assert rect.width() == 3
