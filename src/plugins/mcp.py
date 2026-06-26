"""MCP 插件.

管理 MCP 工具和消息处理。
"""

from typing import TYPE_CHECKING, Optional

from src.core.event_bus import Events
from src.fpi.dynamic_mcp_refresh import DynamicMcpRefreshCoordinator
from src.logging import get_logger
from src.mcp.mcp_server import McpServer
from src.plugins.base import Plugin

if TYPE_CHECKING:
    from src.bootstrap.protocols import PluginCommands, PluginContext

logger = get_logger()


class McpPlugin(Plugin):
    name = "mcp"
    priority = 20  # 工具注册，需要较早初始化

    def __init__(self) -> None:
        super().__init__()
        self._server: Optional[McpServer] = None
        # FPI 动态 MCP 刷新协调器，定制逻辑集中封装在 src.fpi 中。
        self._dynamic_refresh: Optional[DynamicMcpRefreshCoordinator] = None

    async def setup(self, ctx: "PluginContext", cmd: "PluginCommands") -> None:
        await super().setup(ctx, cmd)
        self._server = McpServer.get_instance()

        # MCP 响应需要使用 send_mcp_message 包装消息格式
        async def _send(msg: str):
            try:
                await cmd.send_mcp_message(msg)
            except Exception as e:
                logger.error(f"MCP 发送响应失败: {e}")

        self._server.set_send_callback(_send)

        # 主版本内置工具和 FPI 动态工具分别初始化：内置工具目录在打包环境缺失时，
        # 仍要继续拉取设备侧动态 MCP 方法，避免平台 tools/list 只拿到空列表。
        try:
            self._server.add_common_tools()
        except Exception as e:
            logger.error(f"MCP 内置工具注册失败: {e}", exc_info=True)

        try:
            # FPI 增量：启动动态 MCP 初始加载和后续刷新，不改变主版本内置工具注册流程。
            self._dynamic_refresh = DynamicMcpRefreshCoordinator(
                self._server, ctx, cmd
            )
            self._dynamic_refresh.start()
            # FPI 增量：配置页保存后立即刷新动态 MCP 工具，避免等待下一轮定时刷新。
            ctx.event_bus.on(Events.CONFIG_CHANGED, self._on_config_changed)
        except Exception as e:
            logger.error(f"DynamicMcp 工具刷新启动失败: {e}", exc_info=True)

        # 为 MusicPlayer 注入 EventBus
        try:
            from src.mcp.tools.music.music_player import get_music_player_instance

            music_player = get_music_player_instance()
            music_player.set_event_bus(ctx.event_bus, ctx)
            logger.info("MusicPlayer EventBus 已注入")
        except Exception as e:
            logger.warning(f"设置 MusicPlayer EventBus 失败: {e}")

    async def _on_config_changed(self, _=None) -> None:
        """配置保存后触发动态 MCP 立即刷新。"""
        if self._dynamic_refresh:
            self._dynamic_refresh.on_config_changed()

    async def on_incoming_json(self, message) -> None:
        if not isinstance(message, dict):
            return
        try:
            if message.get("type") == "mcp":
                payload = message.get("payload")
                if not payload:
                    return
                if self._server is None:
                    self._server = McpServer.get_instance()
                await self._server.parse_message(payload)
        except Exception as e:
            logger.error(f"MCP 消息处理失败: {e}", exc_info=True)

    def register_resources(self, pool) -> None:
        async def _mcp_cleanup():
            try:
                from src.mcp.tools.music.music_player import get_music_player_instance

                music_player = get_music_player_instance()
                if music_player.is_playing:
                    await music_player.stop()
            except Exception as e:
                logger.debug(f"停止音乐播放器失败: {e}")

            try:
                if self._server:
                    self._server.set_send_callback(None)
            except Exception as e:
                logger.debug(f"MCP shutdown 清理失败: {e}")

            # FPI 增量：关闭动态 MCP 刷新任务，避免应用退出后仍有后台刷新协程。
            try:
                if self._dynamic_refresh:
                    self._dynamic_refresh.cancel()
            except Exception as e:
                logger.debug(f"DynamicMcp 定时刷新任务取消失败: {e}")

            # FPI 增量：释放动态 MCP 客户端缓存和 HTTP 会话资源。
            try:
                from src.fpi.dynamicmcp import get_dynamicmcp_manager

                get_dynamicmcp_manager().shutdown()
            except Exception as e:
                logger.debug(f"DynamicMcp shutdown 清理失败: {e}")

        pool.register("mcp.server", _mcp_cleanup)
