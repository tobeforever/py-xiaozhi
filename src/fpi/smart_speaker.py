"""智能音箱模式控制器.

该模块集中承载 FPI 智能音箱模式的业务逻辑，避免把第二模型判定、
TTS 文本收集和状态流转散落在主应用容器里。
"""

import asyncio
import json
import time
from typing import Any

import aiohttp

from src.constants.constants import DeviceState
from src.logging import get_logger
from src.utils.config_manager import ConfigManager

logger = get_logger()

SECOND_MODEL_MAX_TOKENS = 512


def _build_second_model_request(
    protocol: str,
    api_key: str,
    model_name: str,
    prompt: str,
    user_content: str,
) -> tuple[dict[str, str], dict[str, Any]]:
    """
    按第二模型协议构建请求头和请求体。
    """
    headers = {"Content-Type": "application/json"}
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": user_content},
    ]

    if protocol == "ollama_chat":
        return headers, {
            "model": model_name,
            "messages": messages,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0, "num_predict": SECOND_MODEL_MAX_TOKENS},
        }

    headers["Authorization"] = f"Bearer {api_key}"
    return headers, {
        "model": model_name,
        "messages": messages,
        "temperature": 0,
        "max_tokens": SECOND_MODEL_MAX_TOKENS,
    }


def _build_second_model_endpoint(protocol: str, base_url: str) -> str:
    """
    按协议把配置里的基础地址转换成实际请求地址。
    """
    if protocol == "ollama_chat":
        return f"{base_url}/api/chat"
    return f"{base_url}/chat/completions"


def _extract_second_model_content_by_protocol(
    protocol: str, resp_data: dict[str, Any]
) -> str:
    """
    按第二模型协议提取文本内容。
    """
    if protocol == "ollama_chat":
        message = resp_data.get("message", {})
        if isinstance(message, dict):
            return str(message.get("content") or "").strip()
        return ""
    return SmartSpeakerController._extract_second_model_content(resp_data)


