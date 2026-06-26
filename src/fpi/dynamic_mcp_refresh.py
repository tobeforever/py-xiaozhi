"""FPI 动态 MCP 刷新协调器。"""

import asyncio
import json
import time
from typing import TYPE_CHECKING, Any, Optional

from src.logging import get_logger
from src.mcp.mcp_server import McpServer

if TYPE_CHECKING:
    from src.bootstrap.protocols import PluginCommands, PluginContext

logger = get_logger(__name__)

# 动态 MCP 客户端方法拉取失败后，后台最多重试的次数。
MAX_FAILED_CLIENT_RETRY_ATTEMPTS = 3


class DynamicMcpRefreshCoordinator:
    """
    协调 FPI 动态 MCP 的加载、刷新和平台重发现。

    该类隔离动态 MCP 定制逻辑，MCP 插件只保留接入点，降低与主版本插件代码的耦合。
    """

    def __init__(
        self,
        server: McpServer,
        ctx: "PluginContext",
        cmd: "PluginCommands",
    ) -> None:
        """
        初始化动态 MCP 刷新协调器。

        Args:
            server: 本地 MCP 服务器实例。
            ctx: 插件上下文，用于读取状态和配置。
            cmd: 插件命令接口，用于调度任务和重建协议会话。
        """
        self._server = server
        self._ctx = ctx
        self._cmd = cmd
        self._refresh_lock = asyncio.Lock()
        self._refresh_task: Optional[Any] = None
        self._retry_task: Optional[Any] = None
        self._tools_signature = ""
        self._last_idle_wait_log_at = 0.0

    def start(self) -> None:
        """
        启动初始加载任务和定时刷新任务。
        """
        self._refresh_task = self._cmd.spawn(
            self._refresh_loop(), "fpi.dynamic_mcp.refresh"
        )
        self._cmd.spawn(
            self.refresh_tools(reload_client=True),
            "fpi.dynamic_mcp.initial_load",
        )

    def on_config_changed(self) -> None:
        """
        配置保存后立即刷新动态 MCP 工具。
        """
        try:
            self._ctx.get_config().reload_config()
        except Exception as e:
            logger.warning(f"DynamicMcp 配置保存后重载配置失败: {e}", exc_info=True)

        self._cmd.spawn(
            self.refresh_tools(reload_client=True),
            "fpi.dynamic_mcp.config_changed_refresh",
        )

    def cancel(self) -> None:
        """
        取消定时刷新任务。
        """
        if self._refresh_task:
            self._refresh_task.cancel()
        if self._retry_task:
            self._retry_task.cancel()

    async def refresh_tools(
        self,
        reload_client: bool = False,
        retry_urls: Optional[list[str]] = None,
        schedule_retry: bool = True,
    ) -> None:
        """
        拉取外部方法并替换本地动态 MCP 工具。

        Args:
            reload_client: 是否按最新配置重建外部 API 客户端。
            retry_urls: 只重试指定客户端；为空时拉取全部客户端。
            schedule_retry: 本轮失败后是否启动异步重试。
        """
        async with self._refresh_lock:
            try:
                from src.fpi.dynamicmcp import get_dynamicmcp_manager

                manager = get_dynamicmcp_manager()
                tool_tuples = await asyncio.to_thread(
                    manager.collect_tool_tuples_sync, reload_client, retry_urls
                )
                failed_urls = manager.get_last_failed_urls()
                await self._wait_until_idle_for_tool_update()
                old_names = manager.get_registered_tool_names()
                registered_names = self._server.replace_dynamic_tools(
                    old_names, tool_tuples
                )
                manager.mark_registered_tools(registered_names)

                new_signature = self._build_tools_signature(tool_tuples)
                changed = new_signature != self._tools_signature
                self._tools_signature = new_signature

                logger.info(
                    f"DynamicMcp 工具刷新完成: {len(registered_names)} 个，"
                    f"工具列表{'已变化' if changed else '未变化'}"
                )
                if changed:
                    await self._refresh_platform_session_after_tool_change()
                if schedule_retry and failed_urls:
                    self._schedule_failed_client_retry(failed_urls)
            except Exception as e:
                logger.error(f"DynamicMcp 工具刷新失败: {e}", exc_info=True)

    async def _wait_until_idle_for_tool_update(self) -> None:
        """
        等待客户端空闲后再替换本地 MCP 工具列表。
        """
        while (
            not self._ctx.is_idle()
            or self._ctx.is_listening()
            or self._ctx.is_speaking()
        ):
            now = time.monotonic()
            if now - self._last_idle_wait_log_at >= 30:
                logger.info("DynamicMcp 已完成方法获取，等待空闲后更新本地工具列表")
                self._last_idle_wait_log_at = now
            else:
                logger.debug("DynamicMcp 等待空闲后更新本地工具列表")
            await asyncio.sleep(2)

    def _schedule_failed_client_retry(self, failed_urls: list[str]) -> None:
        """
        为失败客户端启动后台重试任务。
        """
        if self._retry_task and not self._retry_task.done():
            self._retry_task.cancel()

        retry_urls = list(dict.fromkeys(url for url in failed_urls if url))
        if not retry_urls:
            return

        self._retry_task = self._cmd.spawn(
            self._retry_failed_clients(retry_urls),
            "fpi.dynamic_mcp.retry_failed_clients",
        )

    async def _retry_failed_clients(self, failed_urls: list[str]) -> None:
        """
        异步重试失败客户端，最多重试 MAX_FAILED_CLIENT_RETRY_ATTEMPTS 次。
        """
        retry_urls = failed_urls
        for attempt in range(1, MAX_FAILED_CLIENT_RETRY_ATTEMPTS + 1):
            await asyncio.sleep(min(30, attempt * 5))
            logger.info(
                "DynamicMcp 开始第 %s/%s 次重试失败客户端: %s",
                attempt,
                MAX_FAILED_CLIENT_RETRY_ATTEMPTS,
                ", ".join(retry_urls),
            )
            await self.refresh_tools(
                reload_client=False,
                retry_urls=retry_urls,
                schedule_retry=False,
            )

            try:
                from src.fpi.dynamicmcp import get_dynamicmcp_manager

                retry_urls = get_dynamicmcp_manager().get_last_failed_urls()
            except Exception as e:
                logger.warning(f"DynamicMcp 获取重试结果失败: {e}", exc_info=True)
                return

            if not retry_urls:
                logger.info("DynamicMcp 失败客户端重试成功")
                return

        logger.warning(
            "DynamicMcp 失败客户端已达到最大重试次数: %s",
            ", ".join(retry_urls),
        )

    def _build_tools_signature(self, tool_tuples: list) -> str:
        """
        生成动态工具签名，用于判断平台是否需要重新获取工具列表。
        """
        tool_infos = []
        for name, description, properties, _callback in tool_tuples:
            tool_infos.append(
                {
                    "name": name,
                    "description": description,
                    "properties": properties.to_json(),
                    "required": properties.get_required(),
                }
            )
        return json.dumps(tool_infos, ensure_ascii=False, sort_keys=True)

    async def _refresh_platform_session_after_tool_change(self) -> None:
        """
        工具列表变化后，在空闲状态重建平台协议会话。
        """
        if not self._ctx.is_audio_channel_opened():
            logger.info(
                "DynamicMcp 工具已变化；协议通道未打开，下次连接时平台会重新发现工具"
            )
            return

        if (
            not self._ctx.is_idle()
            or self._ctx.is_listening()
            or self._ctx.is_speaking()
        ):
            logger.info("DynamicMcp 工具已变化；当前非空闲状态，跳过平台会话重建")
            return

        try:
            refreshed = await self._cmd.refresh_protocol_session()
            if refreshed:
                logger.info(
                    "DynamicMcp 工具已变化，已重建平台会话以触发工具列表重新请求"
                )
            else:
                logger.info("DynamicMcp 工具已变化，但平台会话本轮未重建")
        except Exception as e:
            logger.warning(f"DynamicMcp 工具变化后重建平台会话失败: {e}", exc_info=True)

    async def _refresh_loop(self) -> None:
        """
        按配置在空闲状态定时刷新动态 MCP 工具。
        """
        await asyncio.sleep(0)
        while True:
            config = self._ctx.get_config()
            interval = config.get_config(
                "FPI_OPTIONS.MCP_OPTIONS.SOFT_API.AUTO_REFRESH_INTERVAL_MINUTES",
                120,
            )
            try:
                interval_seconds = max(1, int(interval)) * 60
            except (TypeError, ValueError):
                interval_seconds = 120 * 60

            await asyncio.sleep(interval_seconds)

            config = self._ctx.get_config()
            enabled = bool(
                config.get_config(
                    "FPI_OPTIONS.MCP_OPTIONS.SOFT_API.AUTO_REFRESH_ENABLED", True
                )
            )
            if not enabled:
                continue

            if (
                not self._ctx.is_idle()
                or self._ctx.is_listening()
                or self._ctx.is_speaking()
            ):
                logger.info("DynamicMcp 定时刷新跳过：当前非空闲状态")
                continue

            await self.refresh_tools(reload_client=True)
