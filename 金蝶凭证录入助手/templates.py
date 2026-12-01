# -*- coding: utf-8 -*-
"""
单据模板的存取（JSON）
=====================

一个模板 = 一份「步骤列表 + 科目 + 方向」。存成 JSON 之后，
领料单、出库单、凭证各自一份，界面上切换就行，不用改代码。

文件放在程序旁边的 `模板/` 目录里（打包成 exe 后就是 exe 旁边），
所以换台电脑只要把整个文件夹拷过去。

文件格式（format=1）：

    {
      "format": 1,
      "name": "发出商品",
      "note": "贷方那一边，客户号固定 01.01",
      "saved_at": "2026-11-28 22:10:03",
      "spec": {
        "account": "1243.14",
        "side": "借方",
        "steps": [
          {"kind": "field", "name": "客户号", "mode": "fixed",
           "fixed": "01.01", "lower": false},
          {"kind": "key", "key": "enter", "times": 1, "note": "离开本栏"}
        ]
      }
    }

★ 为什么要带 `format`：以后加了"等待""断言"这类新步骤，老模板要能认出来
  并给出清楚的提示，而不是默默读错。
"""

from __future__ import annotations

import json
import os
import re
import sys
import time

import engine


FORMAT = 1
TPL_DIRNAME = "模板"
TPL_SUFFIX = ".json"


