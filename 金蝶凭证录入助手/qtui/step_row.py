# -*- coding: utf-8 -*-
"""步骤行：对应 engine.AssistField 或 engine.KeyStep。

一行就是数据结构的一条记录；UI 变化直接发射 changed，
MainWindow 汇总后调用 engine.build_actions —— 接口与旧版完全一致。
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit,
                               QWidget)

from engine import AssistField, KeyStep

from .controls import RowButtons, Stepper, Switch

KIND_FIELD = "录入数据"
KIND_KEY = "按键"
MODE_DATA = "来自数据"
MODE_FIXED = "固定值"

KEY_CHOICES = ["Enter", "Tab", "Left", "Right", "Up", "Down"]
KEY_MAP = {"Enter": "enter", "Tab": "tab", "Left": "left", "Right": "right",
           "Up": "up", "Down": "down"}
KEY_LABEL = {v: k for k, v in KEY_MAP.items()}


class StepRow(QWidget):
    changed = Signal()
    moveUp = Signal()
    moveDown = Signal()
    remove = Signal()

    def __init__(self, kind=KIND_FIELD, scale=1.0, parent=None):
        super().__init__(parent)
        self._scale = scale
        self.kind_cb = QComboBox()
        self.kind_cb.addItems([KIND_FIELD, KIND_KEY])
        self.kind_cb.setCurrentText(kind)
        self.kind_cb.setFixedWidth(round(96 * scale))
        self.kind_cb.currentTextChanged.connect(self._on_kind)

        # ---- 录入数据那一组 ----
        self.name = QLineEdit()
        self.name.setObjectName("InputField")
        self.name.setPlaceholderText("字段名")
        self.name.setFixedWidth(round(72 * scale))
        self.mode_cb = QComboBox()
        self.mode_cb.addItems([MODE_DATA, MODE_FIXED])
        self.mode_cb.setFixedWidth(round(76 * scale))
        self.value = QLineEdit()
        self.value.setObjectName("InputField")
        self.value.setPlaceholderText("固定值")
        self.lower = Switch(False, scale)

        # ---- 按键那一组 ----
        self.key_cb = QComboBox()
        self.key_cb.addItems(KEY_CHOICES)
        self.key_cb.setFixedWidth(round(76 * scale))
        self.stepper = Stepper(1, 1, 10, scale)
        self.note = QLineEdit()
        self.note.setObjectName("InputField")
        self.note.setPlaceholderText("备注（跳过单位、汇率…）")

        self.field_w = QWidget()
        fl = QHBoxLayout(self.field_w)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(round(4 * scale))
        fl.addWidget(self.name)
        fl.addWidget(self.mode_cb)
        fl.addWidget(self.value, 1)
        fl.addWidget(self.lower)

        self.key_w = QWidget()
        kl = QHBoxLayout(self.key_w)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.setSpacing(round(4 * scale))
        kl.addWidget(self.key_cb)
        kl.addWidget(self.stepper)
        kl.addWidget(self.note, 1)

        self.row_buttons = RowButtons(scale)
        self.row_buttons.moveUp.connect(self.moveUp.emit)
        self.row_buttons.moveDown.connect(self.moveDown.emit)
        self.row_buttons.remove.connect(self.remove.emit)

        self.no = QLabel("")
        self.no.setObjectName("Muted")
        self.no.setFixedWidth(round(28 * scale))

        lay = QHBoxLayout(self)
        lay.setContentsMargins(round(6 * scale), round(2 * scale), 0, 0)
        lay.setSpacing(round(4 * scale))
        lay.addWidget(self.no)
        lay.addWidget(self.kind_cb)
        lay.addWidget(self.field_w, 1)
        lay.addWidget(self.key_w, 1)
        lay.addWidget(self.row_buttons)

        for w in (self.name, self.value, self.note):
            w.textChanged.connect(lambda _=None: self.changed.emit())
        # currentTextChanged 带一个参数；changed 不带 —— 用 lambda 吞掉参数
        for cb in (self.kind_cb, self.mode_cb, self.key_cb):
            cb.currentTextChanged.connect(lambda _=None: self.changed.emit())
        # ★ 旧版有这条联动，Qt 重写时漏了：来源选「来自数据」的值框必须禁用，
        #   否则她会以为填进去的东西生效了，实际上 engine 根本不读它。
        self.mode_cb.currentTextChanged.connect(self._sync_value_enabled)
        self.lower.toggled_state.connect(lambda _=None: self.changed.emit())
        self.stepper.valueChanged.connect(lambda _=None: self.changed.emit())

        self._on_kind(self.kind_cb.currentText())
        self._sync_value_enabled()

    def _on_kind(self, text):
        is_key = text == KIND_KEY
        self.field_w.setVisible(not is_key)
        self.key_w.setVisible(is_key)
        self.changed.emit()

    def _sync_value_enabled(self, *_):
        """只有「固定值」才允许填右边的值框（与旧 gui.py 一致）。"""
        enabled = self.mode_cb.currentText() == MODE_FIXED
        self.value.setEnabled(enabled)
        if not enabled:
            self.value.setToolTip("来源是「来自数据」——值从粘贴的数据里取，这里不用填")
        else:
            self.value.setToolTip("")

    def set_number(self, n: int) -> None:
        self.no.setText(f"{n}.")

    def set_scale(self, s: float) -> None:
        self._scale = s
        for cb, base in ((self.kind_cb, 96), (self.name, 80),
                         (self.mode_cb, 76), (self.key_cb, 76)):
            cb.setFixedWidth(round(base * s))
        self.no.setFixedWidth(round(28 * s))
        self.lower.set_scale(s)
        self.stepper.set_scale(s)
        self.row_buttons.set_scale(s)

    # ---------- 与 engine 的桥 ----------
    def as_step(self):
        """返回 engine.AssistField / engine.KeyStep（保持旧接口）。"""
        if self.kind_cb.currentText() == KIND_KEY:
            return KeyStep(KEY_MAP[self.key_cb.currentText()],
                           self.stepper.value(), self.note.text())
        return AssistField(
            self.name.text().strip(),
            "fixed" if self.mode_cb.currentText() == MODE_FIXED else "data",
            self.value.text(),
            self.lower.isChecked(),
        )

    def load_step(self, step) -> None:
        if isinstance(step, KeyStep):
            self.kind_cb.setCurrentText(KIND_KEY)
            self.key_cb.setCurrentText(KEY_LABEL.get(step.key, "Enter"))
            self.stepper.set_value(step.times)
            self.note.setText(step.note)
        else:
            self.kind_cb.setCurrentText(KIND_FIELD)
            self.name.setText(step.name)
            # blockSignals：载入是"恢复状态"，不该触发 changed 把右栏预览刷一遍
            self.mode_cb.setCurrentText(
                MODE_FIXED if step.mode == "fixed" else MODE_DATA)
            self.value.setText(step.value)
            self.lower.setChecked(step.lower)
            self._sync_value_enabled()   # 模板里的数据来源也要禁用值框
