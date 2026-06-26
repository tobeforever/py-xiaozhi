"""
FPI 动态 MCP 模块。

本模块负责从 FPI 外部软件服务发现设备控制方法，并把方法转换为本地 MCP 工具定义。
定时刷新、平台重发现和注册替换由 src.fpi.dynamic_mcp_refresh 协调。

主要组件：
- DynamicMcpToolsManager: 方法元数据到 MCP 工具定义的转换管理器。
- get_dynamicmcp_manager: 获取动态 MCP 管理器单例。
"""

from .manager import get_dynamicmcp_manager, DynamicMcpToolsManager

__all__ = [
    "get_dynamicmcp_manager",
    "DynamicMcpToolsManager",
]