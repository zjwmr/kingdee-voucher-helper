# -*- coding: utf-8 -*-
"""
autofill.py —— 命令行版（批量、无人值守、或习惯敲命令时用）
=============================================================

和 gui.py 共用同一套引擎（engine.py），按键序列完全一致。
区别只在参数从哪来：界面版从窗口读，命令行版从参数 + Excel 读。

凭证的差异到这里已经收敛成三行配置：

    料工费分配   4101.01.08   订单号                无数量栏
    成品入库     1243.05      订单号 + 商品类别       有数量栏
    发出商品     1243.14      客户号(固定) + 订单号 + 商品类别   有数量栏

用法
----
    # 0) 先空跑 —— 只看数据、一个键都不按
    python autofill.py 料工费分配 "D:\\...\\数据转换表.xlsx" --dry-run

    # 1) 正式录入
    python autofill.py 料工费分配 "D:\\...\\数据转换表.xlsx"

    # 2) 卡就整体放慢（一处生效，不用翻脚本）
    python autofill.py 成品入库 "..." --pause 1.8

    # 3) 崩了，从第 18 行接着录（先把金蝶光标人工放到第 18 行）
    python autofill.py 成品入库 "..." --from 18
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import engine                                                   # noqa: E402
import source as S                                              # noqa: E402
from guard import Checkpoint, Guard, GuardError, Journal         # noqa: E402


HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "日志")

DEFAULT_XLSX = r"D:\_MR_project\同字辈成本表\数据转换表.xlsx"


# ============================================================
# 三张凭证 —— 除了这三行，再没有别的地方区分它们
# ============================================================
#
# 成品入库的科目是 1243.05。原 main_1.py 的注释误写成 1243.13
# （当时在做另一个企业的账，忘了换注释），代码里的 1243.05 才是对的。
#
def _E(times: int = 1) -> engine.KeyStep:
    """回车 ×N 的简写。"""
    return engine.KeyStep("enter", times)


_L = engine.KeyStep("left", 1)


# ★ 2026-11-28 起按键全部显式：以前"每个字段后自动补回车""数量前自动跳单位汇率"
#   那些隐藏动作都没了，所以这里要把每一下回车都写出来。
#   顺序对照原来的三个脚本，逐键一一对应。
VOUCHERS = {
    "料工费分配": engine.VoucherSpec(
        account="4101.01.08",
        assists=[engine.AssistField("订单号", lower=True),
                 _E(),                                  # 离开订单号栏
                 engine.AssistField(engine.MONEY_FIELD),
                 _E()]),                                # 提交金额，换下一行
    "成品入库": engine.VoucherSpec(
        account="1243.05",
        assists=[engine.AssistField("订单号", lower=True), _E(),
                 engine.AssistField("商品类别"), _E(),
                 _E(2),                                 # 跳过单位、汇率
                 engine.AssistField(engine.QTY_FIELD), _E(),
                 engine.AssistField(engine.MONEY_FIELD), _E(),
                 _E(), _L]),                            # 收尾 ⏎ ←
    "发出商品": engine.VoucherSpec(
        account="1243.14",
        assists=[engine.AssistField("客户号", "fixed", "01.01"), _E(),
                 engine.AssistField("订单号", lower=True), _E(),
                 engine.AssistField("商品类别"), _E(),
                 _E(2),
                 engine.AssistField(engine.QTY_FIELD), _E(),
                 engine.AssistField(engine.MONEY_FIELD), _E(),
                 _E(), _L]),
}


def fields_needed(spec: engine.VoucherSpec) -> list:
    """本凭证要从数据里取哪些字段（辅助核算里的「固定值」项不算）。"""
    return spec.all_field_names()


# ============================================================
# 主流程
# ============================================================
def run(args) -> int:
    spec = VOUCHERS[args.voucher]
    # 方向从命令行传进来覆盖预设（预设都是借方 —— 她那三张凭证原来就是借方）
    spec = dataclasses.replace(spec, side=args.side)
    need = fields_needed(spec)

    print("=" * 64)
    print(f"凭证：{args.voucher}")
    print(f"方向：{spec.side}")
    print(f"科目：{spec.account}")
    print(f"步骤（★ 按这个顺序执行）："
          f"{' → '.join(s.name if isinstance(s, engine.AssistField) else s.describe() for s in spec.normalized_steps())}")
    print("=" * 64)

    # ---------- 1. 读数据 ----------
    try:
        res = S.load(args.xlsx, sheet=args.sheet)      # 默认读四个字段
    except S.DataError as e:
        print("\n[数据有问题，没有开跑]")
        print("  " + str(e))
        return 1

    for w in res.warnings:
        print("  ! " + w)

    rows = res.rows

    # ---------- 2. 断点 ----------
    os.makedirs(LOG_DIR, exist_ok=True)
    ckpt = Checkpoint(os.path.join(LOG_DIR, f"断点_{args.voucher}.json"))

    if args.start_from:
        todo = [(f"{args.voucher}|{r['uid']}", r) for r in rows[args.start_from - 1:]]
        print(f"\n[指定起点] 从源表第 {args.start_from} 行开始，忽略断点")
    else:
        todo = [(f"{args.voucher}|{r['uid']}", r) for r in rows
                if not ckpt.is_done(f"{args.voucher}|{r['uid']}")]

    if not todo:
        print("\n这一张全部已完成，没有再要录的行。")
        return 0

    print(f"\n本凭证共 {len(rows)} 行；已完成 {len(rows) - len(todo)} 行；"
          f"本次要录 {len(todo)} 行。")

    # ---------- 3. 配置 + 数据校验（放在开跑之前） ----------
    try:
        spec.validate([r for _, r in todo])
    except ValueError as e:
        print(f"\n[配置或数据有问题，没有开跑]\n  {e}")
        return 1

    # ---------- 4. 空跑 ----------
    if args.dry_run:
        print("\n[空跑] 以下是将要录入的内容，一个键都不会按：\n")
        text = engine.summarize(spec, [r for _, r in todo])
        for line in text.splitlines():
            print("  " + line)
        print("\n确认无误后，去掉 --dry-run 正式跑。")
        return 0

    # ---------- 5. 开跑前确认 ----------
    if not args.yes:
        print("\n" + "!" * 64)
        print("开跑前请确认这三件事：")
        print("  1) 金蝶里已经新建好一张空白凭证，凭证字、日期都已填")
        print("  2) 贷方那几行已经手工填完")
        print("  3) 光标停在第一条【借方】分录的摘要栏")
        print("!" * 64)
        try:
            input("\n按回车开始（Ctrl+C 取消）... ")
        except EOFError:
            pass

    # ---------- 6. 录入 ----------
    journal = Journal(os.path.join(
        LOG_DIR, f"录入日志_{args.voucher}_{time.strftime('%Y%m%d_%H%M%S')}.csv"))
    g = Guard(title_keyword=args.title, paste_mode="smart",
              pause_scale=args.pause, check_focus=args.check_focus,
              journal=journal)

    done = 0
    try:
        g.attach()
        g.countdown(5)
        g.log_focus_info()          # 记一次「前台窗口是谁」，万一出问题好排查
        g.ensure_ready()

        t0 = time.time()

        _assists = spec.normalized_assists()

        def on_row(i, total, row):
            journal.line(voucher=args.voucher, account=spec.account,
                         debit=row.get(engine.MONEY_FIELD, ""),
                         note=f"第 {i} 行  " + "  ".join(
                             f"{a.name}={a.resolve(row)}" for a in _assists))
            brief = "  ".join(f"{a.name}={a.resolve(row)}" for a in _assists)
            print(f"    {i:>3}/{total}   {brief}   "
                  f"{engine.MONEY_FIELD}={row.get(engine.MONEY_FIELD, '')}")

        done = engine.execute(g, spec, [r for _, r in todo], on_row=on_row)
        # 每行都成功了才落断点
        for uid, _ in todo:
            ckpt.mark(uid)

        print(f"\n录入完成：{done} 行，用时 {time.time() - t0:,.0f} 秒。")
        print("★ 脚本【不替你保存】—— 请人工核对后自行保存凭证。")
        print(f"  日志：{os.path.join(LOG_DIR, '录入日志_*.csv')}")
        return 0

    except GuardError as e:
        g.alarm()
        print("\n" + "!" * 64)
        print("[已安全中止] " + str(e))
        print(f"成功录完 {done} 行；金蝶里现在停在第 {done + 1} 行附近。")
        print("怎么处理：")
        print("  1) 先人工看一眼当前这张凭证，把多录、错录的行删掉")
        print("  2) 把光标移到正确的位置，然后接着录：")
        print(f'     python autofill.py {args.voucher} "{args.xlsx}" --from {done + 1}')
        print("!" * 64)
        return 2

    except KeyboardInterrupt:
        print(f"\n[手动停止] 已录 {done} 行。")
        return 130

    finally:
        g.detach()


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="金蝶凭证自动录入（命令行版，与界面版共用引擎）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument("voucher", choices=list(VOUCHERS), help="凭证名")
    ap.add_argument("xlsx", nargs="?", default=DEFAULT_XLSX, help="成本分配表路径")
    ap.add_argument("--sheet", default="0", help="工作表名或序号（默认第一个）")
    ap.add_argument("--title", default="凭证录入",
                    help="金蝶窗口标题里稳定的一段文字，用来定位窗口")
    ap.add_argument("--side", choices=["借方", "贷方"], default="借方",
                    help="录哪一边。贷方 = 填金额前多按一次回车（跨过借方金额栏）")
    ap.add_argument("--pause", type=float, default=1.0,
                    help="全局节奏倍率，金蝶卡就调大（1.5 / 2.0）")
    ap.add_argument("--check-focus", action="store_true",
                    help="每次按键前检查前台窗口是不是金蝶。"
                         "默认关 —— 金蝶有多个窗口，容易误判成「不在金蝶上」")
    ap.add_argument("--dry-run", action="store_true", help="只打印要录的内容，不按键")
    ap.add_argument("--from", dest="start_from", type=int, default=0,
                    help="从第 N 行开始录（忽略断点）")
    ap.add_argument("--yes", action="store_true", help="跳过开跑前的确认")
    return ap


if __name__ == "__main__":
    a = build_parser().parse_args()
    try:
        a.sheet = int(a.sheet)
    except (TypeError, ValueError):
        pass
    sys.exit(run(a))
