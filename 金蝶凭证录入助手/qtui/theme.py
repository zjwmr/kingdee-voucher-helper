# -*- coding: utf-8 -*-
"""主题 token 与 QSS 生成。

★ 只有一份 token，明/暗两套值；缩放时把 scale 传进来，
  padding / radius / font-size 全从同一个 scale 派生 —— 这就是等比缩放的修复方式。
"""
from __future__ import annotations

THEMES = {
    "light": {
        "bg": "#f0f2f5", "surface": "#ffffff", "border": "#d9d9d9",
        "text": "#262626", "muted": "#8c8c8c", "primary": "#1677ff",
        "primary_on": "#0958d9", "hover": "#f5f5f5", "pressed": "#ebebeb",
        "track_off": "#bfbfbf", "header": "#fafafa", "danger": "#c05050",
        # 手工输入框：柔和淡蓝，与白底下拉框区分；左侧细线表示"附在前面那栏后面"
        "input_bg": "#f2f6fc", "input_border": "#c9d6e8",
        "input_accent": "#7fa8dc",
    },
    "dark": {
        "bg": "#141414", "surface": "#1f1f1f", "border": "#3a3a3a",
        "text": "#e6e6e6", "muted": "#9a9a9a", "primary": "#177ddc",
        "primary_on": "#0e6bc0", "hover": "#2a2a2a", "pressed": "#333333",
        "track_off": "#4a4a4a", "header": "#262626", "danger": "#f07878",
        "input_bg": "#222b36", "input_border": "#3d4d60",
        "input_accent": "#53769e",
    },
}

QSS = """
* {{
    font-family: "Microsoft YaHei UI";
    font-size: {fs}px;
    color: {text};
}}
QWidget {{ background: {bg}; }}
QFrame#Card {{
    background: {surface};
    border: 1px solid {border};
    border-radius: {r_card}px;
}}
QLabel {{ background: transparent; color: {text}; }}
QLabel#Title {{ font-weight: bold; font-size: {fs_title}px; }}
QLabel#Muted {{ color: {muted}; }}
QToolTip {{
    background: {surface}; color: {text};
    border: 1px solid {border}; border-radius: {r_ctrl}px;
    padding: {pad_v}px {pad_h}px;
    font-size: {fs}px;
}}
QLabel#CardTitle {{ background: {surface}; font-weight: bold; font-size: {fs_title}px; }}

QPushButton, QToolButton {{
    background: {surface};
    border: 1px solid {border};
    border-radius: {r_ctrl}px;
    padding: {pad_v}px {pad_h}px;
    min-height: {ctrl_h}px;
}}
/* 行尾按钮：两字标签，左右 padding 必须收窄，否则 38px 里塞不下 */
QPushButton#StepBtn, QToolButton#StepBtn {{
    font-size: {fs_title}px; font-weight: bold;
    padding: {pad_v}px 2px;
}}
QPushButton#DeleteBtn, QToolButton#DeleteBtn {{
    color: {danger}; font-size: {fs_title}px; font-weight: bold;
    padding: {pad_v}px 2px;
}}
QPushButton:hover, QToolButton:hover {{ background: {hover}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {pressed}; }}
QPushButton:disabled {{ color: {muted}; background: {bg}; }}
QPushButton#Accent {{
    background: {primary}; border-color: {primary}; color: #ffffff;
    font-weight: bold; padding: {pad_v}px {pad_h2}px;
}}
QPushButton#Accent:hover {{ background: {primary_on}; }}

QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: {field};
    border: 1px solid {border};
    border-radius: {r_ctrl}px;
    padding: {pad_x}px {pad_v}px;
    min-height: {ctrl_h}px;
    selection-background-color: {primary};
}}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {primary}; }}
/* 手工输入框：淡色底 + 左侧强调线 —— 一眼看出它是前面那栏的"附框" */
QLineEdit#InputField {{
    background: {input_bg};
    border: 1px solid {input_border};
    border-left: 3px solid {input_accent};
    border-radius: {r_ctrl}px;
    padding: {pad_x}px {pad_x}px {pad_x}px {pad_x2}px;
}}
QLineEdit#InputField:focus {{ border-color: {primary}; border-left-color: {primary}; }}
QLineEdit#InputField:disabled {{
    background: {header}; border-color: {border};
    border-left-color: {border}; color: {muted};
}}
QComboBox::drop-down {{ border: none; width: {icon}px; }}

QCheckBox {{ spacing: {pad_x}px; }}
QCheckBox::indicator {{ width: {icon}px; height: {icon}px; border-radius: 3px;
                       border: 1px solid {border}; background: {field}; }}
QCheckBox::indicator:checked {{ background: {primary}; border-color: {primary}; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: {bg}; width: {sb}px; }}
QScrollBar::handle:vertical {{ background: {border}; border-radius: {r_ctrl}px; }}
QScrollBar:horizontal {{ background: {bg}; height: {sb}px; }}
QScrollBar::handle:horizontal {{ background: {border}; border-radius: {r_ctrl}px; }}

QSplitter::handle {{ background: {bg}; width: {sash}px; }}
QSplitter::handle:hover {{ background: {primary}; }}

QTableWidget, QTreeWidget {{
    background: {surface};
    alternate-background-color: {header};
    border: 1px solid {border};
    border-radius: {r_ctrl}px;
    gridline-color: {border};
}}
QHeaderView::section {{ background: {header}; border: none; padding: {pad_v}px; }}

QTextEdit#Log {{ background: {surface}; border: 1px solid {border};
                 border-radius: {r_ctrl}px; color: {muted}; }}
"""


def build_qss(theme: str, scale: float = 1.0) -> str:
    """生成整张 QSS。scale 只在这里换算一次，全局统一。"""
    t = THEMES[theme].copy()
    t["field"] = t["bg"] if theme == "dark" else "#ffffff"
    s = scale
    t.update(
        fs=max(8, round(10 * s)),
        fs_title=max(9, round(10 * s)),
        r_card=max(6, round(12 * s)),
        r_ctrl=max(3, round(6 * s)),
        pad_v=max(2, round(4 * s)),
        pad_h=max(5, round(12 * s)),
        pad_h2=max(7, round(16 * s)),
        pad_x=max(2, round(4 * s)),
        pad_x2=max(3, round(6 * s)),
        ctrl_h=max(20, round(26 * s)),
        icon=max(9, round(12 * s)),
        sb=max(6, round(9 * s)),
        sash=max(6, round(10 * s)),
    )
    # 统一派生 font-size 变量，避免"字号变了但 padding 没变"的失真
    t["t"] = t
    return QSS.format(**t)
