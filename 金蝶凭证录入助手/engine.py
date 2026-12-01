# -*- coding: utf-8 -*-
"""
engine.py —— 通用按键序列引擎
==============================

把「填一张凭证的借方」拆成两部分：

    不变的：摘要 '..'、科目的位置、逐步回车、收尾按键、整体节奏
    可变的：科目代码、挂哪几个辅助核算（以及顺序）、有没有数量栏、数据从哪来

★ 辅助核算项目是【可以自定义的】
-------------------------------
不同企业、不同科目，挂的辅助核算项目可能完全不一样，还可能超出预期。
所以这里不写死任何项目名 —— 项目由用户在界面上自己增删和排序。

    顺序规则：界面上从上到下的顺序 = 金蝶里该科目弹出辅助核算的顺序。
              两者必须一致，否则按键会串位（该填订单号的地方填了类别）。

科目跳转规则（金蝶 K/3，已核实）：
    分录行的字段顺序是  摘要 → 科目 → 辅助核算项目… → 数量 → 单价 → 金额
    挂了「数量核算」的科目，在落到数量栏之前会先经过【单位】和【汇率】两栏，
    这两栏都不用填，所以空按两次回车跳过去。

界面和命令行都调用本模块，按键序列在这里生成，可以被单独测试（见 tests/）。
"""

from __future__ import annotations

from dataclasses import dataclass, field


# ============================================================
# 常量
# ============================================================
# 「产品数量」和「金额」不是辅助核算项目，是分录行上固定存在的两栏。
# 辅助核算项目则由用户自定义（见 AssistField）。
QTY_FIELD = "产品数量"
MONEY_FIELD = "金额"
ACCOUNT_FIELD = "科目代码"   # 科目也能当普通步骤（默认插在第一行）
SUMMARY_FIELD = "摘要"       # 摘要同样是普通步骤（默认值 ".."，金蝶的"复制上行摘要"快捷键）

# 列对应下拉框里代表「这一列不用」的选项
IGNORE_COLUMN = "不使用"

# 来源方式在界面上显示的文字
MODE_DATA = "来自数据"
MODE_FIXED = "固定值"

# 带数量核算的科目，跳到数量栏之前会先经过这两栏 —— 都不用填
QTY_SKIP_FIELDS = ("单位", "汇率")

# 「跨过借方金额栏」这个步骤的标记。
# 用一个不同于 "enter" 的标记，是为了让预览能把它单独标出来 ——
# 否则它会跟"跳过单位、汇率"那几个空回车混在一起，序号数不清。
STEP_TO_CREDIT = "to_credit"

# ---------- 借贷方向 ----------
# 分录行上「借方金额」和「贷方金额」是两个相邻的栏位，靠回车在栏位之间移动。
# 所以：
#     借方 = 辅助核算/数量 之后，直接落到的就是【借方金额】
#     贷方 = 中间还夹着一个【借方金额】栏，要多按一次回车跨过去，才落到【贷方金额】
#
# ★ 这个「多按一次回车」就是贷方与借方唯一的差别 —— 其余按键完全一样。
SIDE_DEBIT = "借方"
SIDE_CREDIT = "贷方"
SIDES = (SIDE_DEBIT, SIDE_CREDIT)

# 新建一份配置时的默认辅助核算项目：(名称, 来源, 固定值, 是否转小写)
# 这三项对应她常做的企业里最常见的形态，只是一个起点，随时可改可删。
DEFAULT_ASSISTS = [
    ("客户号", "fixed", "01.01", False),
    ("订单号", "data", "", True),      # ★ 订单号里可能有字母，转小写（金蝶大小写不敏感）
    ("商品类别", "data", "", False),
]