class SmartSpeakerController:
    """智能音箱模式控制器.

    负责读取 FPI 配置、收集一轮 TTS 回复文本，并在 TTS 结束后调用第二模型
    判断是否需要继续聆听。
    """

    def __init__(self, config: ConfigManager):
        """初始化控制器并加载配置."""
        self._config = config
        self._enabled = False
        self._tts_segments: list[str] = []
        self._semantic_missing = False
        self.reload_config()

    @property
    def enabled(self) -> bool:
        """智能音箱模式是否启用."""
        return self._enabled

    def reload_config(self) -> None:
        """重新读取智能音箱开关配置."""
        requested_enabled = bool(
            self._config.get_config("FPI_OPTIONS.SOFT_OPTIONS.SMART_SPEAKER_MODE", False)
        )
        self._enabled = requested_enabled and self._has_second_model_config()
        if requested_enabled and not self._enabled:
            logger.error("智能音箱模式未启用：第二模型配置不完整")
        logger.info("智能音箱模式%s", "已启用" if self._enabled else "未启用")

    def collect_tts_message(self, message: dict[str, Any]) -> None:
        """收集一轮 TTS 文本，供 TTS stop 后整段判定."""
        if not self._enabled or not isinstance(message, dict):
            return

        if message.get("type") != "tts":
            return

        state = message.get("state")
        tts_text = str(message.get("text") or "").strip()

        if state == "start":
            # 新一轮 TTS 开始时清空上轮分析状态.
            self._tts_segments.clear()
            self._semantic_missing = False

        if tts_text and (not self._tts_segments or self._tts_segments[-1] != tts_text):
            # 服务端可能重复下发相同 text，连续重复片段只保留一次.
            self._tts_segments.append(tts_text)

    async def handle_tts_stop(self, protocol, state) -> bool:
        """处理智能音箱模式下的 TTS stop 状态.

        Args:
            protocol: 协议管理器，需提供 send_stop_listening/send_start_listening。
            state: 状态管理器，需提供 keep_listening/listening_mode/set_device_state。

        Returns:
            是否已由智能音箱模式接管 TTS stop 处理。
        """
        if not self._enabled:
            return False

        if state.keep_listening:
            # 智能音箱模式下响应结束即退出连续聆听.
            state.set_keep_listening(False)
            try:
                await protocol.send_stop_listening()
            except Exception as e:
                logger.debug(f"智能音箱模式发送停止聆听失败: {e}")

        await state.set_device_state(DeviceState.IDLE)

        full_tts_text = "".join(self._tts_segments).strip()
        self._tts_segments.clear()
        self._semantic_missing = False

        if not full_tts_text:
            logger.info("第二模型整段分析跳过：本轮无可分析 TTS 文本")
            return True

        timeout_seconds = self._get_second_model_timeout()
        started_at = time.perf_counter()

        try:
            await asyncio.wait_for(
                self._analyze_text_with_second_model(full_tts_text),
                timeout=timeout_seconds,
            )
            logger.info(
                "第二模型语义判定耗时: %.3fs",
                time.perf_counter() - started_at,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "第二模型判定超时(%ss)，保持待命状态",
                timeout_seconds,
            )
            return True

        if self._semantic_missing:
            logger.info("智能音箱模式：检测到语义缺失，恢复聆听")
            self._semantic_missing = False
            await protocol.send_start_listening(state.listening_mode)
            await state.set_device_state(DeviceState.LISTENING)
            return True

        logger.info("智能音箱模式：语义完整，保持待命状态")
        return True

    def _get_second_model_timeout(self) -> float:
        """读取第二模型业务超时时间."""
        timeout_seconds = self._config.get_config(
            "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_TIMEOUT_SECONDS",
            2,
        )
        try:
            timeout_seconds = float(timeout_seconds)
        except (TypeError, ValueError):
            timeout_seconds = 2.0
        return timeout_seconds if timeout_seconds > 0 else 2.0

    @staticmethod
    def _extract_json_object(text: str) -> dict[str, Any] | None:
        """从文本中提取首个 JSON 对象."""
        if not text:
            return None

        content = text.strip()
        if content.startswith("```"):
            content = content.strip("`")
            if content.lower().startswith("json"):
                content = content[4:].strip()

        try:
            obj = json.loads(content)
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass

        start = content.find("{")
        end = content.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                obj = json.loads(content[start : end + 1])
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
        return None

    def _get_second_model_base_url(self) -> str:
        """读取第二模型接口地址."""
        return str(
            self._config.get_config(
                "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_BASE_URL", ""
            )
            or ""
        ).strip().rstrip("/")

    def _get_second_model_protocol(self) -> str:
        """读取第二模型接口协议."""
        protocol = str(
            self._config.get_config(
                "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_PROTOCOL", "openai_chat"
            )
            or "openai_chat"
        ).strip()
        return (
            protocol
            if protocol in ("openai_chat", "ollama_chat")
            else "openai_chat"
        )

    def _get_second_model_api_key(self) -> str:
        """读取第二模型 API Key."""
        return str(
            self._config.get_config(
                "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_API_KEY", ""
            )
            or ""
        ).strip()

    def _get_second_model_name(self) -> str:
        """读取第二模型名称."""
        return str(
            self._config.get_config(
                "FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_NAME", ""
            )
            or ""
        ).strip()

    def _has_second_model_config(self) -> bool:
        """检查智能音箱模式必需的第二模型配置是否完整."""
        protocol = self._get_second_model_protocol()
        return bool(
            self._get_second_model_base_url()
            and (protocol == "ollama_chat" or self._get_second_model_api_key())
            and self._get_second_model_name()
        )

    async def _analyze_text_with_second_model(self, answer_text: str) -> None:
        """调用第二模型分析回复文本是否语义缺失."""
        protocol = self._get_second_model_protocol()
        second_base_url = self._get_second_model_base_url()
        second_api_key = self._get_second_model_api_key()
        second_model_name = self._get_second_model_name()
        needs_api_key = protocol == "openai_chat"

        if (
            not second_base_url
            or (needs_api_key and not second_api_key)
            or not second_model_name
        ):
            logger.error(
                "第二模型跳过：配置不完整 protocol=%s, second_base_url=%s, has_api_key=%s, has_model=%s",
                protocol,
                bool(second_base_url),
                bool(second_api_key),
                bool(second_model_name),
            )
            return

        prompt = (
            "你是语义闭环二分类器，只做一件事：判断回复文本是否需要用户继续补充。"
            "输入仅看 answer_text，忽略 emotion/type/state/标点语气词。"
            "输出必须是单个JSON对象，不允许markdown或解释。"
            "规则："
            "A. 若文本包含提问、索要缺失信息、要求确认/选择/授权、让用户继续说 -> missing_semantic=true；"
            "B. 若文本已给出完整结论、完整执行结果、明确结束语，不要求用户再提供信息 -> missing_semantic=false；"
            "输出格式严格为：{\"missing_semantic\": true/false, \"text\": \"<=20字原因\"}"
        )
        user_content = json.dumps(
            {"source_type": "llm", "answer_text": answer_text},
            ensure_ascii=False,
        )
        headers, payload = _build_second_model_request(
            protocol,
            second_api_key,
            second_model_name,
            prompt,
            user_content,
        )
        endpoint = _build_second_model_endpoint(protocol, second_base_url)

        timeout = aiohttp.ClientTimeout(total=self._get_second_model_timeout())
        async with aiohttp.ClientSession(timeout=timeout) as session:
            logger.info(
                "第二模型开始请求: protocol=%s, url=%s, model=%s, text_preview=%s",
                protocol,
                endpoint,
                second_model_name,
                answer_text[:100],
            )
            async with session.post(endpoint, headers=headers, json=payload) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    logger.warning(
                        "第二模型请求失败(%s): %s, url=%s",
                        resp.status,
                        body[:200],
                        endpoint,
                    )
                    return
                resp_data = await resp.json()

        raw_content = _extract_second_model_content_by_protocol(protocol, resp_data)
        analysis_json = self._extract_json_object(raw_content)
        if not analysis_json:
            logger.warning(f"第二模型返回无法解析为 JSON: {raw_content[:200]}")
            return

        self._semantic_missing = self._read_missing_semantic(analysis_json)
        logger.info(
            "第二模型语义缺失判定结果: %s, detail=%s",
            self._semantic_missing,
            analysis_json.get("text", ""),
        )

    @staticmethod
    def _extract_second_model_content(resp_data: dict[str, Any]) -> str:
        """从 OpenAI 风格响应中提取 message.content."""
        try:
            raw_content = (
                resp_data.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
            )
        except Exception:
            raw_content = ""

        if isinstance(raw_content, list):
            raw_content = "".join(
                item.get("text", "") if isinstance(item, dict) else str(item)
                for item in raw_content
            )
        return str(raw_content or "").strip()

    @staticmethod
    def _read_missing_semantic(analysis_json: dict[str, Any]) -> bool:
        """读取第二模型按新提示词返回的 missing_semantic 字段."""
        raw_missing = analysis_json.get("missing_semantic")
        if isinstance(raw_missing, bool):
            return raw_missing
        logger.warning("第二模型返回缺少布尔字段 missing_semantic: %s", analysis_json)
        return False


