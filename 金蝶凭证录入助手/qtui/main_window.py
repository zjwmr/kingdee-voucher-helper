# -*- coding: utf-8 -*-
"""Qt 版主窗口：布局、响应式缩放、主题切换、与后端引擎对接。

后端（engine / templates / guard / source）一行不改；
这里只负责把 VoucherSpec 收集出来、调用 build_actions、显示结果。
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
                               QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QSpinBox, QSplitter, QTableWidget,
                               QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget)

import engine
import templates as tpl

from .step_row import StepRow, KIND_FIELD, MODE_FIXED
from .theme import build_qss, THEMES

APP_VERSION = "2026-12-01.5-qt1"
BASE_W, BASE_H = 1240, 840


class MainWindow(QMainWindow):
    log_signal = Signal(str)
    finished_signal = Signal()   # 后台线程 → 主线程恢复按钮（QTimer 不能跨线程建）

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"金蝶凭证录入助手  v{APP_VERSION}")
        self.theme_name = "light"
        self.scale = 1.0
        self.rows: list[StepRow] = []
        self.col_vars: dict[str, QComboBox] = {}
        self.log_queue: queue.Queue = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker = None

        self.log_signal.connect(self._append_log)
        self.finished_signal.connect(self._finish_run)
        self._build()
        base_font = QFont("Microsoft YaHei UI", 10)
        QApplication.instance().setFont(base_font)
        self.apply_scale(BASE_W / BASE_W)
        self.apply_theme("light")
        self.log(f"金蝶凭证录入助手  v{APP_VERSION}（Qt 版）")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._pump_log)
        self.timer.start(120)

    # ---------------- 构建 ----------------
    def _build(self):
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(8)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        left = QWidget()
        right = QWidget()
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        self.split = split
        outer.addWidget(split, 1)

        self._build_left(left)
        self._build_right(right)
        self.lbl_seq.setText(getattr(self, "_pending_seq", "（先填①科目代码）"))
        self._build_bottom(outer)

    def _card(self, title: str):
        f = QFrame()
        f.setObjectName("Card")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)
        lab = QLabel(title)
        lab.setObjectName("CardTitle")
        lay.addWidget(lab)
        return f, lay

    def _build_left(self, parent):
        lay = QVBoxLayout(parent)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(8)

        # 模板栏
        card, box = self._card("模板")
        bar = QHBoxLayout()
        self.cmb_tpl = QComboBox()
        self.cmb_tpl.setMinimumWidth(120)
        self.cmb_tpl.currentIndexChanged.connect(self.on_load_template)
        bar.addWidget(QLabel("模板："))
        bar.addWidget(self.cmb_tpl, 1)
        for text, fn in (("保存", self.on_save_template),
                         ("另存为", self.on_save_template_as),
                         ("删除", self.on_delete_template)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bar.addWidget(b)
        self.btn_theme = QPushButton("🌙 暗色")
        self.btn_theme.clicked.connect(lambda: self.apply_theme())
        bar.addWidget(self.btn_theme)
        box.addLayout(bar)
        self.lbl_tpl = QLabel("还没有模板")
        self.lbl_tpl.setObjectName("Muted")
        box.addWidget(self.lbl_tpl)
        lay.addWidget(card)
        # ★ 启动时就要列出已保存的模板 —— 之前从没调过，只有"另存为"之后才刷新，
        #   看起来就像模板丢了。blockSignals 保证这里不会误触发载入。
        self._refresh_templates()

        # 步骤列表（可滚）
        card, box = self._card("① 录入步骤（从上到下 = 执行顺序）")
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QWidget()
        self.rows_box = QVBoxLayout(holder)
        self.rows_box.setContentsMargins(0, 0, 0, 0)
        self.rows_box.setSpacing(4)
        sc.setWidget(holder)
        box.addWidget(sc, 1)
        self.left_scroll = sc

        bar = QHBoxLayout()
        # ★ 按钮文字是给人看的，不能直接当 step 类型传下去：
        #   下拉框的选项只有「录入数据 / 按键」，setCurrentText("+ 按某个键")
        #   找不到匹配会静默留在第一项 —— 于是新增行永远是「录入数据」。
        add_buttons = (
            ("+ 录入数据", dict(kind="录入数据")),
            ("+ 按某个键", dict(kind="按键", key="Enter", times=1, note="离开本栏")),
            ("+ 金额", dict(kind="录入数据", name=engine.MONEY_FIELD)),
            ("+ 产品数量", dict(kind="录入数据", name=engine.QTY_FIELD)),
        )
        for text, kw in add_buttons:
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, k=kw: self.add_row(**k))
            bar.addWidget(b)
        b = QPushButton("恢复默认步骤")
        b.clicked.connect(self.on_reset_steps)
        bar.addWidget(b)
        box.addLayout(bar)
        lay.addWidget(card, 1)

        self.chk_more = QCheckBox("更多设置：窗口标题 / 节奏 / 无数据时录几行 / 焦点检查")
        self.chk_more.setChecked(False)
        self.chk_more.toggled.connect(self._toggle_more)
        lay.addWidget(self.chk_more)
        self.more = QWidget()
        ml = QVBoxLayout(self.more)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(4)

        hl = QHBoxLayout()
        self.ed_title = QComboBox()
        self.ed_title.setEditable(True)
        self.ed_title.addItem("凭证录入")
        hl.addWidget(QLabel("金蝶窗口标题包含："))
        hl.addWidget(self.ed_title)
        ml.addLayout(hl)

        # ★ 这三项旧版都有，Qt 重写时漏了 —— 补回来并真正接到执行链。
        hl = QHBoxLayout()
        self.spin_pace = QDoubleSpinBox()
        self.spin_pace.setRange(0.2, 8.0)   # 旧版 0.5~3.0 太窄：快录/极卡都不够用
        self.spin_pace.setSingleStep(0.1)
        self.spin_pace.setDecimals(1)
        self.spin_pace.setValue(1.0)
        hl.addWidget(QLabel("节奏倍率："))
        hl.addWidget(self.spin_pace)
        hint = QLabel("（卡就调大；数值越大越慢越稳）")
        hint.setObjectName("Muted")
        hl.addWidget(hint)
        hl.addStretch(1)
        ml.addLayout(hl)

        hl = QHBoxLayout()
        self.spin_rows = QSpinBox()
        self.spin_rows.setRange(1, 999)
        self.spin_rows.setValue(1)
        hl.addWidget(QLabel("无数据时录几行："))
        hl.addWidget(self.spin_rows)
        hint = QLabel("（步骤全是固定值时用）")
        hint.setObjectName("Muted")
        hl.addWidget(hint)
        hl.addStretch(1)
        ml.addLayout(hl)

        self.chk_focus = QCheckBox("每次按键前检查前台窗口（默认关，多窗口时容易误判）")
        self.chk_focus.setChecked(False)
        ml.addWidget(self.chk_focus)

        self.more.setVisible(False)
        lay.addWidget(self.more)

        self._init_default_rows()

    def _build_right(self, parent):
        lay = QVBoxLayout(parent)
        lay.setContentsMargins(6, 0, 0, 0)
        lay.setSpacing(8)

        card, box = self._card("③ 粘贴数据")
        self.txt_data = QPlainTextEdit()
        self.txt_data.setPlaceholderText("逐列粘贴；Excel 要先选中所有列再复制")
        box.addWidget(self.txt_data, 2)
        bar = QHBoxLayout()
        for text, fn in (("解析数据", self.on_parse), ("清空", self.on_clear)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch(1)
        box.addLayout(bar)
        lay.addWidget(card, 2)

        card, box = self._card("④ 列对应")
        self.map_box = QVBoxLayout()
        box.addLayout(self.map_box)
        self.hint_map = QLabel("先粘贴数据，再点「解析数据」")
        self.hint_map.setObjectName("Muted")
        box.addWidget(self.hint_map)
        lay.addWidget(card, 1)

        card, box = self._card("⑤ 预览")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["摘要", "科目", "辅助核算", "金额"])
        self.table.horizontalHeader().setStretchLastSection(True)
        box.addWidget(self.table, 1)
        lay.addWidget(card, 3)

        card, box = self._card("按键序列（第一行，实时）")
        self.lbl_seq = QLabel("（先填①科目代码）")
        self.lbl_seq.setObjectName("Muted")
        self.lbl_seq.setWordWrap(True)
        box.addWidget(self.lbl_seq)
        lay.addWidget(card)

    def _build_bottom(self, outer):
        bar = QHBoxLayout()
        for text, fn, attr in (("空跑检查（不按键）", self.on_dry_run, "btn_dry"),
                               ("开始录入", self.on_run, "btn_run"),
                               ("中止", self.on_stop, "btn_stop")):
            b = QPushButton(text)
            if text == "开始录入":
                b.setObjectName("Accent")
            b.clicked.connect(fn)
            setattr(self, attr, b)
            bar.addWidget(b)
        bar.addStretch(1)
        outer.addLayout(bar)
        self.txt_log = QTextEdit()
        self.txt_log.setObjectName("Log")
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumHeight(120)
        outer.addWidget(self.txt_log)

    # ---------------- 步骤管理 ----------------
    def _init_default_rows(self):
        defaults = [
            ("field", engine.SUMMARY_FIELD, "fixed", "..", False),
            ("key", "enter", None, "离开摘要栏", 1),
            ("field", engine.ACCOUNT_FIELD, "fixed", "", False),
            ("key", "enter", None, "离开科目栏", 1),
            ("field", "客户号", "fixed", "01.01", False),
            ("key", "enter", None, "离开本栏", 1),
            ("field", "订单号", "data", "", True),
            ("key", "enter", None, "离开本栏", 2),
            ("field", "商品类别", "data", "", False),
            ("key", "enter", None, "离开本栏", 1),
            ("field", "金额", "data", "", False),
        ]
        self.clear_rows()
        for item in defaults:
            if item[0] == "field":
                self.add_row(kind="录入数据", name=item[1], mode=item[2],
                             value=item[3], lower=item[4])
            else:
                self.add_row(kind="按键", key=item[1], note=item[3], times=item[4])

    def on_reset_steps(self):
        """一键恢复默认 11 步 —— 删错行（比如科目代码）时不用手工重建。"""
        answer = QMessageBox.question(
            self, "恢复默认步骤",
            "把步骤列表恢复成默认 11 行（摘要/科目代码/客户号/订单号/商品类别/金额 + 回车）？\n\n"
            "当前的步骤会被替换；粘贴的数据和列对应不受影响。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self._init_default_rows()
            self.log("[步骤] 已恢复默认配置（含科目代码）")

    def clear_rows(self):
        while self.rows_box.count():
            it = self.rows_box.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
        self.rows.clear()

    def add_row(self, kind="录入数据", name="", mode="来自数据", value="",
                lower=False, key="Enter", note="", times=1):
        # 界面用中文、老配置用英文，这里统一收口；
        # 传错就直接报错，不再静默退化成「录入数据」。
        if kind in ("field", "录入数据"):
            kind = "录入数据"
        elif kind in ("key", "按键"):
            kind = "按键"
        else:
            raise ValueError(f"未知步骤类型：{kind!r}")
        row = StepRow(kind, self.scale)
        if kind == "录入数据":
            row.name.setText(name)
            # 下拉框的选项是中文；默认行配置里写的是 engine 用的 "fixed"/"data"
            row.mode_cb.setCurrentText(MODE_FIXED if mode == "fixed" else "来自数据")
            row.value.setText(value)
            row.lower.setChecked(lower)
        else:
            row.key_cb.setCurrentText(key)
            row.note.setText(note)
            row.stepper.set_value(times)
        self._append_row(row)
        return row

    def _append_row(self, row: StepRow) -> None:
        """造好的行统一从这里入列 —— 接线只有这一份，别在别处复制。"""
        self._wire(row)
        self.rows.append(row)
        self.rows_box.addWidget(row)
        self._renumber()
        self._on_rows_changed()

    def _move(self, row, delta):
        i = self.rows.index(row)
        j = i + delta
        if 0 <= j < len(self.rows):
            self.rows[i], self.rows[j] = self.rows[j], self.rows[i]
            self._rebuild_rows()

    def _remove(self, row):
        if len(self.rows) <= 1:
            return
        self.rows.remove(row)
        row.deleteLater()
        self._renumber()
        self._on_rows_changed()

    def _row_from_step(self, step) -> StepRow:
        r = StepRow("按键" if hasattr(step, "key") else "录入数据", self.scale)
        r.load_step(step)
        return r

    def _replace_rows(self, steps) -> None:
        """先造好全部新行再拆旧行 —— 中途失败不会两头空。"""
        fresh = [self._row_from_step(s) for s in steps]
        self.clear_rows()
        for r in fresh:
            self._append_row(r)

    def _rebuild_rows(self):
        self._replace_rows([r.as_step() for r in self.rows])

    def _wire(self, r):
        r.changed.connect(self._on_rows_changed)
        r.moveUp.connect(lambda row=r: self._move(row, -1))
        r.moveDown.connect(lambda row=r: self._move(row, +1))
        r.remove.connect(lambda row=r: self._remove(row))

    def _renumber(self):
        for i, r in enumerate(self.rows):
            r.set_number(i + 1)

    def _on_rows_changed(self):
        # 构造期间右栏还没建好 —— 先把序列存着，等 _build 完成再刷
        try:
            spec = self.current_spec()
            text = engine.sequence_text(spec, {})
        except Exception as e:
            text = f"（配置不完整：{e}）"
        self._pending_seq = text
        if hasattr(self, "lbl_seq"):
            self.lbl_seq.setText(text)
        if hasattr(self, "table"):
            self._refresh_preview()

    def current_spec(self) -> engine.VoucherSpec:
        return engine.VoucherSpec(
            account=self.account(),
            side=engine.SIDE_DEBIT,
            assists=[r.as_step() for r in self.rows],
        )

    def account(self) -> str:
        for r in self.rows:
            if r.kind_cb.currentText() == KIND_FIELD and r.name.text().strip() == engine.ACCOUNT_FIELD:
                return r.value.text().strip()
        return ""

    def set_account(self, v: str):
        for r in self.rows:
            if r.kind_cb.currentText() == KIND_FIELD and r.name.text().strip() == engine.ACCOUNT_FIELD:
                r.mode_cb.setCurrentText(MODE_FIXED)
                r.value.setText(v)
                return

    # ---------------- 主题 / 缩放 ----------------
    def apply_theme(self, name=None):
        self.theme_name = name or ("dark" if self.theme_name == "light" else "light")
        QApplication.instance().setStyleSheet(
            build_qss(self.theme_name, self.scale))
        self.btn_theme.setText("☀ 浅色" if self.theme_name == "dark" else "🌙 暗色")

    def apply_scale(self, scale: float):
        scale = max(0.75, min(1.6, scale))
        if abs(scale - self.scale) < 0.02:
            return
        self.scale = scale
        app = QApplication.instance()
        app.setStyleSheet(build_qss(self.theme_name, scale))
        font = QFont("Microsoft YaHei UI")
        font.setPointSizeF(max(8, round(10 * scale)))
        app.setFont(font)
        # 子控件若被单独设过字体，也要同步（否则中文/符号回退成方框）
        for widget in app.allWidgets():
            try:
                f = widget.font()
                if f.family() != "Microsoft YaHei UI":
                    f.setFamily("Microsoft YaHei UI")
                    widget.setFont(f)
            except Exception:
                pass
        for r in self.rows:
            r.set_scale(scale)
        self.txt_log.setMaximumHeight(round(120 * scale))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        # ★ 不能在这里直接 setStyleSheet —— 每帧重解析整张 QSS 要 250ms，
        #   比 tkinter 还慢。停手 180ms 后再统一缩放一次。
        if getattr(self, "_scale_timer", None) is None:
            self._scale_timer = QTimer(self)
            self._scale_timer.setSingleShot(True)
            self._scale_timer.timeout.connect(
                lambda: self.apply_scale(self.width() / BASE_W))
        self._scale_timer.start(180)

    def _toggle_more(self, on):
        self.more.setVisible(on)

    # ---------------- 模板 ----------------
    def _template_dir(self):
        if getattr(sys, "frozen", False):
            return os.path.join(os.path.dirname(sys.executable), "模板")
        return os.path.join(os.path.dirname(os.path.dirname(__file__)), "模板")

    def _refresh_templates(self):
        d = self._template_dir()
        os.makedirs(d, exist_ok=True)
        names = sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json"))
        self.cmb_tpl.blockSignals(True)
        self.cmb_tpl.clear()
        self.cmb_tpl.addItem("（选择模板）")
        self.cmb_tpl.addItems(names)
        self.cmb_tpl.blockSignals(False)
        self.lbl_tpl.setText(f"{len(names)} 个模板" if names else "还没有模板")

    def on_load_template(self):
        name = self.cmb_tpl.currentText()
        if not name or name == "（选择模板）":
            return
        try:
            spec, meta = tpl.load(name, directory=self._template_dir())
            self.load_spec(spec)
            self.lbl_tpl.setText(f"已载入：{name}")
        except Exception as e:
            self.log(f"[模板] 载入失败：{e}")

    def load_spec(self, spec):
        self._replace_rows(spec.normalized_steps())

    def on_save_template(self):
        self.log("[模板] 保存请用「另存为」指定名字")

    def on_save_template_as(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "另存为", "模板名：")
        if ok and name.strip():
            try:
                tpl.save(name.strip(), self.current_spec(), "Qt 版",
                         directory=self._template_dir())
                self._refresh_templates()
                self.log(f"[模板] 已保存：{name.strip()}")
            except Exception as e:
                self.log(f"[模板] 保存失败：{e}")

    def on_delete_template(self):
        name = self.cmb_tpl.currentText()
        if not name or name == "（选择模板）":
            return
        try:
            tpl.delete(name, directory=self._template_dir())
            self._refresh_templates()
            self.log(f"[模板] 已删除：{name}")
        except Exception as e:
            self.log(f"[模板] 删除失败：{e}")

    # ---------------- 数据 ----------------
    def on_parse(self):
        # ★ 直接调用引擎里现成的解析器 —— 支持 Python 列表 / Excel 制表符 /
        #   CSV / 空行分段四种格式。Qt 重写时自己写过一个"按空行分块"的土办法，
        #   结果 Excel 复制的多列数据全挤成一列 —— 就是"解析不能运行"的根因。
        try:
            cols, rows = engine.parse_pasted(self.txt_data.toPlainText())
        except ValueError as e:
            QMessageBox.warning(self, "解析失败", str(e))
            return
        self.columns, self.raw_rows = cols, rows

        while self.map_box.count():
            it = self.map_box.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
        self.col_vars.clear()
        fields = [r.name.text().strip() for r in self.rows
                  if r.kind_cb.currentText() == KIND_FIELD]
        guess = engine.guess_mapping(cols, fields)
        for col in self.columns:
            cb = QComboBox()
            cb.addItem(engine.IGNORE_COLUMN)
            cb.addItems(fields)
            cb.setCurrentText(guess.get(col, engine.IGNORE_COLUMN))
            cb.currentTextChanged.connect(lambda _=None: self._refresh_preview())
            row = QHBoxLayout()
            row.addWidget(QLabel(str(col)))
            row.addWidget(cb, 1)
            self.map_box.addLayout(row)
            self.col_vars[col] = cb
        self.hint_map.setText(f"解析出 {len(self.columns)} 列 / {len(self.raw_rows)} 行")
        self._refresh_preview()
        self.log(f"解析成功：{len(rows)} 行 × {len(cols)} 列")
        if len(cols) == 1:
            self.log("　只有一列，已认成「列1」。如果你本来粘了多列，"
                     "多半是漏了列之间的分隔符 —— 回 Excel 重新「选中所有列」再复制。")
            self.log("　然后在「④ 列对应」把「列1」选成你要填的那个字段。")

    def on_clear(self):
        self.txt_data.clear()
        self.columns, self.raw_rows = [], []
        self.hint_map.setText("先粘贴数据，再点「解析数据」")

    def _mapped_rows(self):
        rows = []
        for src in self.raw_rows:
            d = {}
            for col, cb in self.col_vars.items():
                target = cb.currentText()
                if target and target != engine.IGNORE_COLUMN:
                    d[target] = src.get(col, "")
            rows.append(d)
        if rows:
            return rows
        # 步骤全是固定值时没有数据可取 —— 按「更多设置」里的行数造空行
        # （旧 gui.py 同样的逻辑；原来 Qt 版写死只有一行）
        # ★ 只看数据字段、忽略按键步骤 —— 和旧版 normalized_assists() 一致；
        #   否则默认配置里那些 Enter 会让 all() 永远为 False。
        fields = self.current_spec().normalized_assists()
        if fields and all(f.mode == "fixed" for f in fields):
            return [{} for _ in range(self.spin_rows.value())]
        return [{}]

    def _all_specs(self):
        rows = self._mapped_rows()
        out = []
        for r in rows:
            spec = self.current_spec()
            full = {**r}
            try:
                spec.validate([full])
            except Exception:
                pass
            out.append((spec, full))
        return out

    def _refresh_preview(self):
        """⑤ 预览：列 = 步骤里的字段，值 = 该字段在这一行的 resolve。

        ★ 旧 gui.py 有这个方法，Qt 重写时漏了 —— 结果解析出数据后预览永远空白。
          配置不完整时不清空旧内容，免得她改一步就闪一下。
        """
        if not getattr(self, "raw_rows", None):
            return
        spec = self.current_spec()
        fields = spec.normalized_assists()
        if not fields:
            return
        rows = self._mapped_rows()
        names = [a.name for a in fields]
        self.table.setColumnCount(len(names))
        self.table.setHorizontalHeaderLabels(names)
        self.table.setRowCount(min(len(rows), 500))
        for i, row in enumerate(rows[:500]):
            for j, a in enumerate(fields):
                self.table.setItem(i, j, QTableWidgetItem(a.resolve(row)))
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)

    # ---------------- 运行 ----------------
    def on_dry_run(self):
        specs = self._all_specs()
        lines = []
        for spec, row in specs:
            acts = engine.build_actions(spec, row)
            lines.append(f"—— {len(acts)} 个动作 ——")
            for a in acts[:40]:
                lines.append(f"  {a}")
            if len(acts) > 40:
                lines.append(f"  … 还有 {len(acts) - 40} 个")
        self.txt_log.setPlainText("\n".join(lines))

    def on_run(self):
        """接回真正的金蝶录入执行链（与旧 gui.py 完全等价）。"""
        try:
            spec = self.current_spec()
            rows = self._mapped_rows()
            spec.validate(rows)
        except ValueError as e:
            QMessageBox.warning(self, "还不能跑", str(e))
            return

        # Qt 主线程空闲时等 5 秒，给用户切到金蝶
        answer = QMessageBox.question(
            self, "开始前请确认",
            "以下三件事都做好了吗？\n\n"
            "1. 金蝶里已经新建好一张空白凭证，凭证字、日期已填\n"
            "2. 另一边那几行已经手工填完\n"
            "3. 光标停在第一条分录的摘要栏\n\n"
            "点「是」之后 5 秒开始录入。中途需要停下就点「中止」。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return

        # ★ 在主线程把控件值读出来再传进后台线程 ——
        #   后台线程直接碰 QWidget 是跨线程访问，Qt 不保证安全。
        pace = self.spin_pace.value()
        check_focus = self.chk_focus.isChecked()
        title = self.ed_title.currentText().strip() or "凭证录入"

        self.stop_flag.clear()
        self.btn_run.setEnabled(False)
        self.btn_dry.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.worker = threading.Thread(
            target=self._work, args=(spec, rows, pace, check_focus, title),
            daemon=True)
        self.worker.start()

    def _work(self, spec, rows, pace=1.0, check_focus=False, title="凭证录入"):
        """后台线程：绝不碰 Qt 控件，所有输出走 log_signal。"""
        import guard
        g = None
        try:
            log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "日志")
            os.makedirs(log_dir, exist_ok=True)
            journal = guard.Journal(os.path.join(
                log_dir, f"录入日志_{time.strftime('%Y%m%d_%H%M%S')}.csv"))
            journal.event("start", note=(
                f"Qt 版  方向={spec.side}  科目={spec.account}  "
                f"节奏倍率={pace}  焦点检查={'开' if check_focus else '关'}"))

            g = guard.Guard(
                title_keyword=title,
                paste_mode="smart", pause_scale=pace,
                check_focus=check_focus,
                journal=journal)

            self.log(f"正在查找金蝶窗口（标题包含「{g.title_keyword}」）…")
            g.attach()
            self.log("找到窗口了。")
            if guard.KBD_BACKEND == "(未安装)":
                self.log("【提醒】没检测到键盘库，不能真正按键 —— 先装 pydirectinput")

            for i in range(5, 0, -1):
                self.log(f"  {i} 秒后开始，请切到金蝶凭证录入界面")
                time.sleep(1)

            g.log_focus_info()
            g.ensure_ready()

            assists = spec.normalized_assists()

            def on_row(i, total, row):
                journal.line(voucher=spec.account, account=spec.account,
                             debit=row.get(engine.MONEY_FIELD, ""),
                             note=f"第 {i} 行  " + "  ".join(
                                 f"{a.name}={a.resolve(row)}" for a in assists))
                brief = "  ".join(f"{a.name}={a.resolve(row)}" for a in assists)
                self.log(f"  {i:>3}/{total}   {brief}   "
                         f"金额={row.get(engine.MONEY_FIELD, '')}")

            done = engine.execute(g, spec, rows, on_row=on_row,
                                  should_stop=self.stop_flag.is_set)
            self.log(f"完成：成功录入 {done} 行。")
            self.log("注意：脚本不会替你保存凭证 —— 请人工核对后自行保存。")

        except guard.GuardError as e:
            if g:
                g.alarm()
            self.log("【已安全中止】" + str(e))
            self.log("请人工看一眼金蝶当前这张凭证，把多录、错录的行删掉，")
            self.log("再把光标移到正确位置，重新点「开始录入」。")
        except engine.StopRequested as e:
            self.log(str(e))
        except Exception as e:
            self.log(f"【出错】{type(e).__name__}: {e}")
        finally:
            if g:
                g.detach()
            # ★ 跨线程更新 UI：必须用 Signal，不能在后台线程里建 QTimer ——
            #   Qt 要求 QTimer 属于创建它的线程，跨线程会静默失效，
            #   结果就是"中止后开始录入永远灰着"。
            self.finished_signal.emit()

    def _finish_run(self):
        self.btn_run.setEnabled(True)
        self.btn_dry.setEnabled(True)
        self.btn_stop.setEnabled(False)
        # 清掉上次的中止标记，否则下次一点「开始录入」立刻被中止
        self.stop_flag.clear()

    def on_stop(self):
        self.stop_flag.set()
        self.log("收到中止指令，会在当前这一行结束后停下…")
        self.btn_stop.setEnabled(False)

    # ---------------- 日志 ----------------
    def log(self, msg: str):
        self.log_queue.put(str(msg))

    @Slot()
    def _pump_log(self):
        while True:
            try:
                msg = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self._append_log(msg)

    @Slot(str)
    def _append_log(self, msg: str):
        self.txt_log.append(msg)
        self.txt_log.moveCursor(QTextCursor.End)


def main():
    app = QApplication(sys.argv)
    # 高 DPI：系统缩放交给 Qt，不再像 tkinter 那样手工补两套单位
    try:
        from PySide6.QtCore import Qt as _Qt
        app.setHighDpiScaleFactorRoundingPolicy(
            _Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass
    w = MainWindow()
    w.resize(BASE_W, BASE_H)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