# ============================================================
# 辅助核算项目
# ============================================================
@dataclass
class AssistField:
    """
    一个辅助核算项目。

    name   项目名称。同时作为「列对应」里用的字段名 ——
           如果来源是「来自数据」，就取数据里同名的这一列。
    mode   "data" 从粘贴的数据取 / "fixed" 用固定值
    value  mode == "fixed" 时填的值
    lower  录之前先转成小写（默认关，仅对确实需要的项目打开）

    ★ 关于 lower：金蝶的辅助核算项目匹配【不区分大小写】——
      项目里存的是大写 `258106S`，键入小写 `258106s` 也能匹配上。
      所以订单号这类「里面可能有大写字母」的字段，转小写录入有两个好处：

        1. 少按键。大写字母要「按住 Shift + 字母」两下，小写只要一下。
           按键越少，时序暴露越少 —— 这是本项目最核心的优化方向。
        2. 躲开一个坑：pydirectinput 的按键映射表里【没有大写字母】
           （见 guard._press_char 的说明）。转小写就根本不会走到那条特殊分支。

      ⛔ 反过来，如果哪家企业的金蝶是区分大小写的，转小写会匹配失败 ——
         而且要等到录完才发现（金蝶不报错）。所以这个开关【按项目分别控制】，
         不确定的项目不要打开，靠逐行核对或者手工确认来定。
    """

    name: str
    mode: str = "data"
    value: str = ""
    lower: bool = False

    def resolve(self, row: dict) -> str:
        """这一项在这一行该录什么。"""
        if self.mode == "fixed":
            text = self.value
        else:
            text = str(row.get(self.name, ""))
        return text.lower() if self.lower else text

    def describe(self, row: dict) -> str:
        """
        预览用的人话。

        ★ 一律显示 resolve() 的结果 —— 也就是【真正要键进去的值】。
          曾经固定值那一支显示的是 self.value 原值，勾了「小写」时
          预览上写 TX-99、实际键进去 tx-99，对不上。预览的意义就是让人核对，
          显示一个"差不多"的值等于没显示。
        """
        tail = "（小写）" if self.lower else ""
        fixed = "固定" if self.mode == "fixed" else ""
        return f"{self.name}「{self.resolve(row)}」{fixed}{tail}"


# ============================================================
# 按键步骤（用户自己加的）
# ============================================================
# ★ 白名单。只允许这几个键 —— 这是安全底线，不是偷懒：
#   Delete 可能删掉整行、F7/F9 会弹出系统对话框、Alt+F4 直接关窗口，
#   一旦被误配进模板，后果不可逆。所以宁可不给，也不能开放。
KEY_CHOICES = ("enter", "tab", "left", "right", "up", "down")
KEY_LABELS = {
    "enter": "Enter", "tab": "Tab", "left": "← 左", "right": "→ 右",
    "up": "↑ 上", "down": "↓ 下",
}

# 一次最多按几下（防手滑写成 200 下）
KEY_MAX_TIMES = 10


@dataclass
class KeyStep:
    """
    一个「按某个键 N 次」的步骤，插在字段之间。

    key    键名，必须在 KEY_CHOICES 里
    times  按几次（1 ~ KEY_MAX_TIMES）
    note   备注，只进预览和日志，不参与按键

    ★ 它和「字段后面那次回车」的关系（这一点必须讲清楚，否则会串位）：
      每个「录入数据」步骤后面，程序都会自动补一次回车（离开本栏）。
      这里加的按键是【额外】的，插在该步骤之后、下一个步骤之前。

      所以要"多跨一栏"  → 加 Enter × 1
      要"跳过单位、汇率" → 加 Enter × 2

    ★ 这其实是把原来那个隐藏配置 `skip_before_qty` 摆到了台面上：
      以前"空按两次回车"是个看不见的数字，现在它是一个能看见、
      能调顺序、能写备注的步骤。看得见的东西才改得对。
    """

    key: str = "enter"
    times: int = 1
    note: str = ""

    def describe(self) -> str:
        label = KEY_LABELS.get(self.key, self.key)
        tail = f"（{self.note}）" if self.note else ""
        return f"按键 {label} ×{self.times}{tail}"


