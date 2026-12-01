# -*- coding: utf-8 -*-
"""
source.py —— 数据层：把成本分配表读成唯一一份行数据
====================================================

只做三件事：读 Excel、标准化、校验。不碰界面、不碰金蝶。

字段名说明
----------
程序内部一律用**中文**字段名，和 engine.py 对齐。这样：

    Excel 列名  ==  「列对应」下拉里的名字  ==  辅助核算项目名

三者是同一个东西，不用来回翻译。她要给某个科目加一个「部门」辅助核算，
只要 Excel 里有「部门」这一列，直接就能用。

可以单独验数据（不开金蝶、不按键）：
    python source.py "D:\\_MR_project\\同字辈成本表\\数据转换表.xlsx"
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import MONEY_FIELD, QTY_FIELD            # noqa: E402


class DataError(RuntimeError):
    """数据有问题 —— 不要开跑。"""


# ------------------------------------------------------------
# 源表列名 -> 程序内部字段名。以后表头改了，只改这里一处。
# ------------------------------------------------------------
COLUMN_MAP = {
    "订单号": "订单号",
    "类别": "商品类别",
    "订单数量": "产品数量",
    "合计": "金额",
}

# 订单号（判空、数字格式检查都用它）
ORDER_FIELD = "订单号"

# 订单号是否转小写。原脚本用的是 order.lower()，保持 True。
#
# ★ 已实测确认（2026-09-22，欢欢在公司电脑上验证）：
#   金蝶匹配辅助核算项目【不区分大小写】—— 项目里存的是大写 `258106S`，
#   键入小写 `258106s` 照样能匹配上。
#
#   所以转小写不仅能保持与原脚本一致，还顺带带来两个好处：
#     1. 少按键：大写要「Shift + 字母」两下，小写只要一下
#     2. 躲开 pydirectinput 不支持大写字母的坑（见 guard._press_char）
#
#   ⛔ 但如果哪天换了【区分大小写】的版本或不同企业的账套，转小写会匹配失败，
#      而且金蝶不报错 —— 录完才发现。届时改成 False。
LOWER_ORDER = True
LOWER_FIELDS = (ORDER_FIELD,)

_NULLS = {"", "nan", "none", "nat", "null", "#n/a", "-"}
_FLOAT_LIKE = re.compile(r"^(\d+)\.0+$")


def _clean(v) -> str:
    """把单元格读成干净的字符串，空值统一成 ''。"""
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return "" if s.lower() in _NULLS else s


@dataclass
class LoadResult:
    rows: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def total_money(self) -> float:
        t = 0.0
        for r in self.rows:
            try:
                t += float(r.get(MONEY_FIELD, 0) or 0)
            except ValueError:
                pass
        return t

    def describe(self, need) -> str:
        out = [f"读入有效行数：{len(self.rows)}"]
        if MONEY_FIELD in need:
            out.append(f"金额合计：{self.total_money:,.2f}")
        if QTY_FIELD in need:
            q = sum(int(float(r.get(QTY_FIELD) or 0))
                    for r in self.rows if r.get(QTY_FIELD))
            out.append(f"数量合计：{q:,}")
        return "    ".join(out)


def load(path: str, sheet=0, need=None, column_map=None,
         lower_order: bool = LOWER_ORDER) -> LoadResult:
    """
    读取成本分配表。

    need        本次要哪几个字段（内部中文名）。默认四个都要。
    column_map  额外/覆盖的列名映射（源表列名 -> 内部字段名）
    """
    if need is None:
        need = (ORDER_FIELD, "商品类别", QTY_FIELD, MONEY_FIELD)

    if not os.path.exists(path):
        raise DataError(f"找不到数据文件：{path}")

    cm = dict(COLUMN_MAP)
    if column_map:
        cm.update(column_map)
    src_of = {inner: zh for zh, inner in cm.items()}   # 内部名 -> 源表列名

    try:
        df = pd.read_excel(path, dtype=str, sheet_name=sheet)
    except Exception as e:
        raise DataError(f"读 Excel 失败：{e}") from e

    df.columns = [str(c).strip() for c in df.columns]

    missing = [f for f in need if src_of.get(f, f) not in df.columns]
    if missing:
        raise DataError(
            "源表缺少必需的列：" + "、".join(missing)
            + "\n当前表头：" + "、".join(map(str, df.columns))
        )

    res = LoadResult()
    seen = {}

    for pos, (_, raw) in enumerate(df.iterrows()):
        excel_row = pos + 2                      # +2：表头占 1 行，Excel 从 1 开始
        row = {f: _clean(raw.get(src_of.get(f, f))) for f in need}

        if ORDER_FIELD in row and not row[ORDER_FIELD]:
            res.warnings.append(f"[第 {excel_row} 行] 订单号为空，已跳过")
            continue

        # Excel 把订单号当数字读时，会留下 258156.0 这样的尾巴
        if ORDER_FIELD in row:
            m = _FLOAT_LIKE.match(row[ORDER_FIELD])
            if m:
                res.warnings.append(
                    f"[第 {excel_row} 行] 订单号 {row[ORDER_FIELD]!r} 是被当数字读的，"
                    f"已按 {m.group(1)!r} 处理 —— 建议把该列在 Excel 里设为【文本】格式"
                )
                row[ORDER_FIELD] = m.group(1)

        if lower_order:
            for f in LOWER_FIELDS:
                if row.get(f):
                    row[f] = row[f].lower()

        money = (row.get(MONEY_FIELD) or "").replace(",", "")
        if not money:
            res.warnings.append(f"[第 {excel_row} 行] 金额为空，已跳过")
            continue
        try:
            float(money)
        except ValueError:
            raise DataError(f"[第 {excel_row} 行] 金额无法解析：{money!r}")
        row[MONEY_FIELD] = money

        if "商品类别" in need and not row.get("商品类别"):
            res.warnings.append(
                f"[第 {excel_row} 行] 商品类别为空"
                f"（订单 {row.get(ORDER_FIELD, '')}）—— "
                f"辅助核算会填不进去，确认一下源表这一格"
            )

        if QTY_FIELD in need and row.get(QTY_FIELD):
            try:
                float(row[QTY_FIELD])
            except ValueError:
                raise DataError(f"[第 {excel_row} 行] 数量无法解析：{row[QTY_FIELD]!r}")

        # 唯一标识 = 内容 + 同内容第几次出现。
        # 用它做断点，源表插行删行都不会让断点错位。
        base = "|".join(row.get(f, "") for f in need)
        n = seen.get(base, 0) + 1
        seen[base] = n
        row["uid"] = f"{base}#{n}"
        row["excel_row"] = excel_row

        res.rows.append(row)

    if not res.rows:
        raise DataError("一行有效数据都没有 —— 检查列名是否对得上，或表里是否真的有内容。")

    return res


def _main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        print('用法：python source.py "成本分配表.xlsx" [sheet名]')
        print("     指定 sheet 名时用：python source.py 表.xlsx 7月")
        return

    path = sys.argv[1]
    sheet = sys.argv[2] if len(sys.argv) > 2 else 0
    need = (ORDER_FIELD, "商品类别", QTY_FIELD, MONEY_FIELD)

    try:
        res = load(path, sheet=sheet, need=need)
    except DataError as e:
        print("[数据有问题] " + str(e))
        sys.exit(1)

    print("=" * 62)
    print(f"文件：{path}")
    print(f"Sheet：{sheet}")
    print(res.describe(need))
    print("=" * 62)
    print(f"{'行':>4}  {'订单号':<14}{'商品类别':<10}{'产品数量':>9}{'金额':>14}")
    print("-" * 62)
    for r in res.rows:
        print(f"{r['excel_row']:>4}  {r.get(ORDER_FIELD, ''):<14}"
              f"{r.get('商品类别', ''):<10}{r.get(QTY_FIELD, ''):>9}"
              f"{r.get(MONEY_FIELD, ''):>14}")
    print("-" * 62)

    if res.warnings:
        print("\n提醒：")
        for w in res.warnings:
            print("  · " + w)
    else:
        print("\n没有发现问题。")


if __name__ == "__main__":
    _main()
