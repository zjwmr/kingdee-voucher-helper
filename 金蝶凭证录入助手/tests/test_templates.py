# -*- coding: utf-8 -*-
"""
模板存取（templates.py）的测试
==============================

重点盯四件事：
  1. 存下去再读回来，生成的按键序列必须一字不差（round-trip）
  2. 模板名不能变成路径穿越（`..\\..\\x` 这类）
  3. 未来版本的模板要给出清楚提示，不能默默读错
  4. 坏文件要报错，不能崩
"""

import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine                                                   # noqa: E402
import templates as TPL                                         # noqa: E402


A = engine.AssistField
K = engine.KeyStep
ROW = {"订单号": "tx26w008", "商品类别": "014",
       engine.QTY_FIELD: "24300", engine.MONEY_FIELD: "160027"}


def main() -> int:
    print("=" * 60)
    failed = 0

    def check(label, ok, extra=""):
        nonlocal failed
        if ok:
            print(f"    [通过] {label}")
        else:
            failed += 1
            print(f"    [不符] {label}　{extra}")

    tmp = tempfile.mkdtemp(prefix="tpl_test_")
    try:
        spec = engine.VoucherSpec(
            account="1243.14",
            assists=[A("客户号", "fixed", "01.01"), K("enter", 1, "离开本栏"),
                     A("订单号", lower=True), K("enter", 1),
                     A("商品类别"), K("enter", 2, "跳过单位、汇率"),
                     A(engine.QTY_FIELD), K("enter", 1),
                     A(engine.MONEY_FIELD), K("enter", 1),
                     K("left", 1)])

        # ---------- 1. round-trip ----------
        print("\n【1】存下去再读回来")
        d = TPL.to_dict("发出商品", spec, note="贷方")
        spec2, meta = TPL.from_dict(d)

        same = engine.build_actions(spec, ROW) == engine.build_actions(spec2, ROW)
        check("按键序列一字不差", same,
              f"原 {len(engine.build_actions(spec, ROW))} 个动作 / "
              f"回 {len(engine.build_actions(spec2, ROW))} 个")
        # 科目现在以「步骤」形式回来（老模板存在 account 里，读的时候转成第一行）
        first = spec2.normalized_assists()[0]
        check("科目变成了第一行步骤，值没丢",
              first.name == engine.ACCOUNT_FIELD and first.resolve({}) == "1243.14",
              f"{first.name}={first.resolve({})}")
        check("方向归一成借方、备注还在",
              spec2.side == engine.SIDE_DEBIT and meta["note"] == "贷方",
              f"{spec2.side} / {meta['note']}")
        # 回读后比原配置正好多两步：科目 + 它的回车（老模板只存 account 不存步骤）
        kinds2 = [type(x).__name__ for x in spec2.normalized_steps()]
        kinds0 = [type(x).__name__ for x in spec.normalized_steps()]
        check("回读后只多出科目那两步，其余顺序不变",
              kinds2 == ["AssistField", "KeyStep"] + kinds0,
              str(kinds2[:4]))

        # JSON 必须能序列化（这是"存成文件"的前提）
        try:
            txt = json.dumps(d, ensure_ascii=False)
            check("能序列化成 JSON 文本", len(txt) > 100, str(len(txt)))
        except Exception as e:
            check("能序列化成 JSON 文本", False, repr(e))

        # ---------- 1.5 老模板的「贷方」要转成显式步骤 ----------
        print("\n【1.5】老模板兼容：贷方 → 显式 Enter")
        old = TPL.to_dict("老贷方", spec)
        old["spec"]["side"] = "贷方"            # 模拟 2026-11-28 之前存的模板
        spec_old, _meta_old = TPL.from_dict(old)

        check("载入后方向被归一成借方（开关已删）",
              spec_old.side == engine.SIDE_DEBIT, spec_old.side)
        check("贷方那一下变成了看得见的一步",
              any(isinstance(s, engine.KeyStep) and "跨过" in s.note
                  for s in spec_old.normalized_steps()),
              str([s.describe() for s in spec_old.normalized_steps()
                   if isinstance(s, engine.KeyStep)]))

        steps = list(spec.normalized_steps())
        mi = next(k for k, s in enumerate(steps)
                  if isinstance(s, engine.AssistField)
                  and s.name == engine.MONEY_FIELD)
        manual = engine.VoucherSpec(
            account="1243.14",
            assists=steps[:mi] + [K("enter", 1, "跨过借方金额栏")] + steps[mi:])
        check("按键序列与「手工加那一步」完全等价",
              engine.build_actions(spec_old, ROW) == engine.build_actions(manual, ROW),
              f"{len(engine.build_actions(spec_old, ROW))} vs "
              f"{len(engine.build_actions(manual, ROW))}")

        print("\n【2】文件读写")
        path = TPL.save("发出商品", spec, "贷方那一张", directory=tmp)
        check("存成了文件", os.path.exists(path), path)
        check("文件名就是模板名", os.path.basename(path) == "发出商品.json",
              os.path.basename(path))

        names = TPL.list_templates(tmp)
        check("列表里能看到它", names == ["发出商品"], str(names))

        spec3, meta3 = TPL.load("发出商品", directory=tmp)
        check("读回来的按键序列不变",
              engine.build_actions(spec3, ROW) == engine.build_actions(spec, ROW))

        TPL.save("领料单", engine.VoucherSpec(
            account="5001", assists=[A("物料"), K("enter", 1)]), directory=tmp)
        check("能存第二个模板", TPL.list_templates(tmp) == ["发出商品", "领料单"],
              str(TPL.list_templates(tmp)))

        TPL.delete("领料单", directory=tmp)
        check("能删掉一个", TPL.list_templates(tmp) == ["发出商品"],
              str(TPL.list_templates(tmp)))

        # ---------- 3. 模板名安全 ----------
        print("\n【3】模板名不能变成路径穿越")
        check("`../x` 里的斜杠被去掉",
              TPL._safe_name("../x") == "x", TPL._safe_name("../x"))
        check("`../../etc/passwd` 跑不出模板目录",
              os.sep not in TPL._safe_name("../../etc/passwd"),
              TPL._safe_name("../../etc/passwd"))
        for bad in ("", "   ", "..", "///"):
            try:
                TPL.save(bad, spec, directory=tmp)
                failed += 1
                print(f"    [不符] 模板名 {bad!r} 本该被拒绝")
            except ValueError:
                print(f"    [通过] 模板名 {bad!r} 被拒绝")

        # ---------- 4. 坏文件 ----------
        print("\n【4】坏文件要报清楚，不能崩")

        def bad(label, obj):
            nonlocal failed
            try:
                TPL.from_dict(obj)
                failed += 1
                print(f"    [不符] {label}：本该报错")
            except ValueError as e:
                print(f"    [通过] {label}：{str(e).splitlines()[0][:34]}")
            except Exception as e:
                failed += 1
                print(f"    [不符] {label}：抛了非 ValueError（{type(e).__name__}）")

        bad("不是对象", ["a", "b"])
        bad("没有 format", {"spec": {"steps": [{"kind": "field", "name": "x"}]}})
        bad("format 太新", {"format": 99, "spec": {"steps": [{"kind": "field", "name": "x"}]}})
        bad("没有步骤", {"format": 1, "spec": {"steps": []}})
        bad("按键不在白名单", {"format": 1, "spec": {"steps": [
            {"kind": "key", "key": "delete", "times": 1}]}})
        bad("次数越界", {"format": 1, "spec": {"steps": [
            {"kind": "key", "key": "enter", "times": 99}]}})
        bad("字段没名字", {"format": 1, "spec": {"steps": [
            {"kind": "field", "name": "  "}]}})
        bad("步骤类型不认识", {"format": 1, "spec": {"steps": [
            {"kind": "wait", "ms": 100}]}})

        # 文件本身坏了（不是 JSON）
        broken = os.path.join(tmp, "坏文件.json")
        with open(broken, "w", encoding="utf-8") as f:
            f.write("{ 这不是 json")
        try:
            TPL.load("坏文件", directory=tmp)
            failed += 1
            print("    [不符] 坏 JSON 本该报错")
        except ValueError:
            print("    [通过] 坏 JSON 会报错（json 的解析错误被正常抛出）")
        except json.JSONDecodeError:
            print("    [通过] 坏 JSON 会报错（JSONDecodeError）")

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 60)
    if failed:
        print(f"共 {failed} 项不符。")
        return 1
    print("全部通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