# ============================================================
# 凭证配置
# ============================================================
@dataclass
class VoucherSpec:
    account: str = ""                             # 科目代码
    assists: list = field(default_factory=list)   # 步骤列表，顺序即执行顺序
                                                  #   可混写 AssistField / KeyStep / 字符串
    # ★ 2026-11-28：has_qty / skip_before_qty / record_money 三个配置项全部删除。
    #   它们让"数量""金额"变成看不见的内置步骤，用户没法给它们后面插按键，
    #   也解释不清"为什么我没选金额，它还自带金额"。
    #   现在数量和金额就是普通步骤，加不加、放哪里、后面接什么键，全在列表里。
    side: str = SIDE_DEBIT                        # "借方" / "贷方"

    @property
    def is_credit(self) -> bool:
        return self.side == SIDE_CREDIT

    # ---------- 步骤 ----------
    def normalized_steps(self) -> list:
        """
        把 assists 里混写的各种东西统一成步骤：

            字符串        -> AssistField（"订单号" 这类快捷写法）
            AssistField  -> 原样
            KeyStep      -> 原样
        """
        out = []
        for a in self.assists:
            if isinstance(a, (AssistField, KeyStep)):
                out.append(a)
            else:
                out.append(AssistField(str(a)))
        return out

    def normalized_assists(self) -> list:
        """
        只取「录入数据」那些步骤。

        ★ 「列对应」和大部分校验只认字段，不认按键 —— 按键没有数据列，
          混进去会让下拉框里冒出一个填不了的选项。
        """
        return [s for s in self.normalized_steps() if isinstance(s, AssistField)]

    def data_fields(self) -> list:
        """需要从数据里取值的字段名（「固定值」的项目不算）。"""
        return [a.name for a in self.normalized_assists() if a.mode == "data"]

    def all_field_names(self) -> list:
        """
        「列对应」下拉里可选的字段名 —— **就是步骤里那些「来自数据」的字段**。

        ★ 2026-11-28 起不再自动追加「产品数量」「金额」：
          数量和金额现在也是普通步骤，加了才有、没加就没有。
          以前那两列是写死的，用户没选也会冒出来 —— 那正是"为什么自带金额列"的由来。
        """
        return list(self.data_fields())

    # ---------- 校验 ----------
    def validate(self, rows=None) -> None:
        """配置或数据有问题就抛 ValueError，界面直接把消息显示出来。"""
        has_acct = any(a.name == ACCOUNT_FIELD for a in self.normalized_assists())
        if not self.account.strip() and not has_acct:
            raise ValueError("还没有【科目代码】—— 点「+ 录入数据」加一行，名字写「科目代码」")

        if self.side not in SIDES:
            raise ValueError(f"【方向】只能是「{SIDE_DEBIT}」或「{SIDE_CREDIT}」")

        assists = self.normalized_assists()
        if not assists:
            raise ValueError("至少要有一个「录入数据」步骤 —— 点「+ 录入数据」加一个")

        # ---- 按键步骤：白名单 + 次数范围 ----
        for i, s in enumerate(self.normalized_steps(), 1):
            if isinstance(s, KeyStep):
                if s.key not in KEY_CHOICES:
                    raise ValueError(
                        f"第 {i} 步的按键【{s.key}】不在允许范围内。\n"
                        f"只支持：{'、'.join(KEY_LABELS[k] for k in KEY_CHOICES)}")
                if not (1 <= int(s.times) <= KEY_MAX_TIMES):
                    raise ValueError(
                        f"第 {i} 步的按键次数要在 1 ~ {KEY_MAX_TIMES} 之间")

        seen = set()
        for a in assists:
            if not a.name.strip():
                raise ValueError("有一行的【名称】是空的，请填上或删掉它")
            if a.name in seen:
                raise ValueError(f"步骤【{a.name}】重复了 —— 字段名不能重名")
            seen.add(a.name)
            if a.mode == "fixed":
                if not a.value.strip():
                    raise ValueError(f"【{a.name}】选的是「固定值」，但值还没填")
            elif rows:                       # 有数据行才谈得上"指给它一列"
                if not any(str(r.get(a.name, "")).strip() for r in rows):
                    raise ValueError(
                        f"【{a.name}】选的是「{MODE_DATA}」，但粘贴的数据里没有指给它任何一列。\n"
                        f"请到「⑥ 列对应」把某一列选成【{a.name}】")

        if rows:
            # 只校验"这一步要录的字段"在数据里有值 —— 不再写死只查金额/数量
            for i, r in enumerate(rows, 1):
                for a in assists:
                    if a.mode != "data":
                        continue
                    if not str(r.get(a.name, "")).strip():
                        raise ValueError(f"第 {i} 行的【{a.name}】是空的")


