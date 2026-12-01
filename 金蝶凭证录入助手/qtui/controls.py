# -*- coding: utf-8 -*-
"""自绘小控件：开关、步进器、行操作按钮。

全部继承 Qt 原生控件，因此 hover / pressed / focus / disabled 四态
由 QSS 自动处理，不再像 tkinter 那样逐帧自己画。
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QPushButton, QWidget


class Switch(QAbstractButton):
    """胶囊开关 + 文字状态："小写" / "原样"。"""

    toggled_state = Signal(bool)

    def __init__(self, checked: bool = False, scale: float = 1.0, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self._scale = scale
        self.clicked.connect(lambda: self.toggled_state.emit(self.isChecked()))
        self.setToolTip("切换：录入前是否把这一列转成小写")

    def sizeHint(self) -> QSize:
        s = self._scale
        return QSize(round(84 * s), round(24 * s))

    def set_scale(self, s: float) -> None:
        self._scale = s
        self.updateGeometry()
        self.update()

    def paintEvent(self, _ev) -> None:
        # 用 QStyleOption 让 Qt 帮我们处理 hover/pressed/disabled 状态
        from PySide6.QtGui import QColor, QPainter
        from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionButton

        opt = QStyleOptionButton()
        opt.initFrom(self)
        opt.state |= QStyle.State_On if self.isChecked() else QStyle.State_Off
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self._scale
        h = round(16 * s)
        w = round(30 * s)
        r = h / 2
        y = (self.height() - h) / 2
        pal = QApplication.palette()
        on = self.isChecked()
        color = pal.highlight().color() if on else QColor("#bfbfbf")
        if not self.isEnabled():
            color = QColor("#808080")
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(0, y, w, h, r, r)
        knob = QColor("#ffffff")
        p.setBrush(knob)
        x = w - h if on else 0
        p.drawEllipse(x + y / 6, y + 1.5 * s, h - 3 * s, h - 3 * s)

        p.setPen(pal.text().color() if on else QColor("#8c8c8c"))
        from PySide6.QtGui import QFont
        f = QFont(self.font())          # ★ painter 默认字体不含中文字形
        f.setFamily("Microsoft YaHei UI")
        f.setPointSizeF(max(8, 9 * s))
        p.setFont(f)
        p.drawText(round(w + 8 * s), 0, self.width() - round(w + 8 * s),
                   self.height(), Qt.AlignVCenter,
                   "小写" if on else "原样")
        p.end()


class Stepper(QWidget):
    """次数步进器：− × N +，滚轮不再改数值（按她早前的要求删掉了）。"""

    valueChanged = Signal(int)

    def __init__(self, value: int = 1, lo: int = 1, hi: int = 10,
                 scale: float = 1.0, parent=None):
        super().__init__(parent)
        self.lo, self.hi = lo, hi
        self._value = value
        self._scale = scale
        self.minus = QPushButton("-")
        self.plus = QPushButton("+")
        self.minus.setObjectName("StepBtn")
        self.plus.setObjectName("StepBtn")
        for b in (self.minus, self.plus):
            f = b.font()
            f.setFamily("Microsoft YaHei UI")   # 同上：别让默认族抢走字形
            f.setPointSizeF(max(9, 11 * scale))
            b.setFont(f)
        self.label = QLabel(f"× {value}")
        self.label.setAlignment(Qt.AlignCenter)
        for b in (self.minus, self.plus):
            b.setFixedWidth(round(22 * scale))
            b.setCursor(Qt.PointingHandCursor)
        self.minus.clicked.connect(lambda: self.set_value(self._value - 1))
        self.plus.clicked.connect(lambda: self.set_value(self._value + 1))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(self.minus)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.plus)

    def value(self) -> int:
        return self._value

    def set_value(self, v: int) -> None:
        v = max(self.lo, min(self.hi, int(v)))
        if v != self._value:
            self._value = v
            self.label.setText(f"× {v}")
            self.valueChanged.emit(v)

    def set_scale(self, s: float) -> None:
        self._scale = s
        self.minus.setFixedWidth(round(22 * s))
        self.plus.setFixedWidth(round(22 * s))

    def sizeHint(self) -> QSize:
        s = self._scale
        return QSize(round(72 * s), round(26 * s))


class RowButtons(QWidget):
    """行尾「上移 / 下移 / 删除」—— 真按钮，命中区由 Qt 保证。"""

    moveUp = Signal()
    moveDown = Signal()
    remove = Signal()

    def __init__(self, scale: float = 1.0, parent=None):
        super().__init__(parent)
        self._scale = scale
        # 写全三个字，别用 ▲▼✕ —— 小尺寸下符号糊成一个点，也说不清是干嘛的
        self.up = QPushButton("上移")
        self.down = QPushButton("下移")
        self.delete = QPushButton("删除")
        self.up.setObjectName("StepBtn")
        self.down.setObjectName("StepBtn")
        self.delete.setObjectName("DeleteBtn")
        for b in (self.up, self.down, self.delete):
            b.setFixedWidth(round(46 * scale))
            b.setCursor(Qt.PointingHandCursor)
            f = b.font()
            # ★ 必须显式设族：Qt 默认族的字体不含中文字形，
            #   与 QSS 的 YaHei 打架时会叠字/彩边（Switch 踩过同一个坑）
            f.setFamily("Microsoft YaHei UI")
            f.setPointSizeF(max(9, 11 * scale))
            b.setFont(f)
        self.up.clicked.connect(self.moveUp.emit)
        self.down.clicked.connect(self.moveDown.emit)
        self.delete.clicked.connect(self.remove.emit)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(self.up)
        lay.addWidget(self.down)
        lay.addWidget(self.delete)

    def set_scale(self, s: float) -> None:
        self._scale = s
        for b in (self.up, self.down, self.delete):
            b.setFixedWidth(round(46 * s))
