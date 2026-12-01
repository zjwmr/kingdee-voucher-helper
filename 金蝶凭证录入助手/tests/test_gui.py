# -*- coding: utf-8 -*-
"""
界面（gui.py）回归测试
======================

engine 的测试管不到"控件状态有没有跟着配置变"这类问题，
而实际踩过的坑恰好就在这里：

  · 把「来源」从 来自数据 切成 固定值 之后，固定值输入框还是灰的
    —— 填不了值，看上去就像"按了没反应"。

这个文件专门盯这一类：**配置改了，界面上的可见反馈必须跟着改。**

    python tests/test_gui.py

需要 tkinter；没有图形环境时自动跳过（不算失败）。
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine                                                   # noqa: E402

try:
    import tkinter as tk
    import gui                                                  # noqa: E402
except Exception as e:                                          # pragma: no cover
    print(f"\n跳过：无法加载 tkinter / gui（{e}）")
    sys.exit(0)


def pump(root, ms=500):
    """把 Tk 的事件循环（含 after 定时器）跑掉，模拟"用户改完等界面反应"。"""
    end = time.time() + ms / 1000.0
    while time.time() < end:
        root.update()
        time.sleep(0.02)


def state_of(widget) -> str:
    """ttk 控件的 state：可能是字符串，也可能是 tuple。"""
    s = widget["state"]
    if isinstance(s, (tuple, list)):
        return "disabled" if "disabled" in s else "normal"
    return str(s)


def main() -> int:
    print("=" * 60)
    failed = 0

    try:
        root = tk.Tk()
    except tk.TclError as e:
        print(f"跳过：没有图形环境（{e}）")
        return 0

    app = gui.App(root)
    pump(root, 400)

    def check(label, ok, extra=""):
        nonlocal failed
        if ok:
            print(f"    [通过] {label}")
        else:
            failed += 1
            print(f"    [不符] {label}　{extra}")

    # ---------- 构造阶段不该崩 ----------
    print("\n【1】界面构造")
    kinds = [it["kind"].get() for it in app.assist_rows]
    names = [it["name"].get() for it in app.assist_rows]
    check("默认是「录入数据 / 按键」交替，摘要和科目排在前面",
          names == ["摘要", "", "科目代码", "", "客户号", "", "订单号", "",
                    "商品类别", "", "金额", ""]
          and kinds == [gui.KIND_FIELD, gui.KIND_KEY] * 6,
          str(names))
    check("默认带一个可见的「Enter ×1」，不是隐藏在代码里",
          app.assist_rows[1]["kind"].get() == gui.KIND_KEY
          and app.assist_rows[1]["times"].get() == "1",
          str(app.assist_rows[1]["times"].get()))
    check("实时序列标签已存在（构造期间不能因它未建而报错）",
          hasattr(app, "lbl_seq"))

    # 行内顺序：序号 → 类型 → 中间控件 → 排序按钮（按钮必须在最右）
    first_row = app.assist_rows[0]
    check("排序按钮在行尾，不会跑到字段前面",
          first_row["mid"].grid_info()["column"] == 2
          and first_row["btns"].grid_info()["column"] == 3,
          f"{first_row['mid'].grid_info()['column']} / "
          f"{first_row['btns'].grid_info()['column']}")

    # 「更多设置」默认收起 —— 首页要装得下
    check("更多设置默认收起", not app.frame_more.winfo_ismapped())
    app.var_more.set(True)
    app._toggle_more()
    pump(root, 300)
    check("点开「更多设置」能展开", app.frame_more.winfo_ismapped())
    app.var_more.set(False)
    app._toggle_more()
    pump(root, 300)
    check("再点一次收回去", not app.frame_more.winfo_ismapped())

    # 准备一份数据
    app.set_account("1243.14")
    app.txt_data.insert("1.0", "订单号\t商品类别\t金额\nTX26W008\t014\t160027")
    app.on_parse()
    pump(root, 400)

    # ---------- ★ 来源切换（修过的 bug） ----------
    print("\n【2】来源切换必须真的生效")
    order = next(it for it in app.assist_rows if it["name"].get() == "订单号")

    check("「来自数据」时固定值输入框是禁用的",
          state_of(order["value_entry"]) == "disabled",
          state_of(order["value_entry"]))

    order["mode"].set(engine.MODE_FIXED)
    pump(root, 600)
    check("切到「固定值」后输入框立刻可以填（旧版这里是灰的）",
          state_of(order["value_entry"]) == "normal",
          state_of(order["value_entry"]))
    check("「列对应」里不再有「订单号」",
          "订单号" not in app._field_names(),
          str(app._field_names()))

    order["value"].set("TX-99")
    pump(root, 600)
    spec, _ = app._collect()
    got = [(a.name, a.mode, a.value) for a in spec.normalized_assists()]
    check("填进去的固定值能被读到",
          ("订单号", "fixed", "TX-99") in got, str(got))

    # 切回来
    order["mode"].set(engine.MODE_DATA)
    pump(root, 600)
    check("切回「来自数据」后输入框又禁用",
          state_of(order["value_entry"]) == "disabled",
          state_of(order["value_entry"]))
    check("「列对应」里又有「订单号」了",
          "订单号" in app._field_names(),
          str(app._field_names()))

    # ---------- 实时序列 ----------
    print("\n【3】实时序列（改了就要看得见）")

    def seq():
        return app.lbl_seq.cget("text")

    check("改科目会立刻反映到序列上", "1243.14" in seq(), seq()[:60])

    # 「录哪一边」开关已删：贷方就是列表里的一行「Enter ×1」
    credit_step = app.add_key_step("enter", 1, "跨过借方金额栏")
    pump(root, 500)
    check("加一行「Enter ×1（跨过借方金额栏）」后序列能看见它",
          "跨过借方金额栏" in seq(), seq()[-60:])

    # 数量现在也是普通步骤：加一个「产品数量」再补两下回车
    app.add_assist(engine.QTY_FIELD)
    app.move_assist(app.assist_rows[-1], -1)
    pump(root, 400)
    check("加了「产品数量」步骤后，序列里出现它",
          "产品数量" in seq(), seq()[-80:])

    # 用户自己加一个 Enter ×3，序列上的次数必须跟着变
    key3 = app.add_key_step("enter", 3, "试一下")
    pump(root, 600)
    check("新增「Enter ×3」后序列出现 ×3",
          "×3" in seq(), seq()[-80:])
    app.del_assist(key3)
    app.del_assist(credit_step)
    pump(root, 400)
    check("删掉那一步后序列里就没有「跨过」了",
          "跨过" not in seq(), seq()[-60:])

    # ---------- 预览表格 ----------
    print("\n【4】预览表格")
    cols = list(app.tree["columns"])
    check("表格列 = 步骤里的字段（金额也在里面）",
          "客户号" in cols and "订单号" in cols and engine.MONEY_FIELD in cols,
          str(cols))
    check("预览表格里有数据行", len(app.tree.get_children()) == 1,
          str(len(app.tree.get_children())))

    # ---------- 边界：构造期间的各种刷新不能崩 ----------
    print("\n【5】边界情况")
    try:
        app.del_assist(app.assist_rows[3] if len(app.assist_rows) > 3
                       else app.assist_rows[-1])
        pump(root, 300)
        check("删掉一项不会崩", True)
    except Exception as e:
        check("删掉一项不会崩", False, repr(e))

    try:
        app.add_assist("部门", "data", "", True)
        app.move_assist(app.assist_rows[-1], -1)
        pump(root, 300)
        check("新增 + 上移一项不会崩", True)
    except Exception as e:
        check("新增 + 上移一项不会崩", False, repr(e))

    # ---------- 按键步骤 ----------
    print("\n【6】按键步骤（用户自己加的）")
    before = len(app.assist_rows)
    key_row = app.add_key_step("enter", 2, "跳过单位、汇率")
    pump(root, 400)
    check("能新增一个「按键」步骤", len(app.assist_rows) == before + 1)
    check("类型显示为「按键」", key_row["kind"].get() == gui.KIND_KEY,
          key_row["kind"].get())
    check("按键步骤不进入「列对应」", "Enter" not in app._field_names(),
          str(app._field_names()))

    spec2, _ = app._collect()
    steps2 = spec2.normalized_steps()
    check("读回来的步骤里含 KeyStep",
          any(isinstance(s, engine.KeyStep) for s in steps2),
          str([type(s).__name__ for s in steps2]))
    ks = [s for s in steps2 if isinstance(s, engine.KeyStep)]
    check("按键次数和备注都读对了",
          bool(ks) and ks[-1].times == 2 and ks[-1].note == "跳过单位、汇率",
          str(ks[-1]) if ks else "(没有)")

    # 把第一行从「录入数据」切成「按键」，中间那块控件要跟着换
    first = app.assist_rows[0]
    first["kind"].set(gui.KIND_KEY)
    app._on_kind_selected(first)
    pump(root, 400)
    check("切到「按键」后，字段那块控件收起来了",
          not first["box_field"].winfo_ismapped(),
          str(first["box_field"].winfo_ismapped()))
    check("切到「按键」后，按键那块控件显示出来",
          first["box_key"].winfo_ismapped(),
          str(first["box_key"].winfo_ismapped()))

    first["kind"].set(gui.KIND_FIELD)
    app._on_kind_selected(first)
    pump(root, 400)
    check("切回「录入数据」后，控件换回来",
          first["box_field"].winfo_ismapped())

    # 删掉刚加的那一行，别影响后面的断言
    app.del_assist(key_row)
    pump(root, 300)

    # ---------- 模板：存 / 载入 / 删 ----------
    print("\n【7】模板保存与载入")
    import tempfile
    import shutil
    import templates as TPL

    tmp_tpl = tempfile.mkdtemp(prefix="kd_gui_tpl_")
    orig_app_dir = TPL.app_dir
    TPL.app_dir = lambda: tmp_tpl          # 别写到真正的模板目录里去
    orig_ask = gui.messagebox.askyesno
    gui.messagebox.askyesno = lambda *a, **k: True
    try:
        app.set_account("1243.05")
        k2 = app.add_key_step("enter", 2, "跳过单位、汇率")
        pump(root, 400)

        spec_before, _ = app._collect()
        acts_before = engine.build_actions(spec_before, {"订单号": "a", "金额": "1"})

        app.var_tpl.set("测试模板")
        app.on_save_template()
        pump(root, 300)
        check("保存后模板列表里有它", "测试模板" in TPL.list_templates(),
              str(TPL.list_templates()))

        # 把界面改乱，再载回来
        app.set_account("9999.99")
        first = app.assist_rows[0]
        first["kind"].set(gui.KIND_KEY)
        app._on_kind_selected(first)
        pump(root, 300)

        app.var_tpl.set("测试模板")
        app.on_load_template()
        pump(root, 500)

        spec_after, _ = app._collect()
        acts_after = engine.build_actions(spec_after, {"订单号": "a", "金额": "1"})
        check("载入后按键序列与保存时完全一致",
              acts_after == acts_before,
              f"{len(acts_before)} vs {len(acts_after)}")
        check("载入后科目恢复", app.get_account() == "1243.05",
              app.get_account())
        check("载入后步骤行数也对",
              len(app.assist_rows) == len(spec_before.normalized_steps()),
              f"{len(app.assist_rows)} vs {len(spec_before.normalized_steps())}")

        app.on_delete_template()
        pump(root, 300)
        check("删除后列表里没有了", "测试模板" not in TPL.list_templates(),
              str(TPL.list_templates()))
    finally:
        TPL.app_dir = orig_app_dir
        gui.messagebox.askyesno = orig_ask
        shutil.rmtree(tmp_tpl, ignore_errors=True)

    # ---------- 左栏能不能滚动 ----------
    print("\n【8】左栏滚动（步骤多了要能翻到下面）")
    cv = app.left_canvas
    root.update()

    # 多塞几行，确保内容一定超过可视高度
    filler = [app.add_key_step("tab", 1, f"填充{i}") for i in range(10)]
    pump(root, 500)
    root.update()

    bbox = cv.bbox("all")
    check("内容高度确实超过了可视区",
          bool(bbox) and bbox[3] > cv.winfo_height(),
          f"内容 {bbox[3] if bbox else '?'} / 可视 {cv.winfo_height()}")
    check("滚动区域已经设置好",
          str(cv.cget("scrollregion")) != "",
          str(cv.cget("scrollregion")))

    before = cv.yview()[0]
    cv.yview_scroll(5, "units")
    root.update()
    check("能往下滚（yview 起点变小或位置前移）",
          cv.yview()[0] != before, f"{before:.3f} -> {cv.yview()[0]:.3f}")

    for it in filler:
        app.del_assist(it)
    pump(root, 400)

    # ---------- 可拖拽分隔条 ----------
    print("\n【13】左右分隔条：宽度联动 + 边界")
    sp = getattr(app, "splitter", None)
    check("分隔条命中区是 10px（不是被挤成 2px）",
          sp.winfo_width() >= 8, str(sp.winfo_width()))
    check("分隔条在两栏之间（第 1 列）",
          sp is not None and sp.grid_info()["column"] == 1,
          str(sp.grid_info() if sp is not None else None))
    check("右栏挪到了第 2 列",
          app.right_panel.grid_info()["column"] == 2)

    root.update()
    w0 = app._left_w
    r0 = app.right_panel.winfo_width()
    lo, hi = app._split_bounds()
    check("边界合理：左栏最小不低于内容、左栏最大要给右栏留 420",
          lo >= 560 and hi >= lo, f"[{lo}, {hi}]")

    # 模拟拖到很大
    app.splitter._active = True
    app.splitter._base_w = w0
    app._split_by(5000)
    pump(root, 400)
    w_big = app._left_w
    check("往右拖：左栏不会超过上限", w_big <= hi, f"{w_big} <= {hi}")
    app.splitter._active = False
    app._split_commit()
    pump(root, 300)

    # 模拟拖到很小
    app.splitter._active = True
    app.splitter._base_w = w_big
    app._split_by(-9000)
    pump(root, 400)
    w_small = app._left_w
    check("往左拖：左栏不会小于内容需要", w_small >= lo, f"{w_small} >= {lo}")
    app.splitter._active = False
    app._split_commit()
    pump(root, 300)
    r1 = app.right_panel.winfo_width()
    check("两栏联动：总宽基本不变",
          abs((w0 + r0) - (w_small + r1)) < 30,
          f"前 {w0 + r0} / 后 {w_small + r1}")

    # ★ 行内控件必须跟着变宽 —— 只让行容器变宽会在右边留一大片空白
    #   先主动拖到上限（前面的断言可能已经把它拖到最小）
    app.splitter._active = True
    app.splitter._base_w = app._left_w
    app._split_by(5000)
    pump(root, 500)
    app.splitter._active = False
    app._split_commit()
    pump(root, 400)

    def widths(item):
        box = item["box_field"] if item["kind"].get() == gui.KIND_FIELD else item["box_key"]
        return sorted(w.winfo_width() for w in box.winfo_children())

    w_field_big = widths(app.assist_rows[0])[-1]
    w_key_big = widths(app.assist_rows[1])[-1]
    check("变宽后：值输入框跟着变宽（不是留白）",
          w_field_big > 150, str(w_field_big))
    check("变宽后：备注框也跟着变宽",
          w_key_big > 220, str(w_key_big))

    app.splitter._active = True
    app.splitter._base_w = app._left_w
    app._split_by(-9000)
    pump(root, 500)
    app.splitter._active = False
    app._split_commit()
    pump(root, 400)
    w_field_small = widths(app.assist_rows[0])[-1]
    check("变窄后：值输入框跟着缩回去",
          w_field_small < w_field_big - 40, f"{w_field_big} -> {w_field_small}")

    check("拖过之后记下了比例", getattr(app, "_split_ratio", None) is not None)
    app._split_reset()
    pump(root, 300)
    check("双击重置后回到自动比例", getattr(app, "_split_ratio", None) is None)

    # 主题切换时分隔条也跟着换色（不会留白线）
    app.apply_theme("dark")
    pump(root, 300)
    check("分隔条跟随暗色主题", sp.line.cget("background") == app.pal["border"],
          sp.line.cget("background"))
    app.apply_theme()
    pump(root, 300)

    # ---------- 拖动窗口的性能：事件要合并 ----------
    print("\n【11】拖动窗口：不要每帧都重排")
    calls = []
    orig = app._sync_left_width

    def spy(w=None):
        calls.append(w)

    app._sync_left_width = spy

    class _E:
        pass

    for wdt in (1200, 1210, 1230, 1260, 1300):
        e = _E()
        e.widget = app.root
        e.width = wdt
        app._on_root_configure(e)
    pump(root, 60)
    mid = len(calls)
    pump(root, 400)
    app._sync_left_width = orig
    check("拖动中的多次事件被合并（拖动期间 0 次、停手后 1 次）",
          mid == 0 and len(calls) == 1, f"拖动中 {mid} 次 / 最终 {len(calls)} 次")

    # ---------- 整体等比缩放 ----------
    print("\n【12】窗口缩放：子控件按统一比例跟着变")
    import tkinter.font as _tf
    check("命名字体已建立（缩放的前提）",
          _tf.nametofont(gui.FONT_UI).cget("size") == 10,
          str(_tf.nametofont(gui.FONT_UI).cget("size")))
    check("没有残留的'暂停渲染左栏'逻辑",
          not hasattr(app, "_ghost_stage") and not hasattr(app, "_stage"),
          str(hasattr(app, "_ghost_stage")))

    app._apply_scale(1.3)
    pump(root, 400)
    check("字号按 1.3 倍放大",
          _tf.nametofont(gui.FONT_UI).cget("size") == 13,
          str(_tf.nametofont(gui.FONT_UI).cget("size")))
    toggles = [w for w in app.assist_rows[0]["box_field"].winfo_children()
               if w.__class__.__name__ == "ToggleSwitch"]
    check("自绘开关的几何尺寸也跟着放大",
          toggles and toggles[0].winfo_width() >= 100,
          str([w.winfo_width() for w in toggles]))
    check("卡片内边距跟随缩放",
          app.frame_assist.master.master.pad_x >= 16,
          str(app.frame_assist.master.master.pad_x))

    app._apply_scale(1.0)
    pump(root, 400)
    check("缩回基准后字号复原",
          _tf.nametofont(gui.FONT_UI).cget("size") == 10,
          str(_tf.nametofont(gui.FONT_UI).cget("size")))

    # ---------- 左栏宽度自适应 ----------
    print("\n【9】左栏宽度：跟着内容走，也跟着窗口走")
    root.update()
    need = app.left_inner.winfo_reqwidth()
    w1 = int(app.root.grid_columnconfigure(0)["minsize"])
    check("左栏宽度不小于内容实际需要的宽度（否则会裁控件）",
          w1 >= need, f"列宽 {w1} / 需要 {need}")

    w_narrow = app._left_width_for(1000)      # 小窗口：由内容宽度托底
    w_mid = app._left_width_for(2000)         # 大窗口：由 36% 决定
    w_wide = app._left_width_for(2400)
    check("窗口变大，左栏跟着变宽（不死守一个数）",
          w_narrow < w_mid < w_wide, f"{w_narrow} / {w_mid} / {w_wide}")
    check("窗口再小也不窄于内容需要（否则裁控件）",
          w_narrow >= need, f"{w_narrow} / 需要 {need}")
    check("左栏有上限，不会吃光整个窗口", w_wide <= 1000, str(w_wide))
    check("右栏至少留 420", 2400 - w_wide >= 420, str(2400 - w_wide))

    # ---------- 开关 / 主题 / 滚轮 ----------
    print("\n【10】小写开关、主题切换、滚轮归属")
    row0 = app.assist_rows[0]
    tws = [w for w in row0["box_field"].winfo_children()
           if w.__class__.__name__ == "ToggleSwitch"]
    check("「小写」是自绘开关，不再是勾选框", len(tws) == 1, str(len(tws)))
    if tws:
        tw = tws[0]
        before = row0["lower"].get()
        tw._toggle()
        pump(root, 400)
        spec_y, _ = app._collect()
        got = [a for a in spec_y.normalized_assists()
               if a.name == row0["name"].get()][0].lower
        check("点一下开关：界面值、配置值一起变（显示与行为一致）",
              row0["lower"].get() == (not before) and got == row0["lower"].get(),
              f"{before} -> {row0['lower'].get()} / 配置 {got}")
        text_items = [i for i in tw.find_all() if tw.type(i) == "text"]
        label = tw.itemcget(text_items[-1], "text") if text_items else ""
        check("开关上写的是「小写 / 原样」，不是符号",
              label in ("小写", "原样"), label)
        tw._toggle()
        pump(root, 300)

    app.apply_theme("dark")
    pump(root, 400)
    check("切到暗色：底色令牌变了", app.pal["bg"] == "#141414", app.pal["bg"])
    check("切换按钮文字反过来（显示「浅色」）",
          "浅色" in app.btn_theme.cget("text"), app.btn_theme.cget("text"))
    check("暗色下输入框文字仍可读（不是深底深字）",
          app.pal["text"] != app.pal["field"], f'{app.pal["text"]} / {app.pal["field"]}')
    app.apply_theme()
    pump(root, 400)
    check("再点一次切回浅色", app.pal["bg"] == "#f0f2f5", app.pal["bg"])

    sps = [w for w in app.assist_rows[1]["box_key"].winfo_children()
           if w.__class__.__name__ == "Stepper"]
    check("次数是自绘步进器", len(sps) == 1, str(len(sps)))
    if sps:
        stp = sps[0]
        check("步进器不再响应滚轮（该功能已删）",
              stp.bind("<MouseWheel>") == "", repr(stp.bind("<MouseWheel>")))
        v0 = stp._value()
        stp._set(v0 + 1)
        check("点 +/- 仍能改数值", stp._value() == v0 + 1, str(stp._value()))
        stp.var.set(str(v0))
        stp.repaint()

    check("下拉框禁用了「滚轮切换选项」",
          bool(app.cmb_tpl.bind("<MouseWheel>")),
          repr(app.cmb_tpl.bind("<MouseWheel>")))

    root.destroy()

    print("=" * 60)
    if failed:
        print(f"共 {failed} 项不符。")
        return 1
    print("全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