# ============================================================
# 按键序列生成
# ============================================================
def steps_of(spec: VoucherSpec) -> list:
    """
    返回这一行的「取值步骤」，元素有五种：

        ("assist", AssistField)   录一个辅助核算项目
        ("key",    KeyStep)       按某个键 N 次
        ("data",   字段名)         录产品数量或金额
        "enter"                   空按一次回车（跳过单位、汇率）
        STEP_TO_CREDIT            空按一次回车（跨过借方金额栏，落到贷方金额栏）
    """
    steps = []

    # ★ 2026-11-28：摘要和科目都不再是代码里的固定动作，它们是列表里的前两行。
    #   老配置（没写这两行）在这里按原顺序补上，所以逐键行为不变。
    #   —— 顺序必须是「摘要 → 科目」，反了整张凭证就串位。
    names = {s.name for s in spec.normalized_steps() if isinstance(s, AssistField)}
    if SUMMARY_FIELD not in names:
        steps.append(("assist", AssistField(SUMMARY_FIELD, "fixed", "..")))
        steps.append(("key", KeyStep("enter", 1, "离开摘要栏")))
    if spec.account.strip() and ACCOUNT_FIELD not in names:
        steps.append(("assist", AssistField(ACCOUNT_FIELD, "fixed", spec.account)))
        steps.append(("key", KeyStep("enter", 1, "离开科目栏")))

    for s in spec.normalized_steps():
        if isinstance(s, KeyStep):
            steps.append(("key", s))
        else:
            steps.append(("assist", s))
    return steps


def build_actions(spec: VoucherSpec, row: dict) -> list:
    """
    生成一行分录的完整按键序列。

    返回 [(动作, 值, 节奏)]，动作 ∈ {"type", "enter", "left"}，
    节奏 ∈ {"cell", "field", "row"}（见 guard.Guard.tap 的 level）。

    与原脚本对应（都是借方）：
        main.py    摘要'..' ⏎ 科目 ⏎ 订单号 ⏎ 金额 ⏎
        main_1.py  摘要'..' ⏎ 科目 ⏎ 订单号 ⏎ 商品类别 ⏎ 跳过单位·汇率 ⏎ 数量 ⏎ 金额 ⏎ 收尾 ⏎ ←
        main_2.py  摘要'..' ⏎ 科目 ⏎ 客户号 ⏎ 订单号 ⏎ 商品类别 ⏎ 跳过单位·汇率 ⏎ 数量 ⏎ 金额 ⏎ 收尾 ⏎ ←

    贷方 = 上面这些序列 + 填金额前多按一次回车（跨过借方金额栏）。
    """
    # 摘要用金蝶的 '..' 快捷键 —— 摘要栏输入两个点会自动复制上一行的摘要。
    #
    # 注意一个真实的副作用：流程是「先手工填一边，再跑脚本填另一边」，
    # 所以脚本所填的【第一行】的 '..' 复制到的是【手工那一遍的最后一行】的摘要。
    # 这是有意为之：
    #     录借方时 —— 手工先填贷方，借方首行摘要在意的是【贷方最后一行】
    #     录贷方时 —— 手工先填借方，贷方首行摘要在意的是【借方最后一行】
    # 哪天发现首行摘要是空的或者不对，先去查另一边最后一行填了什么。
    acts = []

    for s in steps_of(spec):
        if s in ("enter", STEP_TO_CREDIT):
            # 两者都是"空按一次回车"，只是语义不同（详见 steps_of 的说明）
            acts.append(("enter", "", "field"))
            continue

        kind, val = s
        if kind == "key":
            # 用户自己加的按键：连按 N 次，每次之间留一个"字段级"的间隔
            for _ in range(max(1, int(val.times))):
                if val.key == "left":
                    acts.append(("left", "", "cell"))
                elif val.key == "enter":
                    acts.append(("enter", "", "field"))
                else:
                    acts.append(("tap", val.key, "field"))
            continue

        if kind == "assist":
            text = val.resolve(row)
        else:
            text = str(row.get(val, ""))

        acts.append(("type", text, "cell"))

    # ★ 2026-11-28：这里原来会「每录完一个字段自动补一次回车」，还有
    #   「有数量栏就自动收尾 ⏎ ←」。全部删掉了 —— 隐藏按键是"到底按了几下"
    #   最大的歧义来源：用户在列表里写「Enter ×2」，到底算不算那次自动回车？
    #   现在一律明写：要回车就在步骤里加「Enter ×1」。
    #   行与行之间的等待改由 execute() 在行末统一 pause，不再混在按键里。
    return acts


