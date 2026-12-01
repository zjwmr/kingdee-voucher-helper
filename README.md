# 金蝶凭证录入助手

给会计新人用的批量凭证录入工具。把一张凭证上百行重复分录，从手工逐格填写变成「准备数据 → 预览 → 一键录入」。

**当前版本：`v2026-12-01.1-qt1`**（窗口标题栏可见）

## 它解决什么

- 数据只进来一次：从 Excel 粘贴，解析后统一映射，不再在三个脚本里各写一遍（那会造成同一订单写成不同编码、金蝶还不报错）
- 按键前先验窗口状态，出错立即停，逐行日志可追溯
- 图形界面里把「录入步骤」摆成可见列表：新增字段、按某个键、调整顺序都在界面上完成，没有隐藏行为

## 直接下载运行

下载本仓库的 `金蝶凭证录入助手_Qt版_exe.zip`，解压后双击 `KingdeeVoucherHelper_Qt.exe`。
不需要装 Python。第一次运行 Windows 可能提示「已保护你的电脑」→ 更多信息 → 仍要运行（没买数字签名）。

界面详细用法见源码包中的 `使用说明_exe版.txt`。

## 从源码运行

源码在 `金蝶凭证录入助手/` 目录下。用 Python 3.11 + PySide6 6.12.0：

```bash
pip install PySide6 pydirectinput
cd 金蝶凭证录入助手
python -m qtui.app          # Qt 版（当前默认）
```

`启动界面_Qt.bat` 里写死了本机 Python 3.11 的绝对路径，换机器请直接改它或走上面的命令。

> 注意：WorkBuddy 自带的 Python 3.14 没有装 PySide6，跑界面测试也会失败；用系统 Python 3.11。

## 测试

四个套件，全部无需真实金蝶：

```bash
python tests/test_engine.py                  # 按键序列 / 解析 / 映射 / 校验
python tests/test_templates.py               # 模板存取 / 路径穿越 / 坏文件
python -m unittest qtui.tests.test_qt_gui    # Qt 界面（18 项，需 PySide6）
python tests/test_gui.py                     # 旧 tkinter 界面（历史参考）
```

## 目录说明

| 路径 | 作用 |
|---|---|
| `qtui/` | **当前前端**（PySide6）：布局、主题、缩放、步骤行 |
| `engine.py` | 按键序列引擎，界面与命令行共用；两个前端都没改过它 |
| `guard.py` | 时序守卫：窗口检查、键盘输入、日志、安全中止 |
| `templates.py` | 模板存取（含文件名防路径穿越） |
| `source.py` / `autofill.py` | 数据层与命令行版 |
| `gui.py` | 旧 tkinter 前端，保留作历史参考，**不是当前入口** |
| `original/` | 最初的三个脚本，存档对照 |
| `docs/` | 从 tkinter 重写为 Qt 的诊断与方案 |

## 两个 zip 的区别

- `金蝶凭证录入助手_源码.zip` — 全部源码、文档、测试、打包配置
- `金蝶凭证录入助手_Qt版_exe.zip` — 可直接运行的 exe 发布包（含重写文档）

## 合规提醒

脚本不替你保存凭证；录完必须人工核对。制单/审核/记账要分离，向主管报备脚本使用，原始依据留存可追溯。
