# 现有 tkinter 前端病因清单（重写依据）

## 一、UI 渲染异常

### 1. Canvas 卡片：`delete("all")` 删掉内容窗口
`Card.redraw()` 原本用 `delete("all")`，把 `create_window` 出来的内容容器一起删掉，
卡片塌成 1×1，行全部消失。修法是给装饰层打 `tags="deco"`。
→ 根因：**用 Canvas 冒充容器**，这两套生命周期本来就不该混在一起。

### 2. Canvas 的 reqwidth 不跟内容走
`left_inner.winfo_reqwidth()` 量不到真实内容宽度，导致左栏估窄，
行内「小写」开关和备注框被裁掉。必须在 `_on_body` 手动 `configure(width=...)`，
还要通知 App 重算左栏 → 形成回调环，越修越脆。

### 3. 自绘控件没登记，`repaint` 名字对不上
- `_Painted.register` 被 tkinter 自带 `Misc.register` 覆盖 → 控件没登记
- `apply_theme` 调 `repaint()`，`Card` 只有 `redraw()` → 6 张卡片全部
  `AttributeError`，被 `except: pass` 吞掉，暗色主题静默失效
- 行号切片编辑导致三个方法各定义两次，实际生效的是旧版本
→ 根因：**没有编译器/类型检查兜底**，Python 运行时才发现，且异常被吞。

### 4. 拖动性能：控件数量决定一切
实测（1240×840、12 行步骤）：
```
空窗口                     4.3ms/帧
空窗口 + 50 ttk 控件      41.6ms/帧
本程序全显示             104.9ms/帧（≈10fps）
```
关闭全部 `<Configure>` 绑定后仍 100ms → 不是事件处理，是**全量重排**。
暂停渲染能把数字压到 35ms，但用户要求删除该机制，于是回到 105ms。
→ 根因：**tkinter 每帧重排所有子控件，没有布局缓存/脏区更新**。

### 5. 分隔条命中区被内部控件挤窄
`ttk.Frame(width=10)` 允许子控件决定尺寸，内部 2px 细线把命中区压成 2px，
几乎点不中。必须 `pack_propagate(False)`。
→ 根因：**布局管理器的尺寸协商语义不直观**。

## 二、等比缩放失效

### 1. 两套单位，无法统一
- 字体：point（`("Microsoft YaHei UI", 10)`）
- Entry/Combobox width：**字符数**
- Canvas 几何：**像素**
- pack/grid padding：**像素**

我之前的做法是分别改字体名、style padding、每个自绘控件的 width/height，
任何一处漏掉就“比例失真”。这不是一个机制，是七八处手工补丁。

### 2. 命名字体被 GC 删除
`tkinter.font.Font` 的 `__del__` 会删掉命名字体；不保留引用就突然变回默认字体。

### 3. 缩放无法实时
缩放只在“停手 220ms”后应用，拖动过程中比例是错的；
要做到实时，就得每帧重排（回到 105ms）。
→ 根因：**tkinter 没有 transform/zoom 概念**，缩放 = 重建尺寸，必然重排。

## 三、重写要解决的核心矛盾

| 矛盾 | tkinter 里的结果 | Qt 里的解法 |
|---|---|---|
| 圆角卡片 | Canvas 冒充容器，生命周期打架 | QWidget + QSS `border-radius`，原生 |
| 等比缩放 | 两套单位手工补丁 | 单一 scale + QSS/字体/布局统一派生 |
| 响应式 | 手动 grid + 重算列宽 | QHBoxLayout/QVBoxLayout + QSplitter 自动 |
| 拖动性能 | 105ms/帧 | C++ 布局引擎 + 脏区重绘 |
| 主题切换 | 逐控件刷色，漏一个就白块 | 一张 QSS，整体切换 |
| 类型安全 | 方法名冲突、重复定义静默失败 | PySide6 + 静态检查可发现 |