def sequence_text(spec: VoucherSpec, row: dict) -> str:
    """
    把人话版序列打出来，用于预览。

    每个字段后面隐含一次回车，所以不写出来；只有「空按」才显式标注，
    并把连续的空按合并，免得 `⏎ ⏎ ⏎ ⏎` 数不清有几个。
    """
    parts = [f"录{spec.side}"]
    steps = steps_of(spec)
    i = 0
    while i < len(steps):
        s = steps[i]
        if s == STEP_TO_CREDIT:
            parts.append("跨过借方金额（空回车 ×1）")
            i += 1
            continue
        if s == "enter":
            n = 0
            while i < len(steps) and steps[i] == "enter":
                n += 1
                i += 1
            if n == len(QTY_SKIP_FIELDS):
                parts.append(f"跳过{'、'.join(QTY_SKIP_FIELDS)}（空回车 ×{n}）")
            else:
                parts.append(f"空回车 ×{n}")
            continue

        kind, val = s
        if kind == "key":
            parts.append(f"⌨ {val.describe()}")
        elif kind == "assist":
            # ★ 2026-11-28：不再标【借方】/【贷方】—— 「录哪一边」这个开关已经删了，
            #   贷方靠列表里的一行「Enter ×1（跨过借方金额栏）」表达，自解释。
            parts.append(val.describe(row))
        else:
            parts.append(f"{val}「{row.get(val, '')}」")
        i += 1

    return "  →  ".join(parts) + "  →  结束"


# ============================================================
# 执行
# ============================================================
class StopRequested(Exception):
    """用户在界面上点了「中止」。"""


def execute(guard, spec: VoucherSpec, rows: list,
            on_row=None, should_stop=None) -> int:
    """
    把 rows 逐行录进去。

    on_row(i, total, row)   每录完一行回调一次，界面用它刷进度
    should_stop()           返回 True 时安全中止（会抛 StopRequested）
    返回成功录入的行数。
    """
    total = len(rows)
    done = 0

    for i, row in enumerate(rows, 1):
        if should_stop and should_stop():
            raise StopRequested(f"用户中止，已录 {done} 行")

        for action, val, level in build_actions(spec, row):
            if action == "type":
                guard.type_text(val, force="type")
            elif action == "enter":
                guard.tap("enter", level=level)
            elif action == "left":
                guard.tap("left", level=level)
            elif action == "tap":
                # 用户自定义的按键（Tab / 方向键等），白名单已在 validate 里卡过
                guard.tap(val, level=level)

        # 行与行之间的节奏：以前靠"金额后面那次回车"顺带实现，
        # 现在按键全都显式了，就单独在这里等一次。
        guard.pause("row")

        done = i
        if on_row:
            on_row(i, total, row)

    return done


# ============================================================
# 数据汇总（空跑用）
# ============================================================
def _account_of(spec: VoucherSpec) -> str:
    """显示用的科目：优先取步骤里那一行的值，取不到再退回 spec.account。"""
    for a in spec.normalized_assists():
        if a.name == ACCOUNT_FIELD:
            return a.resolve({})
    return spec.account


def summarize(spec: VoucherSpec, rows: list) -> str:
    """把这次要录的内容汇总成一段文本，不按键。"""
    fields = spec.normalized_assists()          # 只有"录入数据"步骤才有列

    lines = [
        f"科目：{_account_of(spec) or '（还没填）'}",
        "步骤（★ 按下面这个顺序执行）："
        + "  →  ".join(
            s.name if isinstance(s, AssistField) else s.describe()
            for s in spec.normalized_steps()),
        f"行数：{len(rows)}",
    ]

    # 金额合计：只有当"金额"确实在步骤里时才统计
    money_fields = [f for f in fields if f.name == MONEY_FIELD and f.mode == "data"]
    if money_fields:
        try:
            total = sum(float(str(r.get(MONEY_FIELD, 0)).replace(",", "")) for r in rows)
            lines.append(f"金额合计：{total:,.2f}")
        except ValueError:
            lines.append("金额合计：（有无法解析的金额，见下面的明细）")

    lines.append("")
    lines.append("每行的按键序列（以第一行为例）：")
    lines.append("  " + sequence_text(spec, rows[0] if rows else {}))
    lines.append("")

    heads = [f.name for f in fields]            # 列 = 步骤里的字段，不再外加数量/金额
    if heads:
        lines.append(f"{'#':>4}  " + "  ".join(f"{h:>10}" for h in heads))
        lines.append("-" * (6 + 12 * len(heads)))
        for i, r in enumerate(rows, 1):
            cells = [a.resolve(r)[:10] for a in fields]
            lines.append(f"{i:>4}  " + "  ".join(f"{c:>10}" for c in cells))

    return "\n".join(lines)


