# -*- coding: utf-8 -*-
"""
引擎回归测试
============
1) 按键序列：断言三个凭证生成的序列与 main.py / main_1.py / main_2.py 逐键一致
2) 粘贴解析：三种格式（Python 列表 / Excel 制表符 / CSV）都要认得出
3) 列对应猜测

不按键、不连金蝶、不需要 pydirectinput。

    python tests/test_engine.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine                                                  # noqa: E402


# ============================================================
# 1. 按键序列
# ============================================================
ROW = {"订单号": "test0001", "商品类别": "014",
       engine.QTY_FIELD: "1000", engine.MONEY_FIELD: "9999.99"}

_E = engine.KeyStep("enter", 1)
_E2 = engine.KeyStep("enter", 2)
_L = engine.KeyStep("left", 1)


def _f(name, mode="data", value="", lower=False):
    return engine.AssistField(name, mode, value, lower)


# ★ 2026-11-28 起按键全部显式（不再有"每个字段后自动补回车"），
#   所以这里的配置要把每一下回车都写出来 —— 展开后的动作序列与原来逐键一致，
#   正好用来证明"只是把隐藏动作摆到明面上，行为没变"。
SPECS = {
    # main.py：只挂订单号、没有数量栏
    "main.py": (
        engine.VoucherSpec(account="4101.01.08",
                           assists=[_f("订单号"), _E,
                                    _f(engine.MONEY_FIELD), _E]),
        [
            ("type", "..", "cell"), ("enter", "", "field"),
            ("type", "4101.01.08", "cell"), ("enter", "", "field"),
            ("type", "test0001", "cell"), ("enter", "", "field"),
            ("type", "9999.99", "cell"), ("enter", "", "field"),
        ],
    ),
    # main_1.py：订单号 + 类别，有数量栏
    "main_1.py": (
        engine.VoucherSpec(account="1243.05",
                           assists=[_f("订单号"), _E,
                                    _f("商品类别"), _E, _E2,
                                    _f(engine.QTY_FIELD), _E,
                                    _f(engine.MONEY_FIELD), _E,
                                    _E, _L]),
        [
            ("type", "..", "cell"), ("enter", "", "field"),
            ("type", "1243.05", "cell"), ("enter", "", "field"),
            ("type", "test0001", "cell"), ("enter", "", "field"),
            ("type", "014", "cell"), ("enter", "", "field"),
            ("enter", "", "field"), ("enter", "", "field"),
            ("type", "1000", "cell"), ("enter", "", "field"),
            ("type", "9999.99", "cell"), ("enter", "", "field"),
            ("enter", "", "field"), ("left", "", "cell"),
        ],
    ),
    # main_2.py：客户号（固定 01.01）+ 订单号 + 类别，有数量栏
    "main_2.py": (
        engine.VoucherSpec(account="1243.14",
                           assists=[_f("客户号", "fixed", "01.01"), _E,
                                    _f("订单号"), _E,
                                    _f("商品类别"), _E, _E2,
                                    _f(engine.QTY_FIELD), _E,
                                    _f(engine.MONEY_FIELD), _E,
                                    _E, _L]),
        [
            ("type", "..", "cell"), ("enter", "", "field"),
            ("type", "1243.14", "cell"), ("enter", "", "field"),
            ("type", "01.01", "cell"), ("enter", "", "field"),
            ("type", "test0001", "cell"), ("enter", "", "field"),
            ("type", "014", "cell"), ("enter", "", "field"),
            ("enter", "", "field"), ("enter", "", "field"),
            ("type", "1000", "cell"), ("enter", "", "field"),
            ("type", "9999.99", "cell"), ("enter", "", "field"),
            ("enter", "", "field"), ("left", "", "cell"),
        ],
    ),
}


def test_key_sequences() -> int:
    print("【1】按键序列")
    failed = 0
    for name, (spec, expect) in SPECS.items():
        got = engine.build_actions(spec, ROW)
        if got == expect:
            print(f"    [通过] {name:<10} {len(got):>2} 个动作，逐键一致")
            continue
        failed += 1
        print(f"    [不符] {name}")
        for i in range(max(len(got), len(expect))):
            a = got[i] if i < len(got) else "(缺)"
            b = expect[i] if i < len(expect) else "(多)"
            print(f"        {'  ' if a == b else '->'} {i + 1:>2}. 实际 {a}  期望 {b}")
    return failed


# ============================================================
# 2. 粘贴解析
# ============================================================
LIST_TEXT = """['258106S', '258156', '268009']
['001', '001', '002']
['1055', '216', '6521']
['7885.27', '1614.65', '51613.35']"""

TSV_TEXT = "订单号\t类别\t数量\t金额\n258106S\t001\t1055\t7885.27\n258156\t001\t216\t1614.65"

CSV_TEXT = "258106S,001,1055,7885.27\n258156,001,216,1614.65"

TSV_NO_HEADER = "258106S\t001\t1055\t7885.27\n258156\t001\t216\t1614.65"

# 逐列粘贴：每列之间空一行（对应「从 Excel 一列一列复制」的用法）
BLOCK_TEXT = "\n".join([
    "258106S", "258156", "268009",
    "", "001", "001", "002",
    "", "1055", "216", "6521",
    "", "7885.27", "1614.65", "51613.35",
])

# 单列竖排：完全没有分隔符 —— 应当报错，并给出能照着做的提示
SINGLE_COLUMN = "258106S\n258156\n268009"

# 逐列粘在一起、但中间没留空行 —— 无法切分，应当报错
BLOCK_NO_GAP = "258106S\n258156\n001\n001\n1055\n216"

# 逐列粘贴、但各列长度不同 —— 应当报错
BLOCK_UNEVEN = "a\nb\nc\n\nx\ny"


def test_parse() -> int:
    print("\n【2】粘贴解析")
    failed = 0

    cases = [
        ("Python 列表（data_switch 输出）", LIST_TEXT, 4, 3, ["列1", "列2", "列3", "列4"]),
        ("Excel 复制（带表头）", TSV_TEXT, 4, 2, ["订单号", "类别", "数量", "金额"]),
        ("CSV", CSV_TEXT, 4, 2, ["列1", "列2", "列3", "列4"]),
        ("Excel 复制（无表头）", TSV_NO_HEADER, 4, 2, ["列1", "列2", "列3", "列4"]),
        ("逐列粘贴（空行隔开）", BLOCK_TEXT, 4, 3, ["列1", "列2", "列3", "列4"]),
    ]

    for label, text, ncol, nrow, expect_cols in cases:
        try:
            cols, rows = engine.parse_pasted(text)
        except ValueError as e:
            failed += 1
            print(f"    [失败] {label}：{e}")
            continue
        if len(cols) == ncol and len(rows) == nrow and cols == expect_cols:
            print(f"    [通过] {label:<26} {nrow} 行 × {ncol} 列  列名 {cols}")
        else:
            failed += 1
            print(f"    [不符] {label}：得到 {len(rows)} 行 × {len(cols)} 列 {cols}")

    # 该报错的要报错（并且提示要能照着做）
    for label, text in [
        ("空文本", "   \n  "),
        ("逐列长度不一致", BLOCK_UNEVEN),
    ]:
        try:
            engine.parse_pasted(text)
            failed += 1
            print(f"    [不符] {label}：本该报错，却解析成功了")
        except ValueError as e:
            print(f"    [通过] {label:<22} 报错：{str(e).splitlines()[0][:36]}")

    # ★ 2026-11-28 改了：没有分隔符不再报错，而是认成单独一列「列1」。
    #   只从 Excel 复制一列是完全合理的用法，以前直接拒收太粗暴。
    for label, text, want_rows in [
        ("单列竖排（无分隔符）", SINGLE_COLUMN, 3),
        ("逐列粘连（没留空行）", BLOCK_NO_GAP, 6),
    ]:
        try:
            names, rows = engine.parse_pasted(text)
            if names == ["列1"] and len(rows) == want_rows:
                print(f"    [通过] {label:<22} 认成 1 列（列1），{want_rows} 行")
            else:
                failed += 1
                print(f"    [不符] {label}：得到 {names} / {len(rows)} 行")
        except ValueError as e:
            failed += 1
            print(f"    [不符] {label}：本该认成单列，却报错（{e}）")

    return failed


# ============================================================
# 3. 列对应
# ============================================================
def test_mapping() -> int:
    print("\n【3】列对应自动猜测")
    failed = 0

    names = ["订单号", "商品类别", engine.QTY_FIELD, engine.MONEY_FIELD]
    cols4 = ["列1", "列2", "列3", "列4"]

    g4 = engine.guess_mapping(cols4, names)
    if g4 == dict(zip(cols4, names)):
        print("    [通过] 4 列 -> 订单号 / 商品类别 / 产品数量 / 金额")
    else:
        failed += 1
        print(f"    [不符] 4 列猜成 {g4}")

    names5 = ["客户号"] + names
    g5 = engine.guess_mapping(["a", "b", "c", "d", "e"], names5)
    if list(g5.values()) == names5:
        print("    [通过] 5 列 -> 客户号 / 订单号 / 商品类别 / 产品数量 / 金额")
    else:
        failed += 1
        print(f"    [不符] 5 列猜成 {g5}")

    g6 = engine.guess_mapping(cols4 + ["列5"], names)
    if g6["列5"] == "":
        print("    [通过] 多出来的列标成空（界面上显示「不使用」）")
    else:
        failed += 1
        print(f"    [不符] 多出来的列猜成 {g6['列5']!r}")

    # ★ 按列名认：列名和字段同名时，不受"字段比列多"的影响
    #   （这一条防的是静默错位：金额那列被当成辅助核算项目）
    cols_named = ["订单号", "类别", "订单数量", "合计"]
    names5 = ["订单号", "商品类别", engine.QTY_FIELD, engine.MONEY_FIELD]
    g7 = engine.guess_mapping(cols_named, names5)
    if g7 == {"订单号": "订单号", "类别": "商品类别",
              "订单数量": engine.QTY_FIELD, "合计": engine.MONEY_FIELD}:
        print("    [通过] 按列名+别名认（类别→商品类别、订单数量→产品数量、合计→金额）")
    else:
        failed += 1
        print(f"    [不符] 按列名认失败：{g7}")

    #   字段比列多一个时，也不该把「金额」那列错认成辅助核算项目
    cols3 = ["订单号", "商品类别", "金额"]
    names4 = ["订单号", "商品类别", "项目号", engine.MONEY_FIELD]
    g8 = engine.guess_mapping(cols3, names4)
    if g8["金额"] == engine.MONEY_FIELD and "项目号" not in g8.values():
        print("    [通过] 字段比列多时，「金额」列仍正确归给金额")
    else:
        failed += 1
        print(f"    [不符] 金额列被错认：{g8}")

    rows = engine.apply_mapping(
        [{"列1": "A", "列2": "B", "列3": "", "列4": "12.3"}],
        {"列1": "订单号", "列2": "商品类别", "列3": "", "列4": engine.MONEY_FIELD})
    if rows == [{"订单号": "A", "商品类别": "B", engine.MONEY_FIELD: "12.3"}]:
        print("    [通过] 标记为「不使用」的列被正确忽略")
    else:
        failed += 1
        print(f"    [不符] 映射结果为 {rows}")

    return failed


# ============================================================
# 4. 配置校验
# ============================================================
def test_validate() -> int:
    print("\n【4】配置校验")
    failed = 0
    A = engine.AssistField
    rows = [{"订单号": "A", engine.MONEY_FIELD: "1.00"}]

    checks = [
        # ★ 科目代码不是必填：领料单这类单据没有科目栏，不该拦
        ("没有科目代码栏的单据",
         engine.VoucherSpec(account="", assists=[A("订单号")]), False),
        ("科目代码行存在但值为空",
         engine.VoucherSpec(account="",
                            assists=[A(engine.ACCOUNT_FIELD, "fixed", ""),
                                     A("订单号")]), True),
        ("一个辅助核算都没加",
         engine.VoucherSpec(account="4101", assists=[]), True),
        ("固定值为空",
         engine.VoucherSpec(account="4101", assists=[A("客户号", "fixed", "  ")]), True),
        ("项目名为空",
         engine.VoucherSpec(account="4101", assists=[A("   ")]), True),
        ("项目名重复",
         engine.VoucherSpec(account="4101", assists=[A("订单号"), A("订单号")]), True),
        # ★ 2026-11-28 起「金额」不再是保留名，它就是普通步骤
        ("金额也能当普通步骤",
         engine.VoucherSpec(account="4101", assists=[A(engine.MONEY_FIELD)]), False),
        ("勾了数据里没有的列",
         engine.VoucherSpec(account="4101", assists=[A("部门")]), True),
        ("正常配置",
         engine.VoucherSpec(account="4101.01.08", assists=[A("订单号")]), False),
    ]

    for label, spec, should_fail in checks:
        try:
            spec.validate(rows)
            got_fail = False
        except ValueError:
            got_fail = True
        if got_fail == should_fail:
            print(f"    [通过] {label}")
        else:
            failed += 1
            print(f"    [不符] {label}：期望{'报错' if should_fail else '通过'}")

    # 金额为空要抓出来（要把金额加成步骤才算"要录金额"）
    try:
        engine.VoucherSpec(
            account="4101",
            assists=[A("订单号"), A(engine.MONEY_FIELD)]).validate(
            [{"订单号": "A", engine.MONEY_FIELD: ""}])
        failed += 1
        print("    [不符] 金额为空：本该报错")
    except ValueError:
        print("    [通过] 金额为空：正确报错")

    # 没有加金额步骤时，数据里没金额也不该报错（领料单这类单据没有金额栏）
    try:
        engine.VoucherSpec(account="4101",
                           assists=[A("订单号")]).validate([{"订单号": "A"}])
        print("    [通过] 不录金额的配置：不再强制要求金额列")
    except ValueError as e:
        failed += 1
        print(f"    [不符] 不录金额反而报错：{e}")

    return failed


# ============================================================
# 5. 自定义辅助核算项目（本轮新增的重点）
# ============================================================
def test_custom_assists() -> int:
    print("\n【5】自定义辅助核算项目")
    failed = 0
    A = engine.AssistField

    # 一个「超出预期」的科目：部门 + 客户号（固定）+ 项目号
    spec = engine.VoucherSpec(
        account="6602.01",
        assists=[A("部门"), _E, A("客户号", "fixed", "01.01"), _E, A("项目号"), _E,
                 A(engine.MONEY_FIELD), _E],
    )
    row = {"部门": "生产部", "项目号": "P-2026-07", engine.MONEY_FIELD: "1234.56"}

    got = engine.build_actions(spec, row)
    expect = [
        ("type", "..", "cell"), ("enter", "", "field"),
        ("type", "6602.01", "cell"), ("enter", "", "field"),
        ("type", "生产部", "cell"), ("enter", "", "field"),
        ("type", "01.01", "cell"), ("enter", "", "field"),
        ("type", "P-2026-07", "cell"), ("enter", "", "field"),
        ("type", "1234.56", "cell"), ("enter", "", "field"),
    ]
    if got == expect:
        print("    [通过] 自定义项目（部门 / 客户号 / 项目号）按列表顺序录入")
    else:
        failed += 1
        print("    [不符] 序列不对：")
        for i in range(max(len(got), len(expect))):
            a = got[i] if i < len(got) else "(缺)"
            b = expect[i] if i < len(expect) else "(多)"
            print(f"        {'  ' if a == b else '->'} {i + 1:>2}. 实际 {a}  期望 {b}")

    # 调换顺序后，录入顺序必须跟着变
    reord = engine.VoucherSpec(account="1",
                               assists=[A("部门"), A("项目号"), _E])
    reord.assists = [reord.assists[1], reord.assists[2], reord.assists[0]]
    typed2 = [a[1] for a in engine.build_actions(reord, row) if a[0] == "type"]
    # typed2[0] 是摘要 '..'，typed2[1] 是科目（都是自动补的），之后是字段
    if typed2[2:] == ["P-2026-07", "生产部"]:
        print("    [通过] 调整顺序后，录入顺序同步改变")
    else:
        failed += 1
        print(f"    [不符] 调序后得到 {typed2[2:]}")

    # 没有数量栏时，不该出现收尾的 ←（现在收尾也是显式步骤，没加就没有）
    solo = engine.VoucherSpec(account="1", assists=[A("部门")])
    if not any(a[0] == "left" for a in engine.build_actions(solo, row)):
        print("    [通过] 没加 ← 步骤就不产生收尾按键")
    else:
        failed += 1
        print("    [不符] 没加 ← 却出现了收尾按键")

    # 空项目名会被过滤掉（界面上留了空行也不影响）
    spaced = engine.VoucherSpec(account="1", assists=[A("部门"), A(""), A("项目号")])
    if [a.name for a in spaced.normalized_assists() if a.name] == ["部门", "项目号"]:
        print("    [通过] 界面上的空行不影响录入")
    else:
        failed += 1
        print("    [不符] 空行处理有误")

    return failed


# ============================================================
# 6. 借贷方向
# ============================================================
def test_side() -> int:
    """
    「贷方」现在是显式步骤，不再是隐藏行为。

    2026-11-28 之前：选「贷方」→ 程序偷偷在金额前插一次回车。
    现在：「录哪一边」开关删了，贷方就是列表里的一行「Enter ×1」。

    这个测试盯两件事：
      1. side 字段不再产生任何额外按键（否则又是隐藏行为）
      2. 显式写那一步时，位置必须正好在「金额」之前
    """
    print("\n【6】贷方：靠显式步骤，不再靠隐藏开关")
    failed = 0
    A = engine.AssistField

    base = dict(account="4101.01.08",
                assists=[A("订单号"), _E, A(engine.MONEY_FIELD), _E])
    debit = engine.build_actions(engine.VoucherSpec(**base), ROW)

    credit_flag = engine.build_actions(
        engine.VoucherSpec(side=engine.SIDE_CREDIT, **base), ROW)
    if credit_flag == debit:
        print("    [通过] side=贷方 不再产生额外按键（隐藏行为已删除）")
    else:
        failed += 1
        print(f"    [不符] side=贷方 多出 {len(credit_flag) - len(debit)} 个动作")

    steps = list(base["assists"])
    mi = next(k for k, s in enumerate(steps)
              if isinstance(s, engine.AssistField) and s.name == engine.MONEY_FIELD)
    explicit = engine.VoucherSpec(
        account=base["account"],
        assists=steps[:mi] + [engine.KeyStep("enter", 1, "跨过借方金额栏")] + steps[mi:])
    acts = engine.build_actions(explicit, ROW)

    money_i = next(i for i, a in enumerate(acts) if a == ("type", "9999.99", "cell"))
    if acts[money_i - 1] == ("enter", "", "field") and len(acts) == len(debit) + 1:
        print("    [通过] 显式那一步落在「金额」之前，且只多 1 个动作")
    else:
        failed += 1
        print(f"    [不符] 位置不对：金额前是 {acts[money_i - 1]}")

    txt = engine.sequence_text(explicit, ROW)
    if "跨过借方金额栏" in txt:
        print("    [通过] 预览里能看到「跨过借方金额栏」这句备注")
    else:
        failed += 1
        print(f"    [不符] 预览里没有这一步：{txt}")

    return failed


# ============================================================
# 6.5 科目代码：既是老字段，也能当普通步骤
# ============================================================
def test_account_step() -> int:
    """
    2026-11-28：界面上那个 ① 科目代码 输入框删了，科目改成步骤列表的第一行。
    这里盯三件事：
      1. 老配置（只给 account）仍然照旧：科目紧跟在摘要后面
      2. 新配置（步骤里有「科目代码」）只在那一行的位置录一次，不会录两遍
      3. 两处都没有 → 报错，别默默录一张没科目的凭证
    """
    print("\n【6.5】科目代码：可作步骤，也可沿用老写法")
    failed = 0
    A = engine.AssistField

    # 1) 老写法
    old = engine.VoucherSpec(account="4101.01.08",
                             assists=[A("订单号"), _E, A(engine.MONEY_FIELD), _E])
    acts = engine.build_actions(old, ROW)
    check_idx = acts[:4]
    if check_idx == [("type", "..", "cell"), ("enter", "", "field"),
                     ("type", "4101.01.08", "cell"), ("enter", "", "field")]:
        print("    [通过] 老写法：科目紧跟摘要，位置不变")
    else:
        failed += 1
        print(f"    [不符] 老写法序列变了：{check_idx}")

    # 2) 科目当步骤
    new = engine.VoucherSpec(
        assists=[A(engine.ACCOUNT_FIELD, "fixed", "1243.05"), _E,
                 A("订单号"), _E, A(engine.MONEY_FIELD), _E])
    acts2 = engine.build_actions(new, ROW)
    typed = [a[1] for a in acts2 if a[0] == "type"]
    if typed.count("1243.05") == 1 and typed[:2] == ["..", "1243.05"]:
        print("    [通过] 科目当步骤：只在那一行录一次，不会重复")
    else:
        failed += 1
        print(f"    [不符] 科目被录了 {typed.count('1243.05')} 次：{typed[:3]}")

    # 3) 两处都没有 —— 无科目栏的单据（领料单等）应该顺利通过
    try:
        engine.VoucherSpec(assists=[A("订单号"), _E]).validate([ROW])
        print("    [通过] 没有科目栏的单据也能校验通过")
    except ValueError as e:
        failed += 1
        print(f"    [不符] 无科目栏被误拦：{str(e).splitlines()[0][:30]}")

    # 4) 预览里不再单独出现「科目 xxx」这一节
    txt = engine.sequence_text(new, ROW)
    if "摘要「..」" in txt and txt.count("1243.05") == 1:
        print("    [通过] 预览里科目只出现一次（就是那么一步）")
    else:
        failed += 1
        print(f"    [不符] 预览：{txt[:80]}")

    return failed


# ============================================================
# 7. 小写开关
# ============================================================
def test_lowercase() -> int:
    """
    金蝶匹配辅助核算【不区分大小写】（2026-09-22 实测确认），
    所以订单号这类字段可以转小写录入 —— 少按一半的键，
    也躲开 pydirectinput 不支持大写字母那个坑。
    """
    print("\n【7】小写开关")
    failed = 0
    A = engine.AssistField

    row = {"订单号": "258106S", "商品类别": "0014A",
           engine.MONEY_FIELD: "9999.99"}

    # 勾了小写：键进去的应该是小写
    spec = engine.VoucherSpec(account="1243.05",
                              assists=[A("订单号", lower=True), _E,
                                       A("商品类别"), _E,
                                       A(engine.MONEY_FIELD), _E])
    typed = [a[1] for a in engine.build_actions(spec, row) if a[0] == "type"]
    # typed[0] 摘要，typed[1] 科目，typed[2] 订单号，typed[3] 商品类别，typed[-1] 金额
    if typed[2] == "258106s":
        print("    [通过] 订单号勾了「小写」-> 键进去 258106s")
    else:
        failed += 1
        print(f"    [不符] 勾了小写却得到 {typed[2]!r}")

    if typed[3] == "0014A":
        print("    [通过] 没勾「小写」的项目保持原样（0014A 不被改写）")
    else:
        failed += 1
        print(f"    [不符] 未勾小写的项目被改成了 {typed[3]!r}")

    # 固定值也能转小写
    fixed_spec = engine.VoucherSpec(
        account="1", assists=[A("客户号", "fixed", "AbC", True)])
    ftyped = [a[1] for a in engine.build_actions(fixed_spec, row) if a[0] == "type"]
    if ftyped[2] == "abc":
        print("    [通过] 固定值同样受「小写」控制")
    else:
        failed += 1
        print(f"    [不符] 固定值小写失败：{ftyped[2]!r}")

    # 预览里要能看出来会转小写（否则她没法核对）
    txt = engine.sequence_text(spec, row)
    if "258106s" in txt and "（小写）" in txt:
        print("    [通过] 预览显示转小写后的值，并标注「（小写）」")
    else:
        failed += 1
        print(f"    [不符] 预览没体现小写：{txt}")

    # 默认值：订单号默认勾上，其余默认不勾
    defaults = {n: lo for n, _m, _v, lo in engine.DEFAULT_ASSISTS}
    if defaults.get("订单号") is True and defaults.get("商品类别") is False:
        print("    [通过] 默认配置：订单号勾小写，商品类别不勾")
    else:
        failed += 1
        print(f"    [不符] 默认配置有误：{defaults}")

    # ★ 固定值勾了小写：预览必须显示【真正键进去的值】
    #   （旧版这里显示原值 TX-99、实际键进去 tx-99，对不上）
    fs = engine.VoucherSpec(account="1",
                            assists=[A("客户号", "fixed", "TX-99", True)])
    txt_f = engine.sequence_text(fs, row)
    if "tx-99" in txt_f and "TX-99" not in txt_f:
        print("    [通过] 固定值勾小写时，预览显示的是小写后的值")
    else:
        failed += 1
        print(f"    [不符] 固定值预览与实际不符：{txt_f}")

    return failed


# ============================================================
# 8. 自定义按键步骤
# ============================================================
def test_key_steps() -> int:
    """
    用户自己加的「按某个键 N 次」步骤。

    要盯住三件事：
      1. 按键插在正确的位置（字段之后、下一个字段之前）
      2. 它不会混进「列对应」（按键没有数据列）
      3. 危险的键（Delete / F7 …）被白名单挡在外面
    """
    print("\n【8】自定义按键步骤")
    failed = 0
    A = engine.AssistField
    K = engine.KeyStep
    row = {"订单号": "test0001", "商品类别": "014",
           engine.MONEY_FIELD: "9999.99"}

    # ---- 插到两个字段之间 ----
    spec = engine.VoucherSpec(
        account="1243.05",
        assists=[A("订单号"), K("enter", 2, "跳过单位、汇率"), A("商品类别")])
    acts = engine.build_actions(spec, row)

    i_order = next(i for i, a in enumerate(acts) if a == ("type", "test0001", "cell"))
    i_cate = next(i for i, a in enumerate(acts) if a == ("type", "014", "cell"))
    between = acts[i_order + 1:i_cate]

    # ★ 现在没有"自动补回车"了：两字段之间就是用户写的那 2 下，不多不少。
    #   （以前这里是 3 下 —— 1 下自动 + 2 下手动，正是最容易误解的地方）
    if between == [("enter", "", "field")] * 2:
        print("    [通过] Enter ×2 就是 2 下：不再有隐藏的自动回车")
    else:
        failed += 1
        print(f"    [不符] 两字段之间得到 {between}")

    # ---- 其它键走 tap 动作 ----
    spec_tab = engine.VoucherSpec(
        account="1", assists=[A("订单号"), K("tab", 1)])
    tabs = [a for a in engine.build_actions(spec_tab, row) if a[0] == "tap"]
    if tabs == [("tap", "tab", "field")]:
        print("    [通过] Tab 生成 tap 动作（执行时按 tab）")
    else:
        failed += 1
        print(f"    [不符] Tab 生成 {tabs}")

    # ---- 方向键 left 复用原有的 left 动作 ----
    spec_left = engine.VoucherSpec(
        account="1", assists=[A("订单号"), K("left", 2)])
    lefts = [a for a in engine.build_actions(spec_left, row) if a[0] == "left"]
    if len(lefts) == 2:
        print("    [通过] ← 键生成 2 个 left 动作")
    else:
        failed += 1
        print(f"    [不符] ← 生成了 {len(lefts)} 个")

    # ---- 按键不能污染「列对应」 ----
    names = spec.all_field_names()
    if "enter" not in names and "tab" not in names and names[0] == "订单号":
        print("    [通过] 按键步骤不出现在「列对应」里")
    else:
        failed += 1
        print(f"    [不符] 列对应变成 {names}")

    # ---- 预览要看得见 ----
    txt = engine.sequence_text(spec, row)
    if "⌨ 按键 Enter ×2" in txt and "跳过单位、汇率" in txt:
        print("    [通过] 预览标出「⌨ 按键 Enter ×2（跳过单位、汇率）」")
    else:
        failed += 1
        print(f"    [不符] 预览里看不到按键步骤：{txt}")

    # ---- 白名单：危险键必须被挡 ----
    for bad in ("delete", "f7", "f9"):
        try:
            engine.VoucherSpec(account="1",
                               assists=[A("订单号"), K(bad, 1)]).validate([row])
            failed += 1
            print(f"    [不符] 危险键 {bad} 本该被拒绝")
        except ValueError:
            print(f"    [通过] 危险键 {bad} 被白名单挡住")

    # ---- 次数范围 ----
    for n in (0, 11):
        try:
            engine.VoucherSpec(account="1",
                               assists=[A("订单号"), K("enter", n)]).validate([row])
            failed += 1
            print(f"    [不符] 次数 {n} 本该被拒绝")
        except ValueError:
            print(f"    [通过] 次数 {n} 被拒绝（只允许 1~{engine.KEY_MAX_TIMES}）")

    # ---- 只有按键、没有字段：不允许（那等于没录东西） ----
    try:
        engine.VoucherSpec(account="1", assists=[K("enter", 2)]).validate([row])
        failed += 1
        print("    [不符] 全是按键的配置本该被拒")
    except ValueError:
        print("    [通过] 至少要有一个「录入数据」步骤")

    # ---- 老写法（纯字符串）仍然可用 ----
    old = engine.VoucherSpec(account="1", assists=["订单号", "商品类别"])
    if [a.name for a in old.normalized_assists()] == ["订单号", "商品类别"]:
        print("    [通过] 老写法（字符串）仍然有效，向后兼容")
    else:
        failed += 1
        print("    [不符] 字符串快捷写法失效了")

    return failed


def main() -> int:
    print("=" * 60)
    failed = (test_key_sequences() + test_parse() + test_mapping()
              + test_validate() + test_custom_assists()
              + test_side() + test_account_step()
              + test_lowercase() + test_key_steps())
    print("=" * 60)
    if failed:
        print(f"共 {failed} 项不符。")
        return 1
    print("全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
