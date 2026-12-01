# -*- coding: utf-8 -*-
"""Qt GUI 回归测试：不依赖真实金蝶，只测界面逻辑。"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import engine
from qtui.main_window import MainWindow
from qtui.step_row import KIND_FIELD
from qtui.theme import build_qss


class TestQtGUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.w = MainWindow()

    def tearDown(self):
        self.w.close()

    def test_01_初始步骤(self):
        kinds = [r.kind_cb.currentText() for r in self.w.rows]
        self.assertEqual(len(kinds), 11)
        self.assertEqual(self.w.rows[0].name.text(), engine.SUMMARY_FIELD)
        self.assertEqual(self.w.rows[2].name.text(), engine.ACCOUNT_FIELD)

    def test_02_引擎接口一致(self):
        self.w.set_account("1243.05")
        spec = self.w.current_spec()
        acts = engine.build_actions(spec, {})
        types = [a[1] for a in acts if a[0] == "type"]
        self.assertEqual(types[:2], ["..", "1243.05"])
        self.assertIn("1243.05", types)

    def test_03_主题切换(self):
        self.w.apply_theme("dark")
        self.assertEqual(self.w.theme_name, "dark")
        self.assertIn("#141414", build_qss("dark"))
        self.w.apply_theme("light")
        self.assertEqual(self.w.theme_name, "light")

    def test_04_等比缩放(self):
        self.w.apply_scale(1.3)
        self.assertAlmostEqual(self.w.scale, 1.3, places=1)
        qss = build_qss("light", 1.3)
        self.assertIn("font-size: 13px", qss)
        self.w.apply_scale(1.0)
        self.assertAlmostEqual(self.w.scale, 1.0, places=1)

    def test_05_分隔条存在(self):
        self.assertIsNotNone(self.w.split)
        self.assertEqual(self.w.split.count(), 2)
        self.assertFalse(self.w.split.childrenCollapsible())

    def test_06_类型切换(self):
        row = self.w.rows[2]
        row.kind_cb.setCurrentText("按键")
        self.assertTrue(row.field_w.isHidden())
        self.assertFalse(row.key_w.isHidden())
        step = row.as_step()
        self.assertIsInstance(step, engine.KeyStep)

    def test_07_增删行(self):
        n = len(self.w.rows)
        self.w.add_row(name="测试字段")
        self.assertEqual(len(self.w.rows), n + 1)
        self.w._remove(self.w.rows[-1])
        self.assertEqual(len(self.w.rows), n)

    def test_08_滚轮不再被全局抢(self):
        # Qt 的 QScrollArea 自己处理滚轮；这里确认没有 bind_all 之类的全局钩子
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)),
                               "main_window.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("bind_all", src)

    # ---- 以下三条针对「上移把步骤清空 / 按钮类型错 / 按钮文字」的回归 ----
    def _button(self, text):
        for b in self.w.findChildren(QPushButton):
            if b.text() == text:
                return b
        self.fail(f"找不到按钮：{text}")

    @staticmethod
    def _snapshot(w):
        # AssistField / KeyStep 是 dataclass，可直接逐个比较
        return [r.as_step() for r in w.rows]

    def test_09_上移下移不丢步骤(self):
        before = self._snapshot(self.w)
        i = next(i for i, s in enumerate(before) if isinstance(s, engine.KeyStep))
        self.w.rows[i].moveUp.emit()          # 按键行上移，强制走 load_step(KeyStep)
        after = self._snapshot(self.w)
        self.assertEqual(len(after), len(before), "上移后步骤数变了")
        self.assertEqual(after[i - 1], before[i])
        self.assertEqual(after[i], before[i - 1])
        self.assertEqual([s for k, s in enumerate(after) if k not in (i - 1, i)],
                         [s for k, s in enumerate(before) if k not in (i - 1, i)])

        before = self._snapshot(self.w)
        self.w.rows[0].moveDown.emit()
        after = self._snapshot(self.w)
        self.assertEqual(len(after), len(before), "下移后步骤数变了")
        self.assertEqual(after[0], before[1])

    def test_17_解析Excel多列数据(self):
        # 这是原来"解析数据不能运行"的现象：Excel 制表符多列被挤成一列
        self.w.txt_data.setPlainText(
            "订单号\t商品类别\t金额\nA001\tPVC黑\t100\nA002\tPVC彩\t200")
        self.w.on_parse()
        self.assertEqual(self.w.columns, ["订单号", "商品类别", "金额"])
        self.assertEqual(len(self.w.raw_rows), 2)
        self.assertEqual(self.w.raw_rows[0]["订单号"], "A001")
        # 自动对应：列名能对上的先认（不靠顺序猜）
        self.assertEqual(self.w.col_vars["金额"].currentText(), "金额")
        self.assertEqual(self.w._mapped_rows()[0]["金额"], "100")

    def test_18_解析失败弹窗提示(self):
        # 各列行数不同的空行分段，引擎会抛 ValueError —— 不能静默吞掉
        self.w.txt_data.setPlainText("甲\n乙\n丙\n\n只一列")
        called = []
        from PySide6.QtWidgets import QMessageBox
        orig = QMessageBox.warning
        QMessageBox.warning = lambda *a, **k: called.append(a)
        try:
            self.w.on_parse()
        finally:
            QMessageBox.warning = orig
        self.assertTrue(called, "解析失败必须给提示，不能无声无息")

    def test_10_新增按钮的类型与文字(self):
        n = len(self.w.rows)
        self._button("+ 按某个键").click()
        self.assertEqual(len(self.w.rows), n + 1)
        step = self.w.rows[-1].as_step()
        self.assertIsInstance(step, engine.KeyStep, "按某个键仍落在录入数据")
        self.assertEqual(step.times, 1, "默认按键次数应为 1")

        self._button("+ 金额").click()
        self.assertEqual(self.w.rows[-1].name.text(), engine.MONEY_FIELD)
        self.assertIsInstance(self.w.rows[-1].as_step(), engine.AssistField)
        self._button("+ 产品数量").click()
        self.assertEqual(self.w.rows[-1].name.text(), engine.QTY_FIELD)

        b = self.w.rows[0].row_buttons
        self.assertEqual((b.up.text(), b.down.text(), b.delete.text()),
                         ("上移", "下移", "删除"))

        with self.assertRaises(ValueError):
            self.w.add_row(kind="+ 按某个键")   # 传错就报错，不许静默退化

    def test_11_载入配置不丢步骤(self):
        before = self._snapshot(self.w)
        self.w.load_spec(self.w.current_spec())
        self.assertEqual(self._snapshot(self.w), before)

    def test_12_来自数据时值框禁用(self):
        row = next(r for r in self.w.rows
                   if r.name.text() == engine.DEFAULT_ASSISTS[0][0])
        row.mode_cb.setCurrentText("固定值")
        self.assertTrue(row.value.isEnabled())
        row.mode_cb.setCurrentText("来自数据")
        self.assertFalse(row.value.isEnabled(), "来自数据仍可填值，engine 根本不读")
        # 载入配置后状态也要对
        self.w.load_spec(self.w.current_spec())
        row = next(r for r in self.w.rows
                   if r.name.text() == engine.DEFAULT_ASSISTS[0][0])
        self.assertFalse(row.value.isEnabled())

    def test_13_手工输入框有独立样式标识(self):
        row = self.w.rows[0]
        self.assertEqual(row.name.objectName(), "InputField")
        self.assertEqual(row.value.objectName(), "InputField")
        key_row = next(r for r in self.w.rows if r.kind_cb.currentText() == "按键")
        self.assertEqual(key_row.note.objectName(), "InputField")
        qss = build_qss("light")
        self.assertIn("QLineEdit#InputField", qss)
        self.assertIn("#f2f6fc", qss)   # 淡蓝底已代入，不是残留占位符

    def test_21_启动时列出已有模板(self):
        import tempfile, shutil
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "我的模板.json"), "w", encoding="utf-8") as f:
            f.write('{"format":1,"name":"我的模板","steps":[]}')
        # 直接 patch 方法本身：新窗口在 __init__ 里就该读到模板
        orig = getattr(MainWindow, "_template_dir")
        MainWindow._template_dir = lambda self: d
        try:
            w2 = MainWindow()
            items = [w2.cmb_tpl.itemText(i) for i in range(w2.cmb_tpl.count())]
            self.assertIn("我的模板", items, "启动时模板下拉是空的")
            w2.close()
        finally:
            MainWindow._template_dir = orig
            shutil.rmtree(d, ignore_errors=True)

    def test_22_完成信号恢复按钮(self):
        # 后台线程不能建 QTimer —— 确认改用信号
        self.assertTrue(hasattr(self.w, "finished_signal"))
        self.w.btn_run.setEnabled(False)
        self.w.btn_stop.setEnabled(True)
        self.w._finish_run()
        self.assertTrue(self.w.btn_run.isEnabled())
        self.assertFalse(self.w.btn_stop.isEnabled())
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)),
                               "main_window.py"), encoding="utf-8") as f:
            src = f.read()
        head = src.split("def _work(")[0]
        self.assertNotIn("QTimer.singleShot(0, self._finish_run)", head)

    def test_20_恢复默认步骤(self):
        # 她那份配置缺了科目代码行 → 应能一键恢复
        for r in list(self.w.rows):
            if r.name.text() in (engine.ACCOUNT_FIELD, "客户号"):
                self.w._remove(r)
        names = [r.name.text() for r in self.w.rows
                 if r.kind_cb.currentText() == "录入数据"]
        self.assertNotIn(engine.ACCOUNT_FIELD, names)
        orig = QMessageBox.question
        QMessageBox.question = lambda *a, **k: QMessageBox.Yes
        try:
            self.w.on_reset_steps()
        finally:
            QMessageBox.question = orig
        names = [r.name.text() for r in self.w.rows
                 if r.kind_cb.currentText() == "录入数据"]
        self.assertIn(engine.ACCOUNT_FIELD, names)
        self.assertIn("客户号", names)
        self.assertEqual(len(self.w.rows), 11)

    def test_19_预览随解析填充(self):
        # 她截图的现象：解析出 2 列 14 行，预览却一直空白
        self.w.txt_data.setPlainText(
            "订单号\t金额\nA001\t100\nA002\t200")
        self.w.on_parse()
        self.assertEqual(self.w.table.rowCount(), 2)
        self.assertGreaterEqual(self.w.table.columnCount(), 2)
        # 表头 = 步骤里的字段名；单元格 = resolve 后的值
        heads = [self.w.table.horizontalHeaderItem(j).text()
                 for j in range(self.w.table.columnCount())]
        self.assertIn(engine.MONEY_FIELD, heads)
        self.assertIn("订单号", heads)
        found = [self.w.table.item(i, heads.index("订单号")).text()
                 for i in range(2)]
        # 订单号默认勾了「小写」→ 预览显示的就是实际要录进去的小写值
        self.assertEqual(sorted(found), ["a001", "a002"])
        # 改列对应 → 金额这一列的数据变空（表头由步骤决定，不变）
        mj = heads.index(engine.MONEY_FIELD)
        self.assertEqual([self.w.table.item(i, mj).text() for i in range(2)],
                         ["100", "200"])
        self.w.col_vars["金额"].setCurrentText(engine.IGNORE_COLUMN)
        self.assertEqual([self.w.table.item(i, mj).text() for i in range(2)],
                         ["", ""])

    def test_15_更多设置三项已接回(self):
        self.assertEqual(self.w.spin_pace.minimum(), 0.2)
        self.assertLess(self.w.spin_pace.minimum(), 0.5,
                        "下限还是旧版的 0.5，想录快一点时不够用")
        self.assertGreaterEqual(self.w.spin_pace.maximum(), 8.0,
                                "节奏上限还是旧版的 3.0，金蝶很卡时不够用")
        self.assertEqual(self.w.spin_pace.value(), 1.0)
        self.assertEqual(self.w.spin_rows.value(), 1)
        self.assertFalse(self.w.chk_focus.isChecked())
        # 后台线程不能再直接读控件：参数要在主线程读好传进去
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)),
                               "main_window.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("def _work(self, spec, rows, pace=", src)
        self.assertNotIn("pause_scale=1.0", src)

    def test_16_无数据时按设定行数造空行(self):
        self.w.raw_rows, self.w.col_vars = [], {}
        for r in self.w.rows:
            if r.kind_cb.currentText() == "录入数据":
                r.mode_cb.setCurrentText("固定值")
        self.w.spin_rows.setValue(5)
        self.assertEqual(len(self.w._mapped_rows()), 5)
        # 有数据时不该被这个设置影响
        self.w.raw_rows = [{"订单号": "A"} for _ in range(2)]
        self.assertEqual(len(self.w._mapped_rows()), 2)

    def test_14_行尾按钮宽度够放两字(self):
        b = self.w.rows[0].row_buttons
        self.assertGreaterEqual(b.up.width(), 44)
        self.assertGreaterEqual(b.down.width(), 44)
        self.assertGreaterEqual(b.delete.width(), 44)
        # ★ 字体族必须显式是 YaHei，否则和 QSS 打架会叠字/彩边
        for btn in (b.up, b.down, b.delete):
            self.assertEqual(btn.font().family(), "Microsoft YaHei UI")


if __name__ == "__main__":
    unittest.main()
