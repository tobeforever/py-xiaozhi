"""FPI GUI 图标设置。

本模块只负责把打包图标应用到 Qt 运行时，避免把 FPI 定制逻辑散落在 GUI 主流程中。
"""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from src.logging import get_logger
from src.utils.resource_finder import get_assets_dir

logger = get_logger()


def apply_application_icon(app: QApplication) -> None:
    """为 GUI 应用设置窗口和任务栏图标。

    打包后的 EXE 继续使用主版本原有图标；运行时窗口和任务栏图标则由
    QApplication.windowIcon 提供，因此这里显式加载 assets 下的原图标。
    """
    if sys.platform == "win32":
        _set_windows_app_user_model_id()

    icon_path = _get_icon_path()
    if not icon_path:
        logger.warning("未找到应用图标，跳过 GUI 图标设置")
        return

    app.setWindowIcon(QIcon(str(icon_path)))
    logger.info(f"GUI 应用图标已设置: {icon_path}")


def _get_icon_path():
    """按平台优先级获取运行时图标路径。"""
    assets_dir = get_assets_dir()
    candidates = ["icon.png"]

    for name in candidates:
        path = assets_dir / name
        if path.exists():
            return path

    return None


def _set_windows_app_user_model_id() -> None:
    """设置 Windows AppUserModelID，帮助任务栏正确关联应用图标。"""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "com.fpi.water-station-ai-assistant"
        )
    except Exception as exc:
        logger.debug(f"设置 Windows AppUserModelID 失败: {exc}")