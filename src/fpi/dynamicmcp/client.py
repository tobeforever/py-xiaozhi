"""
DynamicMcp 外部 API 客户端模块。

本模块提供与外部API服务的交互功能，支持：
- 从外部API获取MCP方法元数据
- 调用外部API执行具体方法
- 记录各客户端最近一次成功的方法列表
- 多参数类型验证
"""

from typing import Any, Dict, List, Optional
from datetime import datetime
import json
from threading import Lock

from src.utils.config_manager import ConfigManager
from src.logging import get_logger


logger = get_logger(__name__)


class DynamicMcpClient:
    """
    DynamicMcp 外部 API 客户端封装类。

    该类负责与外部API服务进行通信，获取方法元数据并执行方法调用。

    Attributes:
        base_urls (List[str]): 外部API服务的基础URL列表
        _methods_cache (Optional[List[Dict]]): 最近一次合并后的方法列表
        _url_methods_cache (Dict[str, List[Dict[str, Any]]]): URL到最近一次成功方法列表的映射
        _last_failed_urls (List[str]): 最近一轮获取失败的客户端地址
        _cache_lock (Lock): 缓存操作锁，保证线程安全
    """

    def __init__(self, base_url: Optional[str] = None):
        """
        初始化DynamicMcp客户端。

        Args:
            base_url (Optional[str]): 外部API服务的基础URL，如果为None则从配置文件读取
        Note:
            当无法获取有效的BASE_URL配置时，会输出错误日志，后续方法调用将返回相应的错误信息
        """
        cfg = ConfigManager.get_instance()

        if base_url:
            # 如果指定了单个URL，转换为列表
            self.base_urls = [base_url]
        else:
            # 从配置文件读取URL列表
            base_urls_config = cfg.get_config(
                "FPI_OPTIONS.MCP_OPTIONS.SOFT_API.BASE_URL", None
            )

            # 检查配置是否存在
            if base_urls_config is None:
                error_msg = (
                    "缺少DynamicMcp API基础地址配置。请在配置文件中设置 FPI_OPTIONS.MCP_OPTIONS.SOFT_API.BASE_URL，"
                    '例如: FPI_OPTIONS.MCP_OPTIONS.SOFT_API.BASE_URL = "http://192.168.1.100:5001" 或 '
                    'FPI_OPTIONS.MCP_OPTIONS.SOFT_API.BASE_URL = ["http://192.168.1.100:5001", "http://192.168.1.101:5001"]'
                )
                logger.error(f"[DynamicMcpClient] {error_msg}")
                self.base_urls = []
            else:
                # 确保是列表格式
                if isinstance(base_urls_config, str):
                    self.base_urls = [base_urls_config]
                else:
                    self.base_urls = base_urls_config

        # 规范化URL：去掉结尾斜杠并过滤空值
        normalized_urls = [
            url.rstrip("/") for url in self.base_urls if url and url.strip()
        ]

        # 去重：保持原有顺序的同时去除重复URL
        self.base_urls = []
        seen_urls = set()
        duplicate_count = 0
        for url in normalized_urls:
            if url not in seen_urls:
                self.base_urls.append(url)
                seen_urls.add(url)
            else:
                duplicate_count += 1

        if duplicate_count > 0:
            logger.info(
                f"[DynamicMcpClient] 发现并去除了 {duplicate_count} 个重复的BASE_URL"
            )

        # 验证是否有有效的URL
        if not self.base_urls:
            error_msg = (
                "配置的DynamicMcp API基础地址无效。请确保 FPI_OPTIONS.MCP_OPTIONS.SOFT_API.BASE_URL 配置了有效的URL地址，"
                '例如: ["http://192.168.1.100:5001", "http://192.168.1.101:5001"]'
            )
            logger.error(f"[DynamicMcpClient] {error_msg}")

        fetch_timeout_config = cfg.get_config(
            "FPI_OPTIONS.MCP_OPTIONS.SOFT_API.FETCH_TIMEOUT_SECONDS", 2
        )
        try:
            self._fetch_timeout = float(fetch_timeout_config)
            if self._fetch_timeout <= 0:
                raise ValueError("获取超时时间必须为正数")
        except (ValueError, TypeError) as e:
            logger.error(
                f"[DynamicMcpClient] FETCH_TIMEOUT_SECONDS无效：{fetch_timeout_config}，错误：{e}，使用默认值2秒"
            )
            self._fetch_timeout = 2.0

        # 最近一次合并后的方法列表，用于工具执行时查找方法元数据。
        self._methods_cache: Optional[List[Dict[str, Any]]] = None

        # URL到最近一次成功方法列表的映射，单个客户端临时失败时保留其旧方法。
        self._url_methods_cache: Dict[str, List[Dict[str, Any]]] = {}
        self._url_last_fetch_at: Dict[str, str] = {}
        self._url_last_success_at: Dict[str, str] = {}
        self._last_failed_urls: List[str] = []

        # 线程安全相关
        self._cache_lock = Lock()  # 缓存操作锁

        logger.info(
            f"[DynamicMcpClient] 初始化完成，外部API地址（已去重）: {self.base_urls}"
        )

        if not self.base_urls:
            logger.warning("[DynamicMcpClient] 无有效API地址")

    def _current_time_text(self) -> str:
        """
        返回用于界面展示的本地时间文本。
        """
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _deduplicate_methods(
        self, methods: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        按方法 ID 去重，保留先出现的方法定义。
        """
        unique_methods = []
        seen_method_ids = set()
        duplicate_method_count = 0

        for method in methods:
            method_id = method.get("id")
            if method_id and method_id not in seen_method_ids:
                unique_methods.append(method)
                seen_method_ids.add(method_id)
            elif method_id:
                duplicate_method_count += 1
                logger.debug(f"[DynamicMcpClient] 跳过重复方法ID: {method_id}")

        if duplicate_method_count > 0:
            logger.info(
                f"[DynamicMcpClient] 发现并去除了 {duplicate_method_count} 个重复的方法"
            )

        return unique_methods

    def _fetch_methods_from_urls_sync(self, urls: List[str]) -> List[Dict[str, Any]]:
        """
        从指定客户端地址获取方法列表，并用最近成功结果合并返回。
        """
        import requests

        if not urls:
            logger.warning("[DynamicMcpClient] 没有有效的API地址配置，返回空方法列表")
            return []

        failed_urls = []
        successful_urls = []

        for base_url in urls:
            self._url_last_fetch_at[base_url] = self._current_time_text()
            url = f"{base_url}/voiceapi/info/getmethodlist"
            logger.debug(f"[DynamicMcpClient] 请求方法列表: {url}")

            data = None
            try:
                resp = requests.get(url, timeout=self._fetch_timeout)
                resp.raise_for_status()
                data = resp.json()

                code = str(data.get("Code", "")).strip()
                if code != "200":
                    logger.warning(
                        f"[DynamicMcpClient] API {base_url} 返回错误状态码: {code}，响应内容: {data}"
                    )
                    failed_urls.append(base_url)
                    continue

                data_field = data.get("Data", {})
                if not isinstance(data_field, dict):
                    logger.warning(
                        f"[DynamicMcpClient] API {base_url} 返回的Data字段不是字典类型: {type(data_field)}"
                    )
                    failed_urls.append(base_url)
                    continue

                methods_raw = data_field.get("Methods", [])
                if not isinstance(methods_raw, list):
                    logger.warning(
                        f"[DynamicMcpClient] API {base_url} 返回的Methods字段不是列表类型: {type(methods_raw)}"
                    )
                    failed_urls.append(base_url)
                    continue

                methods = self._parse_methods_list(methods_raw, base_url)
                successful_urls.append(base_url)
                self._url_methods_cache[base_url] = methods
                self._url_last_success_at[base_url] = self._url_last_fetch_at[base_url]

            except requests.exceptions.RequestException as e:
                logger.warning(f"[DynamicMcpClient] 无法连接到API {base_url}: {str(e)}")
                failed_urls.append(base_url)
                continue
            except (ValueError, KeyError) as e:
                response_content = data if data is not None else resp.text[:500]
                logger.warning(
                    f"[DynamicMcpClient] API {base_url} 数据解析失败: {str(e)}，响应内容: {response_content}"
                )
                failed_urls.append(base_url)
                continue
            except Exception as e:
                logger.warning(
                    f"[DynamicMcpClient] 从API {base_url} 获取方法列表时发生错误: {str(e)}"
                )
                failed_urls.append(base_url)
                continue

        self._last_failed_urls = failed_urls

        all_methods = []
        for base_url in self.base_urls:
            all_methods.extend(self._url_methods_cache.get(base_url, []))

        if not all_methods:
            logger.warning(
                f"[DynamicMcpClient] 无法从任何API地址获取DynamicMcp方法列表: {self.base_urls}"
            )
            self._methods_cache = []
            return []

        unique_methods = self._deduplicate_methods(all_methods)
        self._methods_cache = unique_methods.copy()
        logger.info(
            f"[DynamicMcpClient] 成功从 {len(successful_urls)} 个API地址获取到 {len(unique_methods)} 个方法（去重后）"
        )
        return unique_methods

    def fetch_methods_sync(
        self, urls: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        同步获取动态MCP方法元数据列表。

        从指定或全部外部API获取方法列表，解析新版结构化参数格式。

        Returns:
            List[Dict[str, Any]]: 方法元数据列表，每个元素包含：
                - id (str): 方法ID（CommandId）
                - name (str): 唯一工具名（格式：TemplateName_ID）
                - description (str): 方法描述
                - parameters (List[Dict]): 参数列表
                - source_url (str): 方法来源的API地址

        Raises:
            RuntimeError: 当无法获取方法列表时抛出
        """

        with self._cache_lock:
            target_urls = urls or self.base_urls
            return self._fetch_methods_from_urls_sync(target_urls).copy()

    def get_last_failed_urls(self) -> List[str]:
        """
        获取最近一轮获取失败的客户端地址。
        """
        with self._cache_lock:
            return self._last_failed_urls.copy()

    def get_client_method_snapshots(self) -> List[Dict[str, Any]]:
        """
        获取各客户端最近一次成功拉取到的方法列表快照。

        该方法只读取本地缓存，不主动请求外部软件；用于配置界面查看当前运行态
        中实际可供 MCP 注册的动态命令。
        """
        with self._cache_lock:
            failed_urls = set(self._last_failed_urls)
            snapshots = []
            for base_url in self.base_urls:
                methods = self._url_methods_cache.get(base_url, [])
                snapshots.append(
                    {
                        "base_url": base_url,
                        "failed": base_url in failed_urls,
                        "method_count": len(methods),
                        "last_fetch_at": self._url_last_fetch_at.get(base_url, ""),
                        "last_success_at": self._url_last_success_at.get(base_url, ""),
                        "methods": [
                            self._copy_method_for_snapshot(method) for method in methods
                        ],
                    }
                )
            return snapshots

    def _copy_method_for_snapshot(self, method: Dict[str, Any]) -> Dict[str, Any]:
        """
        复制界面展示需要的动态命令字段，避免把运行时内部对象直接暴露给 QML。
        """
        return {
            "id": method.get("id", ""),
            "name": method.get("name", ""),
            "display_name": method.get("display_name", ""),
            "template_name": method.get("template_name", ""),
            "description": method.get("description", ""),
            "sub_cmd_list": method.get("sub_cmd_list", ""),
            "source_url": method.get("source_url", ""),
            "parameters": [
                dict(parameter)
                for parameter in method.get("parameters", [])
                if isinstance(parameter, dict)
            ],
        }

    def _parse_methods_list(
        self, methods_raw: List[Dict[str, Any]], source_url: str
    ) -> List[Dict[str, Any]]:
        """
        解析方法列表。

        Args:
            methods_raw (List[Dict]): 原始方法数据列表
            source_url (str): 方法来源的API地址

        Returns:
            List[Dict[str, Any]]: 解析后的标准化方法列表
        """
        mapped_methods = []

        for item in methods_raw:
            if not isinstance(item, dict):
                logger.warning(
                    f"[DynamicMcpClient] 跳过非字典类型的方法项: {type(item)}"
                )
                continue

            # 提取核心字段（严格匹配新版接口字段名）
            method_id = str(item.get("ID", "")).strip()
            method_name = str(item.get("Name", "")).strip()
            template_name = str(item.get("TemplateName", "")).strip()
            method_desc = str(item.get("Description", "")).strip()
            sub_cmd_list = str(item.get("SubCmdList", "")).strip()

            # 校验必要字段
            if not method_id or not method_name or not template_name:
                logger.warning(
                    f"[DynamicMcpClient] 跳过缺少ID/Name/TemplateName的方法项: {item}"
                )
                continue

            # 小智侧用 TemplateName + ID 生成内部工具名，Name 保留为用户可读命令名。
            unique_name = f"{template_name}_{method_id}"

            # 解析参数定义（新版Parameters数组）
            parameters = []
            # 结构化Parameters数组
            params_array = item.get("Parameters", [])
            if isinstance(params_array, list) and params_array:
                parameters = self._parse_new_format_parameters(params_array)

            mapped_methods.append(
                {
                    "id": method_id,
                    "name": unique_name,
                    "display_name": method_name,
                    "template_name": template_name,
                    "description": method_desc,
                    "sub_cmd_list": sub_cmd_list,
                    "parameters": parameters,
                    "source_url": source_url,
                }
            )

        logger.info(
            f"[DynamicMcpClient] 成功解析 {len(mapped_methods)} 个方法（来源：{source_url}）"
        )
        return mapped_methods

    def _parse_new_format_parameters(
        self, params_array: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        解析新版结构化参数数组（匹配CmdParameterInfo格式）。

        Args:
            params_array (List[Dict]): 新版格式的参数数组（CmdParameterInfo列表）

        Returns:
            List[Dict[str, Any]]: 标准化的参数列表，包含：
                - name: 参数名
                - type: 参数类型
                - description: 参数描述
        """
        parameters = []

        for param in params_array:
            if not isinstance(param, dict):
                logger.warning(
                    f"[DynamicMcpClient] 跳过非字典类型的参数项: {type(param)}"
                )
                continue

            # 提取参数字段（严格匹配新版接口）
            param_name = str(param.get("Name", "")).strip()
            param_type = self._normalize_parameter_type(param.get("Type", "string"))
            param_desc = str(param.get("Description", "")).strip()

            if not param_name:
                logger.warning(f"[DynamicMcpClient] 跳过缺少名称的参数项: {param}")
                continue

            # 构建标准化参数定义
            param_def = {
                "name": param_name,
                "type": param_type,
                "description": param_desc,
            }
            parameters.append(param_def)

        logger.debug(f"[DynamicMcpClient] 解析参数 {len(parameters)} 个")
        return parameters

    def _normalize_parameter_type(self, raw_type: Any) -> str:
        """
        将外部接口参数类型收敛到当前 MCP schema 支持的类型。

        WMS3900 Voice 接口使用 .NET 风格类型名（如 Int32），本地 MCP schema
        只暴露 boolean / integer / string 三类。
        """
        type_lower = str(raw_type or "string").strip().lower()

        if type_lower in ("bool", "boolean"):
            return "bool"

        if type_lower in (
            "int",
            "integer",
            "number",
            "int16",
            "int32",
            "int64",
            "uint16",
            "uint32",
            "uint64",
            "short",
            "long",
            "byte",
        ):
            return "int"

        return "string"

    def call_method_sync(self, method_name: str, args: Dict[str, Any]) -> str:
        """
        同步调用外部API执行指定方法。
        严格按照新版接口格式构建请求，支持多参数结构化传递。

        Args:
            method_name (str): 方法名称，格式为"TemplateName_ID"
            args (Dict[str, Any]): 方法参数字典（键为参数名，值为参数值，匹配新版Parameters结构）

        Returns:
            str: JSON格式的执行结果，包含success字段和message字段：
                - {"success": true, "message": "执行结果"}
                - {"success": false, "message": "错误信息"}
        """
        import requests

        # 检查基础配置
        if not self.base_urls:
            error_msg = "DynamicMcp API基础地址未配置，请检查配置文件"
            logger.error(f"[DynamicMcpClient] {error_msg}")
            return json.dumps(
                {"success": False, "message": error_msg}, ensure_ascii=False
            )

        # 查找方法对应的source_url和原始ID
        method_info = self._find_method_info(method_name)
        if not method_info:
            error_msg = f"无法找到方法 {method_name} 的元数据"
            logger.error(f"[DynamicMcpClient] {error_msg}")
            return json.dumps(
                {"success": False, "message": error_msg}, ensure_ascii=False
            )

        target_url = method_info["source_url"]
        command_id = method_info["id"]
        method_params = method_info["parameters"]

        # 构建请求载荷
        payload = self._build_request_payload(command_id, args, method_params)

        api_url = f"{target_url}/voiceapi/command/execute"
        logger.debug(
            f"[DynamicMcpClient] 调用方法: {method_name}, CommandId: {command_id}, 参数: {args}, URL: {api_url}"
        )

        try:
            # 发送POST请求
            headers = {"Content-Type": "application/json; charset=utf-8"}
            resp = requests.post(api_url, json=payload, headers=headers, timeout=30)
            resp.raise_for_status()

            # 解析并格式化响应
            response_data = resp.json()
            return self._format_response(response_data)

        except requests.exceptions.Timeout:
            error_msg = f"调用方法 {method_name} 超时（30秒）"
            logger.error(f"[DynamicMcpClient] {error_msg}")
            return json.dumps(
                {"success": False, "message": error_msg}, ensure_ascii=False
            )

        except requests.exceptions.RequestException as e:
            error_msg = f"网络请求失败: {str(e)}"
            logger.error(f"[DynamicMcpClient] 调用方法 {method_name} 失败: {error_msg}")
            return json.dumps(
                {"success": False, "message": error_msg}, ensure_ascii=False
            )

        except (ValueError, KeyError) as e:
            error_msg = f"响应数据解析失败: {str(e)}，响应内容: {resp.text if 'resp' in locals() else '无响应'}"
            logger.error(f"[DynamicMcpClient] 调用方法 {method_name} 失败: {error_msg}")
            return json.dumps(
                {"success": False, "message": error_msg}, ensure_ascii=False
            )

        except Exception as e:
            error_msg = f"执行方法时发生未知错误: {str(e)}"
            logger.error(
                f"[DynamicMcpClient] 调用方法 {method_name} 失败: {error_msg}",
                exc_info=True,
            )
            return json.dumps(
                {"success": False, "message": error_msg}, ensure_ascii=False
            )

    def _find_cached_method_info_unlocked(
        self, method_name: str
    ) -> Optional[Dict[str, Any]]:
        """在已持锁状态下从本地缓存查找方法元数据。"""
        if self._methods_cache:
            for method in self._methods_cache:
                if method.get("name") == method_name:
                    return method

        for methods in self._url_methods_cache.values():
            for method in methods:
                if method.get("name") == method_name:
                    return method

        return None

    def _find_method_info(self, method_name: str) -> Optional[Dict[str, Any]]:
        """
        查找方法的完整元数据（包含ID/参数/来源URL）。

        找不到时会重新拉取一次方法列表。网络刷新不在缓存锁内执行，避免工具
        调用时阻塞设置页快照读取或其他动态 MCP 调用。
        """
        with self._cache_lock:
            cached = self._find_cached_method_info_unlocked(method_name)
            if cached:
                return cached

        logger.warning(
            f"[DynamicMcpClient] 方法 {method_name} 不在缓存中，重新拉取方法列表"
        )
        self.fetch_methods_sync(self.base_urls)

        with self._cache_lock:
            return self._find_cached_method_info_unlocked(method_name)

    def _build_request_payload(
        self, command_id: str, args: Dict[str, Any], method_params: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        构建新版execute接口的请求载荷。

        Args:
            command_id (str): 命令ID（MethodInfo.ID）
            args (Dict[str, Any]): 传入的参数
            method_params (List[Dict]): 方法的参数定义

        Returns:
            Dict[str, Any]: 符合新版接口要求的请求载荷
        """
        # 基础载荷（必填CommandId）
        payload = {"CommandId": command_id}

        # 处理参数（严格校验参数名和类型）
        validated_params = {}
        if args and isinstance(args, dict) and method_params:
            # 遍历方法定义的参数，校验并转换传入值
            for param_def in method_params:
                param_name = param_def["name"]
                param_type = param_def["type"]
                param_value = args.get(param_name)

                # 接口参数定义中出现的参数都按必传处理；当前协议没有可选参数标记。
                if param_value is None:
                    logger.warning(
                        f"[DynamicMcpClient] 方法 {command_id} 的参数 {param_name} 未传入"
                    )
                    continue

                # 类型转换
                if param_value is not None:
                    try:
                        if param_type == "int":
                            validated_params[param_name] = int(param_value)
                        elif param_type == "string":
                            validated_params[param_name] = str(param_value)
                        else:
                            # 其他类型直接保留原值
                            validated_params[param_name] = param_value
                    except (ValueError, TypeError) as e:
                        logger.warning(
                            f"[DynamicMcpClient] 参数 {param_name} 类型转换失败（期望{param_type}）: {param_value}, 错误: {e}"
                        )
                        validated_params[param_name] = param_value

        # 仅当有有效参数时添加Parameters字段
        if validated_params:
            payload["Parameters"] = validated_params
            logger.debug(f"[DynamicMcpClient] 构建新版参数载荷: {validated_params}")
        elif method_params:
            # 带参方法但未传参，保留空Parameters（避免接口报错）
            payload["Parameters"] = {}
            logger.warning(
                f"[DynamicMcpClient] 方法 {command_id} 需传入参数，但未提供有效参数"
            )

        return payload

    def _format_response(self, data: Dict[str, Any]) -> str:
        """
        格式化API响应为标准JSON格式。

        Args:
            data (Dict[str, Any]): API响应数据

        Returns:
            str: 标准化的JSON响应字符串
        """
        try:
            # 解析响应状态码（接口Code为字符串）
            code = str(data.get("Code", "")).strip()

            if code == "200":
                # 成功响应（Data字段为执行结果）
                message = str(data.get("Data", "操作成功")).strip()
                return json.dumps(
                    {"success": True, "message": message},
                    ensure_ascii=False,
                    indent=None,
                )
            elif code == "500":
                # 失败响应（Message字段为错误信息）
                error_message = str(data.get("Message", "服务器内部错误")).strip()
                return json.dumps(
                    {"success": False, "message": error_message},
                    ensure_ascii=False,
                    indent=None,
                )
            else:
                # 未知错误码
                error_message = f"操作失败，错误码: {code}，信息: {data.get('Message', '无错误信息')}"
                return json.dumps(
                    {"success": False, "message": error_message},
                    ensure_ascii=False,
                    indent=None,
                )

        except (ValueError, TypeError) as e:
            logger.error(f"[DynamicMcpClient] 响应格式化失败: {e}，原始响应: {data}")
            return json.dumps(
                {"success": False, "message": "响应数据格式错误"}, ensure_ascii=False
            )

    def clear_cache(self) -> None:
        """清空已记录的客户端方法列表。"""
        with self._cache_lock:  # 加锁保证线程安全
            self._methods_cache = None
            self._url_methods_cache.clear()
            self._url_last_fetch_at.clear()
            self._url_last_success_at.clear()
            self._last_failed_urls.clear()
            logger.info("[DynamicMcpClient] 已清空客户端方法列表记录")
