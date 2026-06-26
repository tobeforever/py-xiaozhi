"""
DynamicMcp 工具管理器模块。

本模块负责动态MCP工具的管理，包括：
- 从外部API动态获取命令元数据
- 将命令元数据转换为MCP工具定义
- 记录当前已注册的动态工具名称
"""

from typing import Any, Dict, List, Optional
import json

from src.logging import get_logger
from src.mcp.tooling import Property, PropertyList, PropertyType

from .client import DynamicMcpClient


logger = get_logger(__name__)


class DynamicMcpToolsManager:
    """
    DynamicMcp 工具管理器。

    该类负责管理动态MCP工具的完整生命周期，包括获取、转换、注册和维护。

    Attributes:
        _client (DynamicMcpClient): 外部API客户端实例
        _registered_tools (List[str]): 已注册工具名称列表
    """

    def __init__(self):
        """
        初始化DynamicMcp工具管理器。

        创建客户端实例并初始化内部状态。
        """
        self._client = DynamicMcpClient()
        self._registered_tools: List[str] = []  # 记录已注册的工具名称，用于管理和清理

        logger.info("[DynamicMcpManager] DynamicMcp工具管理器初始化完成")

    def reload_client(self) -> None:
        """
        重新读取配置并重建外部API客户端。
        """
        self._client = DynamicMcpClient()

    def _map_str_type_to_property_type(self, PropertyType, type_str: str):
        """
        将字符串类型映射为PropertyType枚举值。

        支持多种类型字符串的识别，包括常见的同义词。

        Args:
            PropertyType: PropertyType枚举类
            type_str (str): 类型字符串

        Returns:
            PropertyType: 对应的PropertyType枚举值，默认为STRING类型
        """
        if not type_str:
            return PropertyType.STRING

        type_lower = type_str.lower().strip()

        # 布尔类型
        if type_lower in ("bool", "boolean"):
            return PropertyType.BOOLEAN
        # 整数类型。当前执行接口只对 int/string 做显式转换，因此 number 仍按整数处理。
        elif type_lower in ("int", "integer", "number"):
            return PropertyType.INTEGER
        # 当前平台工具 schema 只保持主版本 boolean/integer/string 三类，复杂类型先按字符串透传。
        else:
            return PropertyType.STRING

    def _build_tool_tuple_sync(self, command_meta: Dict[str, Any]):
        """
        将单个命令元数据转换为MCP工具四元组。

        Args:
            command_meta (Dict[str, Any]): 命令元数据，包含name、description、parameters等
            PropertyList: PropertyList类
            Property: Property类
            PropertyType: PropertyType枚举类

        Returns:
            Tuple[str, str, PropertyList, Callable]: MCP工具四元组
                - name (str): 工具名称
                - description (str): 工具描述
                - props (PropertyList): 参数列表
                - callback (Callable): 回调函数
        """
        # 提取基本信息。工具名使用 TemplateName_ID；Name 作为用户可读命令名补充进描述。
        tool_name = command_meta.get("name") or "dynamicmcp.unknown"
        display_name = command_meta.get("display_name") or ""
        description = command_meta.get("description") or ""
        tool_description = self._build_tool_description(display_name, description)

        logger.debug(f"[DynamicMcpManager] 构建工具: {tool_name}")

        # 构建参数属性列表
        properties = self._build_properties_list(
            command_meta.get("parameters", []), Property, PropertyType
        )
        props = PropertyList(properties)

        # 创建回调函数
        callback = self._create_tool_callback(tool_name)

        return (tool_name, tool_description, props, callback)

    def _build_tool_description(self, display_name: str, description: str) -> str:
        """
        构建给平台模型看的工具说明。

        WMS3900 Voice 新协议中 Name 是用户可读命令名，Description 是调用意图说明；
        MCP 工具名则使用 TemplateName_ID 作为稳定内部标识。
        """
        display_name = str(display_name or "").strip()
        description = str(description or "").strip()
        if display_name and description:
            return f"{display_name}：{description}"
        return description or display_name

    def _build_properties_list(
        self, parameters: List[Dict[str, Any]], Property, PropertyType
    ) -> List:
        """
        构建参数属性列表。

        Args:
            parameters (List[Dict]): 参数定义列表（CmdParameterInfo格式）
            Property: Property类
            PropertyType: PropertyType枚举类

        Returns:
            List: Property对象列表
        """
        properties = []

        for param_def in parameters:
            if not isinstance(param_def, dict):
                logger.warning(
                    f"[DynamicMcpManager] 跳过无效参数定义: {type(param_def)}"
                )
                continue

            # 提取参数信息
            param_name = param_def.get("name") or "arg"
            param_type_str = param_def.get("type", "string")
            param_desc = param_def.get("description") or ""

            # 映射参数类型
            param_type = self._map_str_type_to_property_type(
                PropertyType, param_type_str
            )

            # 创建Property对象
            try:
                prop = Property(
                    name=param_name,
                    type=param_type,
                    description=param_desc,
                )
                properties.append(prop)
                logger.debug(
                    f"[DynamicMcpManager] 添加参数: {param_name} ({param_type_str})"
                )

            except Exception as e:
                logger.error(
                    f"[DynamicMcpManager] 创建参数属性失败: {param_name}, 错误: {e}"
                )
                continue

        return properties

    def _create_tool_callback(self, tool_name: str):
        """
        创建工具回调函数。

        Args:
            tool_name (str): 工具名称

        Returns:
            Callable: 回调函数
        """

        def _callback(args: Dict[str, Any]) -> str:
            """
            工具回调函数，将调用转发至外部Fpi.Voice API。

            Args:
                args (Dict[str, Any]): 工具调用参数

            Returns:
                str: JSON格式的执行结果
            """
            try:
                logger.debug(
                    f"[DynamicMcpManager] 执行工具回调: {tool_name}, 参数: {args}"
                )

                # 调用外部API（适配新版call_method_sync接口）
                result = self._client.call_method_sync(tool_name, args)

                logger.debug(f"[DynamicMcpManager] 工具执行完成: {tool_name}")
                return result

            except ValueError as e:
                # 捕获参数校验错误（新版客户端会抛出明确的参数错误）
                error_msg = f"参数校验失败: {str(e)}"
                logger.error(f"[DynamicMcpManager] {tool_name} - {error_msg}")
                return json.dumps(
                    {"success": False, "message": error_msg}, ensure_ascii=False
                )
            except Exception as e:
                error_msg = f"工具执行失败: {str(e)}"
                logger.error(
                    f"[DynamicMcpManager] {tool_name} - {error_msg}", exc_info=True
                )
                return json.dumps(
                    {"success": False, "message": error_msg}, ensure_ascii=False
                )

        return _callback

    def collect_tool_tuples_sync(
        self, reload_client: bool = False, urls: Optional[List[str]] = None
    ) -> List:
        """
        同步收集所有动态工具定义。

        Args:
            reload_client (bool): 是否先按最新配置重建客户端。
            urls (Optional[List[str]]): 指定需要拉取的客户端地址；为空时拉取全部客户端。

        Returns:
            List: 可传给McpServer.add_tool的工具四元组列表。
        """
        if reload_client:
            self.reload_client()

        logger.info("[DynamicMcpManager] 开始收集动态工具")

        commands = self._client.fetch_methods_sync(urls)
        if not commands:
            logger.warning("[DynamicMcpManager] 未获取到任何命令")
            return []

        tool_tuples = []
        for command_meta in commands:
            try:
                tool_tuples.append(self._build_tool_tuple_sync(command_meta))
            except Exception as e:
                command_name = command_meta.get("name", "unknown")
                logger.warning(
                    f"[DynamicMcpManager] 构建工具失败: {command_name}, 错误: {e}"
                )

        logger.info(f"[DynamicMcpManager] 动态工具收集完成: {len(tool_tuples)} 个")
        logger.debug(
            "[DynamicMcpManager] 本轮动态工具: "
            + ", ".join(tool_tuple[0] for tool_tuple in tool_tuples)
        )
        return tool_tuples

    def get_last_failed_urls(self) -> List[str]:
        """
        获取最近一轮获取失败的客户端地址。
        """
        return self._client.get_last_failed_urls()

    def get_client_method_snapshots(self) -> List[Dict[str, Any]]:
        """
        获取各客户端最近一次成功拉取到的动态命令快照。
        """
        return self._client.get_client_method_snapshots()

    def mark_registered_tools(self, tool_names: List[str]) -> None:
        """
        记录当前已注册到MCP服务器的动态工具名称。
        """
        self._registered_tools = list(tool_names)

    def get_registered_tool_names(self) -> List[str]:
        """
        获取当前已注册的动态工具名称。
        """
        return self._registered_tools.copy()

    def shutdown(self) -> None:
        """
        释放动态 MCP 管理器状态。
        """
        self._registered_tools.clear()


# 全局管理器实例（单例模式）
_dynamicmcp_tools_manager: Optional[DynamicMcpToolsManager] = None


def get_dynamicmcp_manager() -> DynamicMcpToolsManager:
    """
    获取DynamicMcp工具管理器单例实例。

    使用单例模式确保整个应用程序中只有一个管理器实例。

    Returns:
        DynamicMcpToolsManager: 工具管理器实例
    """
    global _dynamicmcp_tools_manager

    if _dynamicmcp_tools_manager is None:
        _dynamicmcp_tools_manager = DynamicMcpToolsManager()
        logger.debug("[DynamicMcpManager] 创建DynamicMcp工具管理器单例实例")

    return _dynamicmcp_tools_manager
