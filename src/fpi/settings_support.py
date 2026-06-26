"""FPI settings helpers used by the main Qt settings model.

The Qt model must expose properties to QML, but FPI-specific config paths,
validation, snapshots, and test calls live here to keep main UI models thin.
"""

import asyncio
import json
from typing import Any

FPI_LOG_LEVEL_PATH = "FPI_OPTIONS.SOFT_OPTIONS.LOG_LEVEL"
SMART_SPEAKER_MODE_PATH = "FPI_OPTIONS.SOFT_OPTIONS.SMART_SPEAKER_MODE"
DYNAMIC_MCP_AUTO_REFRESH_ENABLED_PATH = (
    "FPI_OPTIONS.MCP_OPTIONS.SOFT_API.AUTO_REFRESH_ENABLED"
)
DYNAMIC_MCP_BASE_URL_PATH = "FPI_OPTIONS.MCP_OPTIONS.SOFT_API.BASE_URL"
DYNAMIC_MCP_REFRESH_INTERVAL_MINUTES_PATH = (
    "FPI_OPTIONS.MCP_OPTIONS.SOFT_API.AUTO_REFRESH_INTERVAL_MINUTES"
)
DYNAMIC_MCP_FETCH_TIMEOUT_SECONDS_PATH = (
    "FPI_OPTIONS.MCP_OPTIONS.SOFT_API.FETCH_TIMEOUT_SECONDS"
)
SECOND_MODEL_PROTOCOL_PATH = "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_PROTOCOL"
SECOND_MODEL_BASE_URL_PATH = "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_BASE_URL"
SECOND_MODEL_API_KEY_PATH = "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_API_KEY"
SECOND_MODEL_NAME_PATH = "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_NAME"
SECOND_MODEL_TIMEOUT_SECONDS_PATH = (
    "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_TIMEOUT_SECONDS"
)


def normalize_int_option(value: Any, default: int, minimum: int = 1) -> int:
    """Return a bounded integer config value for QML spin boxes."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, parsed)


def base_urls_to_text(urls: Any) -> str:
    """Convert dynamic MCP BASE_URL config into the multiline text editor value."""
    if isinstance(urls, list):
        return "\n".join(str(url) for url in urls)
    return str(urls or "")


def text_to_base_urls(value: str) -> list[str]:
    """Convert the multiline URL editor value back to a normalized URL list."""
    return [line.strip() for line in str(value or "").splitlines() if line.strip()]


def get_dynamic_mcp_command_snapshot_json(logger=None) -> str:
    """Return the current dynamic MCP command cache as JSON for QML."""
    try:
        from src.fpi.dynamicmcp import get_dynamicmcp_manager

        snapshot = get_dynamicmcp_manager().get_client_method_snapshots()
        return json.dumps({"success": True, "clients": snapshot}, ensure_ascii=False)
    except Exception as exc:
        if logger:
            logger.error("获取动态 MCP 命令快照失败: %s", exc, exc_info=True)
        return json.dumps(
            {"success": False, "message": str(exc), "clients": []},
            ensure_ascii=False,
        )


def is_second_model_config_complete(
    protocol: str,
    base_url: str,
    api_key: str,
    model_name: str,
) -> bool:
    """Check whether smart speaker mode has the required second model config."""
    protocol = str(protocol or "").strip()
    return bool(
        str(base_url or "").strip()
        and (protocol == "ollama_chat" or str(api_key or "").strip())
        and str(model_name or "").strip()
    )


def test_second_model_config_sync(
    protocol: str,
    base_url: str,
    api_key: str,
    model_name: str,
    timeout_seconds: int,
) -> tuple[bool, str]:
    """Run the async second-model probe from the settings worker thread."""
    from src.fpi.smart_speaker import test_second_model_config

    return asyncio.run(
        test_second_model_config(
            protocol,
            base_url,
            api_key,
            model_name,
            timeout_seconds,
        )
    )


def generate_role_introduction_sync(
    background: str,
    protocol: str,
    base_url: str,
    api_key: str,
    model_name: str,
    timeout_seconds: int,
) -> tuple[bool, str]:
    """Generate Xiaozhi platform role introduction from second-model config."""
    from src.fpi.role_introduction import generate_role_introduction_sync as generate

    return generate(
        background,
        protocol,
        base_url,
        api_key,
        model_name,
        timeout_seconds,
    )