# ============================================================
# 粘贴数据解析
# ============================================================
def _split_blocks(raw_lines: list) -> list:
    """按空行把文本切成若干段。"""
    blocks, cur = [], []
    for ln in raw_lines:
        if ln.strip():
            cur.append(ln)
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    return blocks


def _no_separator_hint() -> str:
    """「认不出格式」时给一个能照着做的提示，而不是干巴巴报错。"""
    return (
        "识别不了 —— 这些行里找不到【列分隔符】。\n\n"
        "最常见的原因：你是从 Excel 里【只选了一列】复制的。\n"
        "一列数据是竖着排的，行与行之间没有任何分隔符，\n"
        "程序没法知道它该算几列、是不是还漏了别的列。\n\n"
        "两种解决办法，任选一种：\n"
        "  ① 回 Excel，选中包含所有列的【整个数据区域】（从左上角拖到右下角），\n"
        "     一次 Ctrl+C 再粘过来 —— Excel 会自动带上制表符，一认一个准。\n"
        "  ② 一定要逐列粘：每粘完一列，在框里按一下回车留出【一个空行】，\n"
        "     再粘下一列。程序会把空行之间的每一段当成一列。"
    )


def parse_pasted(text: str) -> tuple:
    """
    把粘贴框里的文本解析成 (列名列表, 行列表)。

    支持四种格式，自动识别：

      A. Python 列表（data_switch.py 的 print 输出），每行一个列表：
             ['258106S', '258156', ...]
             ['001', '001', ...]
         ★ 注意：data_switch 打印的每个列表是【一整列】数据，
           所以「4 行列表」= 4 列 × N 行。这是对的，不是 bug ——
           列表内部横向排的是数据，行与行之间是纵向叠加的列。

      B. 从 Excel 直接复制 —— 制表符分隔、多行多列（首行可能是表头）
         ★ 复制时要【选中所有列】（从左上角拖到右下角），
           只选一列的话没有分隔符，认不出来。

      C. CSV —— 逗号分隔

      D. 空行分隔的多段竖排 —— 每段是一列
         （对应「从 Excel 一列一列复制，列之间留空行」的用法）

    抛 ValueError 说明为什么解析不了，并给出可以照着做的解决办法。
    """
    import ast
    import re

    raw = [ln.rstrip("\n") for ln in text.splitlines()]
    lines = [ln for ln in raw if ln.strip()]
    if not lines:
        raise ValueError("粘贴框是空的")

    # ---------- 格式 A：Python 列表 ----------
    if all(ln.lstrip().startswith("[") for ln in lines):
        cols = []
        for ln in lines:
            try:
                v = ast.literal_eval(ln.strip())
            except Exception as e:
                raise ValueError(f"这行不是合法的列表：{ln.strip()[:60]}…\n（{e}）")
            if not isinstance(v, (list, tuple)):
                raise ValueError(f"这行不是列表：{ln.strip()[:60]}…")
            cols.append([str(x) for x in v])

        n = min(len(c) for c in cols)
        if n == 0:
            raise ValueError("列表里没有数据")
        names = [f"列{i+1}" for i in range(len(cols))]
        rows = [{names[i]: cols[i][j] for i in range(len(cols))} for j in range(n)]
        return names, rows

    # ---------- 格式 D：空行分隔的多段竖排（每段一列） ----------
    # 对应「从 Excel 一列一列复制、列之间空一行」的用法。
    # 只要任何一行带分隔符，就跳过这里，免得误伤正常的表格数据。
    blocks = _split_blocks(raw)
    if len(blocks) > 1 and all("\t" not in ln and "," not in ln
                               for b in blocks for ln in b):
        lens = sorted({len(b) for b in blocks})
        if len(lens) > 1:
            raise ValueError(
                f"每一列的行数不一样（分别是 {'、'.join(map(str, lens))} 行）。\n"
                "逐列粘贴时每一列的长度必须相同 —— 检查一下是不是有哪一列漏粘了几行。")
        names = [f"列{i+1}" for i in range(len(blocks))]
        rows = [{names[i]: blocks[i][j].strip() for i in range(len(blocks))}
                for j in range(lens[0])]
        return names, rows

    # ---------- 格式 B / C：表格 ----------
    sep = "\t" if "\t" in lines[0] else ("," if "," in lines[0] else None)
    if sep is None:
        # ★ 2026-11-28：原来这里直接报"只有一列不能解析"。
        #   但只从 Excel 复制一列是完全合理的用法（比如只要一个"重量"列），
        #   所以改成：认成单独一列，名字叫「列1」，让她在「列对应」里指给某个字段。
        return ["列1"], [{"列1": ln.strip()} for ln in lines]

    grid = [[c.strip() for c in ln.split(sep)] for ln in lines]
    width = len(grid[0])
    grid = [r for r in grid if len(r) == width]
    if not grid:
        raise ValueError("每行的列数不一致，检查一下有没有漏列")

    def is_number(s):
        return bool(re.fullmatch(r"-?\d+(\.\d+)?", s or ""))

    # 首行全是非数字 -> 当表头
    has_header = bool(grid) and not any(is_number(c) for c in grid[0])
    if has_header:
        names = [c or f"列{i+1}" for i, c in enumerate(grid[0])]
        body = grid[1:]
    else:
        names = [f"列{i+1}" for i in range(width)]
        body = grid

    if not body:
        raise ValueError("只有表头，没有数据行")

    rows = [dict(zip(names, r)) for r in body]
    return names, rows


