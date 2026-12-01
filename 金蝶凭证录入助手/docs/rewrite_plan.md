# 前端重写方案（PySide6 / Qt）

## 选型：PySide6

| 候选 | 结论 |
|---|---|
| **PySide6** | ✅ 选它。Qt 官方绑定，**LGPL 许可可商用免费**；C++ 布局引擎；QSS 样式表；原生高 DPI；原生 QSplitter |
| PyQt6 | 功能等价，但 GPL/商业许可，对她在公司用有合规成本 |
| CustomTkinter | 仍是 tkinter 内核，解决不了 105ms 重排和两套单位问题 |
| Electron/pywebview | 体积大、与 Python 引擎通信多一层；本地桌面凭证工具不划算 |

## 重写范围

**全部替换**：`gui.py`（约 1700 行 tkinter 界面）
**完全保留不动**（接口与数据结构）：
- `engine.py` — VoucherSpec / AssistField / KeyStep / build_actions / sequence_text / templates 兼容
- `templates.py` — 模板读写
- `guard.py` — 时序守卫
- `source.py` — 数据层
- `autofill.py` — CLI 入口（保持可用）

新旧 GUI 都调用同一套后端，行为等价；测试 `test_engine.py` / `test_templates.py` 原样通过。

## 新目录结构

```
qtui/
  __init__.py
  app.py            # QApplication 入口、高 DPI 设置、全局 scale
  theme.py          # 明/暗两套 QSS，由同一份 token 生成
  scale.py          # 统一缩放：scale = f(window_width)，驱动字体/QSS/图标/尺寸
  main_window.py    # 主窗口、QSplitter、面板装配
  step_row.py       # 一行录入步骤（类型/名称/来源/值/开关/备注/排序）
  cards.py          # SectionCard（圆角卡片）、StepList、TemplateBar、LogPanel
  controls.py       # QSwitch（胶囊开关）、QStepper（次数）、QRowButtons
  log.py            # 日志队列 → Qt 信号（QThread 安全）
  tests/
    test_qt_gui.py  # 用 QTest 验证布局、缩放、主题、分隔条
启动界面_Qt.bat
```

## 关键组件改造

| 旧（tkinter） | 新（Qt） | 改善 |
|---|---|---|
| `Card` Canvas 自绘圆角 | `QFrame` + QSS `border-radius: 12px` | 无生命周期冲突，主题切换一行 QSS |
| `ToggleSwitch` Canvas | `QAbstractButton` 自绘 / QSS 状态 | 真·按钮语义，键盘可达，状态可访问 |
| `Stepper` Canvas | `QWidget` + QToolButton + QLabel | 原生点击/焦点/悬浮状态 |
| `RowButtons` Canvas | 三个 `QToolButton`，布局管理器固定右侧 | 原生命中区与工具提示 |
| `root.columnconfigure(minsize)` 分隔条 | `QSplitter` | 原生拖拽、双栏联动、最小尺寸 `setMinimumWidth` |
| `tk.Text` 日志（队列 + after 泵） | `QTextEdit` + Qt 信号槽 | 线程安全，不需要手工泵 |
| `bind_all("<MouseWheel>")` 抢滚动 | `QScrollArea` 原生滚轮 | 不再抢控件滚轮，双触发问题消失 |
| 命名字体 + 手工改 8 处尺寸 | 单一 `scale` 派生 | 无“两套单位”补丁 |

## 等比缩放怎么修

**核心**：Qt 里只有一套单位体系（逻辑像素），配合 QSS 与布局，缩放只需一个入口。

1. **高 DPI 交给 Qt**：启动前设置
   `QApplication.setHighDpiScaleFactorRoundingPolicy(PassThrough)`，
   系统缩放下控件和字体天然一致（tkinter 没有这个）。
2. **应用级缩放**：`scale = clamp(window.width() / 1240, 0.75, 1.6)`
3. **单一派生**：
   - 字体：`QFont.setPointSizeF(base * scale)`，全界面只认这一个字体对象
   - QSS：从同一份 token 生成（padding / radius / border-width 全部乘 scale）
   - 自绘控件：`setFixedSize(base_w * scale, base_h * scale)`
   - 布局：QHBoxLayout/QVBoxLayout 按 stretch 自动分配，无需手工改列宽
4. **实时应用**：挂在 `resizeEvent`，每帧只改 QSS 字符串 + 字体对象，
   **不再逐控件重排**，也不会出现“容器变了里面没变”。

## 响应式与交互状态

- `QSplitter` 左右两栏比例自由拖，双击手柄恢复默认，`setCollapsible(True/False)`
- 左栏 `QScrollArea` 随内容自动出现滚动条；滚轮只作用于滚动区，不抢控件
- 所有按钮有 hover / pressed / disabled / focus 四态（QSS `:hover/:pressed/:disabled/:focus`）
- 暗色主题：切换一份 QSS，无逐控件刷色
- 模板下拉、粘贴框、预览表保持原行为；CLI `autofill.py` 不受影响

## 风险与对策

| 风险 | 对策 |
|---|---|
| PySide6 体积大（exe ~60–80MB） | 用 PyInstaller `--exclude-module` 去掉未用模块；可接受 |
| 键盘录入与 Qt 事件循环冲突 | `engine.py` 保持独立线程；Qt 主线程只做 UI；信号槽通信 |
| 现有测试针对 tkinter | 引擎/模板测试原样跑；新增 Qt 测试用 `QTest` |
| 用户习惯旧界面 | 布局、文字、按钮位置保持一致；版本号升 `2026-11-29.2-qt1` |
