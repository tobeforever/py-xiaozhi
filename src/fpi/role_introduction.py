"""Generate Xiaozhi platform role introduction from FPI command metadata.

This module is intentionally independent from the Qt settings model.  The UI
passes user background text and current model config in, while this module reads
current dynamic MCP snapshots and asks the configured second model to produce a
copy-ready role introduction for the Xiaozhi platform.
"""

import asyncio
import json
from collections import Counter, defaultdict
from typing import Any

import aiohttp

from src.fpi.dynamicmcp import get_dynamicmcp_manager
from src.fpi.smart_speaker import (
    _build_second_model_endpoint,
    _extract_second_model_content_by_protocol,
)

ROLE_INTRO_MAX_TOKENS = 1800
MAX_COMMAND_EXAMPLES_PER_TEMPLATE = 18


def _build_generation_request(
    protocol: str,
    api_key: str,
    model_name: str,
    prompt: str,
    user_content: str,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Build a chat request for role-introduction generation."""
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
            "options": {"temperature": 0.2, "num_predict": ROLE_INTRO_MAX_TOKENS},
        }

    headers["Authorization"] = f"Bearer {api_key}"
    return headers, {
        "model": model_name,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": ROLE_INTRO_MAX_TOKENS,
    }


def _get_current_command_methods() -> list[dict[str, Any]]:
    """Read current dynamic MCP command snapshots from runtime cache."""
    methods: list[dict[str, Any]] = []
    snapshots = get_dynamicmcp_manager().get_client_method_snapshots()
    for client in snapshots:
        for method in client.get("methods", []) or []:
            if isinstance(method, dict):
                methods.append(method)
    return methods


def _format_method(method: dict[str, Any]) -> str:
    """Compact one method into text useful for prompt grounding."""
    command_id = method.get("id") or "-"
    name = method.get("display_name") or method.get("name") or "-"
    template = method.get("template_name") or "-"
    description = method.get("description") or ""
    parameters = method.get("parameters") or []
    param_names = []
    for param in parameters:
        if isinstance(param, dict):
            param_names.append(str(param.get("name") or "arg"))
    param_text = f"; 参数: {', '.join(param_names)}" if param_names else ""
    return f"{command_id} | {template} | {name} | {description}{param_text}"


def _build_command_summary(methods: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize command metadata into a prompt-friendly structure."""
    template_counter = Counter(
        str(method.get("template_name") or "unknown") for method in methods
    )
    examples_by_template: dict[str, list[str]] = defaultdict(list)

    for method in methods:
        template = str(method.get("template_name") or "unknown")
        if len(examples_by_template[template]) < MAX_COMMAND_EXAMPLES_PER_TEMPLATE:
            examples_by_template[template].append(_format_method(method))

    return {
        "total_commands": len(methods),
        "template_counts": dict(template_counter.most_common()),
        "examples_by_template": dict(examples_by_template),
    }


def _build_role_intro_prompt() -> str:
    """System prompt for producing Xiaozhi role introduction text."""
    return (
        "你是智能化站房语音助手的提示词设计专家。"
        "你的任务是根据用户背景和当前可用 MCP 指令，生成可直接粘贴到小智后台的角色介绍。"
        "必须用中文输出完整角色介绍正文，不要解释生成过程，不要使用代码块。"
        "要求："
        "1. 明确区分数据查询/播报、软件界面切换、现场设备控制三类能力；"
        "2. 控制类指令要强调直接调用工具，不要误写成打开界面；"
        "3. 界面类指令要强调打开、切换到、查看界面/参数/状态/记录/配置；"
        "4. 数据类指令要强调按工具结果回答，不编造监测数据；"
        "5. 保留智能音箱式简短交互：唤醒只答我在，完成后不追问，不说再见；"
        "6. 根据当前 MCP 指令的名称、模板、描述和参数，自行总结可能的相似发音、简称、别名和易混淆表达，并写入识别纠错规则；"
        "7. 输出结构建议包含：身份、能力范围、意图判断规则、指令别名与相似发音纠错、对话规范；"
        "8. 文字简洁，适合后台角色介绍，不要超过 1800 字。"
    )


async def generate_role_introduction(
    background: str,
    protocol: str,
    base_url: str,
    api_key: str,
    model_name: str,
    timeout_seconds: float,
) -> tuple[bool, str]:
    """Generate a Xiaozhi role introduction through the configured model API."""
    protocol = str(protocol or "openai_chat").strip()
    if protocol not in ("openai_chat", "ollama_chat"):
        return False, f"不支持的模型协议: {protocol}"

    base_url = str(base_url or "").strip().rstrip("/")
    api_key = str(api_key or "").strip()
    model_name = str(model_name or "").strip()
    try:
        timeout_seconds = float(timeout_seconds)
    except (TypeError, ValueError):
        timeout_seconds = 30.0
    timeout_seconds = max(timeout_seconds, 10.0)

    if not base_url or (protocol == "openai_chat" and not api_key) or not model_name:
        return False, "第二模型配置不完整，无法生成角色介绍"

    methods = _get_current_command_methods()
    command_summary = _build_command_summary(methods)
    user_payload = {
        "background": str(background or "").strip(),
        "command_summary": command_summary,
    }

    headers, payload = _build_generation_request(
        protocol,
        api_key,
        model_name,
        _build_role_intro_prompt(),
        json.dumps(user_payload, ensure_ascii=False),
    )
    endpoint = _build_second_model_endpoint(protocol, base_url)

    timeout = aiohttp.ClientTimeout(total=timeout_seconds)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(endpoint, headers=headers, json=payload) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    return False, f"接口返回 {resp.status}: {body[:300]}"
                resp_data = await resp.json()
    except asyncio.TimeoutError:
        return False, f"请求超时({timeout_seconds:g}s)"
    except Exception as exc:
        return False, f"请求失败: {exc}"

    content = _extract_second_model_content_by_protocol(protocol, resp_data).strip()
    if not content:
        return False, "模型未返回角色介绍内容"
    return True, content


def generate_role_introduction_sync(
    background: str,
    protocol: str,
    base_url: str,
    api_key: str,
    model_name: str,
    timeout_seconds: float,
) -> tuple[bool, str]:
    """Synchronous wrapper used by the Qt settings worker thread."""
    return asyncio.run(
        generate_role_introduction(
            background,
            protocol,
            base_url,
            api_key,
            model_name,
            timeout_seconds,
        )
    )