async def test_second_model_config(
    protocol: str,
    base_url: str,
    api_key: str,
    model_name: str,
    timeout_seconds: float,
) -> tuple[bool, str]:
    """
    测试第二模型配置是否可用。

    Args:
        protocol: 第二模型接口协议。
        base_url: 第二模型基础地址，OpenAI Compatible 填到 /v1，Ollama 填主地址。
        api_key: 第二模型 API Key。
        model_name: 第二模型名称。
        timeout_seconds: 请求超时时间。

    Returns:
        (是否成功, 测试结果说明)。
    """
    protocol = str(protocol or "openai_chat").strip()
    if protocol not in ("openai_chat", "ollama_chat"):
        return False, f"不支持的第二模型协议: {protocol}"

    base_url = str(base_url or "").strip().rstrip("/")
    api_key = str(api_key or "").strip()
    model_name = str(model_name or "").strip()
    try:
        timeout_seconds = float(timeout_seconds)
    except (TypeError, ValueError):
        timeout_seconds = 2.0
    timeout_seconds = timeout_seconds if timeout_seconds > 0 else 2.0

    if not base_url or (protocol == "openai_chat" and not api_key) or not model_name:
        return False, "第二模型配置不完整"

    prompt = (
        "你是语义闭环二分类器。只输出一个JSON对象，不允许markdown、解释或思考过程。"
        "本次固定输出：{\"missing_semantic\": true, \"text\": \"需要设备名称\"}"
    )
    user_content = json.dumps(
        {"source_type": "llm", "answer_text": "请问您要控制哪台设备？"},
        ensure_ascii=False,
    )
    headers, payload = _build_second_model_request(
        protocol, api_key, model_name, prompt, user_content
    )
    endpoint = _build_second_model_endpoint(protocol, base_url)

    timeout = aiohttp.ClientTimeout(total=timeout_seconds)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(endpoint, headers=headers, json=payload) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    return False, f"接口返回 {resp.status}: {body[:120]}"
                resp_data = await resp.json()
    except asyncio.TimeoutError:
        return False, f"请求超时({timeout_seconds:g}s)"
    except Exception as e:
        return False, f"请求失败: {e}"

    content = _extract_second_model_content_by_protocol(protocol, resp_data)
    analysis_json = SmartSpeakerController._extract_json_object(content)
    if not analysis_json:
        preview = content[:500]
        if content.strip().startswith("{") and "}" not in content:
            return False, f"模型返回JSON未闭合，可能被截断: {preview}"
        return False, f"返回非预期JSON: {preview}"

    missing = analysis_json.get("missing_semantic")
    if not isinstance(missing, bool):
        return False, "返回缺少布尔字段 missing_semantic"

    return True, f"测试成功，missing_semantic={str(missing).lower()}"