# ============================================================
# 目录
# ============================================================
def app_dir() -> str:
    """
    程序所在目录。

    打包成 exe 后 `sys.frozen` 为真，要拿 exe 的目录（不是临时解包目录）；
    源码运行时就是本文件所在目录。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def template_dir(directory: str | None = None) -> str:
    d = directory or os.path.join(app_dir(), TPL_DIRNAME)
    os.makedirs(d, exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    """
    把模板名变成一个安全的文件名。

    ★ 这一步是安全边界：模板名是用户输入的，
      不处理的话 `..\\..\\x` 能写到程序目录外面去。
      这里只留字母/数字/汉字/下划线/连字符。
    """
    name = (name or "").strip()
    name = re.sub(r"[\\/:*?\"<>|\r\n\t]", "", name)
    name = name.replace("..", "")
    return name.strip(" .")[:40]


def _path(name: str, directory: str | None = None) -> str:
    safe = _safe_name(name)
    if not safe:
        raise ValueError("模板名不能为空（也不能只有符号）")
    return os.path.join(template_dir(directory), safe + TPL_SUFFIX)


# ============================================================
# 步骤 <-> dict
# ============================================================
def step_to_dict(step) -> dict:
    if isinstance(step, engine.KeyStep):
        return {"kind": "key", "key": step.key,
                "times": int(step.times), "note": step.note}
    return {"kind": "field", "name": step.name, "mode": step.mode,
            "fixed": step.value, "lower": bool(step.lower)}


def step_from_dict(d: dict):
    kind = (d or {}).get("kind", "field")
    if kind == "key":
        key = str(d.get("key", "enter")).lower()
        if key not in engine.KEY_CHOICES:
            raise ValueError(
                f"模板里有不支持的按键「{key}」。\n"
                f"允许的键：{'、'.join(engine.KEY_LABELS[k] for k in engine.KEY_CHOICES)}")
        try:
            times = int(d.get("times", 1))
        except (TypeError, ValueError):
            times = 1
        if not (1 <= times <= engine.KEY_MAX_TIMES):
            raise ValueError(f"模板里有个按键次数是 {times}，超出 1~{engine.KEY_MAX_TIMES}")
        return engine.KeyStep(key, times, str(d.get("note", "")))

    if kind != "field":
        raise ValueError(f"模板里有不认识的步骤类型「{kind}」（可能是新版本存的）")

    name = str(d.get("name", "")).strip()
    if not name:
        raise ValueError("模板里有一行「录入数据」没写名字")
    mode = "fixed" if d.get("mode") == "fixed" else "data"
    return engine.AssistField(name, mode, str(d.get("fixed", "")),
                              bool(d.get("lower", False)))


# ============================================================
# 模板 <-> dict / 文件
# ============================================================
def to_dict(name: str, spec: engine.VoucherSpec, note: str = "") -> dict:
    return {
        "format": FORMAT,
        "name": _safe_name(name) or "未命名",
        "note": note or "",
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "spec": {
            "account": spec.account,
            "side": spec.side,
            "steps": [step_to_dict(s) for s in spec.normalized_steps()],
        },
    }


def _migrate_credit(steps: list) -> list:
    """
    把老模板里的「side=贷方」翻译成一条显式步骤。

    2026-11-28 之前，"贷方比借方多按一次回车"是记在 side 字段上的隐藏行为。
    现在「录哪一边」这个开关已经删掉了 —— 那就把它变成列表里的一行，
    插在「金额」之前（找不到金额就放最后）。这样看得见，也改得动。
    """
    for i, s in enumerate(steps):
        if isinstance(s, engine.AssistField) and s.name == engine.MONEY_FIELD:
            return steps[:i] + [engine.KeyStep("enter", 1, "跨过借方金额栏")] + steps[i:]
    return steps + [engine.KeyStep("enter", 1, "跨过借方金额栏")]


def from_dict(d: dict) -> tuple:
    """返回 (spec, meta)。meta 里有 name / note / saved_at。"""
    if not isinstance(d, dict):
        raise ValueError("这个文件不是模板（最外层不是 JSON 对象）")

    fmt = d.get("format")
    if fmt is None:
        raise ValueError("这个文件没有 format 字段，不像是本程序存的模板")
    if int(fmt) > FORMAT:
        raise ValueError(
            f"这个模板是用更新版本的助手存的（format={fmt}），当前程序只认到 {FORMAT}。\n"
            "请先把助手升级到同一版本。")

    spec_d = d.get("spec") or {}
    steps_d = spec_d.get("steps") or []
    if not steps_d:
        raise ValueError("模板里一个步骤都没有")

    steps = [step_from_dict(x) for x in steps_d]

    side = spec_d.get("side", engine.SIDE_DEBIT)
    if side not in engine.SIDES:
        raise ValueError(f"模板里的方向「{side}」不认识")

    # 老模板的「贷方」转成显式步骤，然后统一按借方处理（方向开关已删除）
    if side == engine.SIDE_CREDIT:
        steps = _migrate_credit(steps)
        side = engine.SIDE_DEBIT

    # 老模板的「科目」存在 spec.account 里；现在科目是列表第一行，补出来
    account = str(spec_d.get("account", "")).strip()
    has_acct = any(isinstance(x, engine.AssistField) and x.name == engine.ACCOUNT_FIELD
                   for x in steps)
    if account and not has_acct:
        steps = ([engine.AssistField(engine.ACCOUNT_FIELD, "fixed", account),
                  engine.KeyStep("enter", 1, "离开科目栏")] + steps)
        account = ""            # 已经进步骤了，别再让引擎补一遍

    spec = engine.VoucherSpec(account=account, assists=steps, side=side)
    meta = {"name": d.get("name", ""), "note": d.get("note", ""),
            "saved_at": d.get("saved_at", "")}
    return spec, meta


def save(name: str, spec: engine.VoucherSpec, note: str = "",
         directory: str | None = None) -> str:
    path = _path(name, directory)
    data = to_dict(name, spec, note)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def load(name: str, directory: str | None = None) -> tuple:
    path = _path(name, directory)
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    spec, meta = from_dict(d)
    meta["path"] = path
    return spec, meta


def list_templates(directory: str | None = None) -> list:
    """按文件名排序列出所有模板名（不含 .json）。"""
    d = template_dir(directory)
    out = []
    for fn in sorted(os.listdir(d)):
        if fn.lower().endswith(TPL_SUFFIX):
            out.append(fn[:-len(TPL_SUFFIX)])
    return out


def delete(name: str, directory: str | None = None) -> None:
    path = _path(name, directory)
    if os.path.exists(path):
        os.remove(path)
    else:
        raise ValueError(f"没有这个模板：{name}")


def exists(name: str, directory: str | None = None) -> bool:
    try:
        return os.path.exists(_path(name, directory))
    except ValueError:
        return False
