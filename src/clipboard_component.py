"""Streamlit 剪贴板截图组件。"""
from __future__ import annotations
from pathlib import Path
import streamlit.components.v1 as components

_COMPONENT = components.declare_component(
    "clipboard_image",
    path=str(Path(__file__).resolve().parent / "clipboard_component" / "frontend"),
)

def clipboard_image(key: str):
    return _COMPONENT(key=key, default=None)