# ============================================================
# 列对应
# ============================================================
# 列名别名：Excel 里的表头不一定和辅助核算项目同名，认几个常见的说法。
# 认不出来也不要紧 —— 界面上每一列都能手改，这里只是少让她点几下。
COLUMN_ALIASES = {
    "订单号": "订单号", "订单编号": "订单号", "订单": "订单号",
    "类别": "商品类别", "商品类别": "商品类别", "商品分类": "商品类别",
    "订单数量": "产品数量", "数量": "产品数量", "产品数量": "产品数量",
    "合计": "金额", "金额": "金额", "借方金额": "金额", "金额合计": "金额",
    "客户号": "客户号", "客户": "客户号", "客户编码": "客户号",
    "部门": "部门", "项目号": "项目号", "项目": "项目号",
}


def guess_mapping(columns: list, field_names: list) -> dict:
    """
    猜每一列对应哪个字段。

    ★ 先按【列名】认，认不出的再按【顺序】补 —— 两轮。
      为什么不只按顺序：一旦辅助核算项目比数据列多一个（或她多勾了一项），
      顺序对齐就会整列错位，而且【不报错】—— 金额那列被当成项目号，
      录进去就是错的账。按列名先认一遍，能把这种静默错位挡掉大半。

    列比字段多  -> 多出来的标成「不使用」
    猜得不对没关系，界面上每一列都能手改。
    """
    mapping = {c: "" for c in columns}
    used = set()

    # 第一轮：列名能对上的先认下（先精确、再查别名）
    for col in columns:
        key = str(col).strip()
        if key in field_names and key not in used:
            mapping[col] = key
            used.add(key)
            continue
        alias = COLUMN_ALIASES.get(key)
        if alias and alias in field_names and alias not in used:
            mapping[col] = alias
            used.add(alias)

    # 第二轮：还剩的列，按顺序补给还没用上的字段
    rest_fields = [f for f in field_names if f not in used]
    rest_cols = [c for c in columns if not mapping[c]]
    for col, fld in zip(rest_cols, rest_fields):
        mapping[col] = fld

    return mapping


def apply_mapping(rows: list, mapping: dict) -> list:
    """把 {数据列名: 字段名} 应用到数据上，字段名为空或「不使用」的列丢掉。"""
    out = []
    for r in rows:
        d = {}
        for col, fld in mapping.items():
            if fld and fld != IGNORE_COLUMN:
                d[fld] = str(r.get(col, "")).strip()
        out.append(d)
    return out
