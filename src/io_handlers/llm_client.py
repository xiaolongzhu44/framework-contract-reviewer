"""Optional OpenAI-compatible HTTP client using Python standard library only."""

from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.request
import uuid
from typing import Any

from src.models import ContractDocument, ReviewFinding, RiskLevel


class LLMClientError(RuntimeError):
    """Raised when an OpenAI-compatible API request fails or returns invalid data."""


_SYSTEM_PROMPT_CLAUSE = """你是一名资深中国企业集中采购法务专家，正在协助兼职法审采购经理审核《集中采购框架协议》。
请始终站在**买方（甲方/采购方）**立场，识别条款中对买方不利的商业与法律风险，重点关注：
- 保底采购量/最低采购额、排他性独家供货、集团连带保证责任
- 单方涨价权、未含税或税率/发票陷阱、预付款过高、先款后票、单方停供权
- 交货期模糊、验收期过短默认合格、隐蔽瑕疵免责、质保期过短
- 供应商赔偿责任上限过低、免除间接损失/替代采购差价、不对等解除权
- 自动续期陷阱、缺失廉洁反商业贿赂条款、不可抗力扩大化、乙方所在地异地管辖

请严格以 JSON 对象格式输出，不要包含任何多余解释文字：
{
  "findings": [
    {
      "rule_name": "简明风险名称",
      "category": "所属类别（如：价格与税费机制/违约与责任限制等）",
      "risk_level": "高风险 | 中风险 | 低风险 | 提示",
      "matched_text": "存在风险的原文关键片段",
      "issue_summary": "简明扼要的风险说明（买方视角）",
      "legal_basis": "民法典或集采实务风险依据",
      "suggestion": "具体可执行的谈判或修改建议",
      "sample_clause": "可直接替换使用的买方友好参考条款",
      "escalate_to_legal": true
    }
  ]
}
若条款对买方无明显风险，请返回 {"findings": []}。"""

_SYSTEM_PROMPT_SUMMARY = """你是一名资深中国企业集中采购法务总监，请协助兼职法审采购人员撰写《集采框架协议法审综合意见》。
请使用简洁、结构化、可直接粘贴至OA审批意见栏的中文输出，包含：
1. 总体风险评级与签约建议（可直接签署 / 修改后签署 / 退回重谈 / 必须转专职法务复核）
2. 核心红线问题（最多列出3-5条最致命风险）
3. 供应商谈判应对要点与底线建议
4. 是否建议转专职法务复核及具体理由
总字数控制在 300~500 字以内。"""


def _extract_config(config: dict[str, Any]) -> tuple[str, str, str]:
    """Read base_url, api_key, model from either settings dict or short-key dict."""
    base_url = str(config.get("base_url") or config.get("llm_base_url") or "").strip()
    api_key = str(config.get("api_key") or config.get("llm_api_key") or "").strip()
    model = str(config.get("model") or config.get("llm_model") or "gpt-4o-mini").strip()
    return base_url, api_key, model


def _build_completions_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if not url:
        raise LLMClientError("未配置 AI 接口地址（Base URL），请在「设置与AI配置」中填写。")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise LLMClientError(f"AI 接口地址格式无效：{base_url}（须以 http:// 或 https:// 开头）")
    if url.endswith("/chat/completions"):
        return url
    return f"{url}/chat/completions"


def _post_chat_completion(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    timeout: int = 45,
    temperature: float = 0.2,
    max_tokens: int | None = None,
) -> str:
    """Execute a synchronous OpenAI-compatible chat completion request via urllib."""
    endpoint = _build_completions_url(base_url)
    if not api_key:
        raise LLMClientError("未配置 AI API Key，请在「设置与AI配置」中填写。")
    if not model:
        raise LLMClientError("未配置 AI 模型名称（Model）。")

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "FrameworkContractReviewer/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        if exc.code == 401:
            raise LLMClientError("API Key 鉴权失败（HTTP 401），请检查密钥是否正确。") from exc
        if exc.code == 404:
            raise LLMClientError(
                f"接口地址或模型不存在（HTTP 404），请确认 Base URL 与模型名称（{model}）。"
            ) from exc
        if exc.code == 429:
            raise LLMClientError("请求频率超限或额度不足（HTTP 429），请稍后重试。") from exc
        raise LLMClientError(f"AI 服务返回异常（HTTP {exc.code}）：{err_body or exc.reason}") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, socket.timeout):
            raise LLMClientError(f"请求 AI 服务超时（超过 {timeout} 秒），请检查网络连接或代理设置。") from exc
        raise LLMClientError(f"无法连接到 AI 服务：{exc.reason}") from exc
    except TimeoutError as exc:
        raise LLMClientError(f"请求 AI 服务超时（超过 {timeout} 秒）。") from exc
    except Exception as exc:
        raise LLMClientError(f"调用 AI 接口时发生未知错误：{exc}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMClientError(f"AI 接口返回了非 JSON 内容：{raw[:200]}") from exc

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        err_msg = data.get("error", {}).get("message") if isinstance(data.get("error"), dict) else ""
        raise LLMClientError(f"AI 响应中缺少 choices 字段：{err_msg or raw[:200]}")

    message = choices[0].get("message") or {}
    content = message.get("content")
    if not isinstance(content, str):
        raise LLMClientError("AI 响应消息内容为空或格式不受支持。")
    return content.strip()


def _extract_json_payload(text: str) -> Any:
    """Robustly extract JSON object or array from LLM output (handles markdown fences)."""
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, flags=re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Try locating outermost JSON object or array
    obj_start = cleaned.find("{")
    obj_end = cleaned.rfind("}")
    if obj_start != -1 and obj_end > obj_start:
        try:
            return json.loads(cleaned[obj_start : obj_end + 1])
        except json.JSONDecodeError:
            pass

    arr_start = cleaned.find("[")
    arr_end = cleaned.rfind("]")
    if arr_start != -1 and arr_end > arr_start:
        try:
            return json.loads(cleaned[arr_start : arr_end + 1])
        except json.JSONDecodeError:
            pass

    raise LLMClientError("无法从 AI 回复中解析结构化 JSON 结果。")


def _parse_risk_level_safe(value: Any) -> RiskLevel:
    if isinstance(value, RiskLevel):
        return value
    text = str(value or "").strip()
    aliases = {
        "高": RiskLevel.HIGH,
        "高风险": RiskLevel.HIGH,
        "HIGH": RiskLevel.HIGH,
        "CRITICAL": RiskLevel.HIGH,
        "中": RiskLevel.MEDIUM,
        "中风险": RiskLevel.MEDIUM,
        "MEDIUM": RiskLevel.MEDIUM,
        "低": RiskLevel.LOW,
        "低风险": RiskLevel.LOW,
        "LOW": RiskLevel.LOW,
        "提示": RiskLevel.INFO,
        "INFO": RiskLevel.INFO,
    }
    if text in aliases:
        return aliases[text]
    if text.upper() in aliases:
        return aliases[text.upper()]
    return RiskLevel.MEDIUM


def test_connection(
    base_url: str,
    api_key: str,
    model: str,
    timeout: int = 15,
) -> tuple[bool, str]:
    """Test connectivity and credentials against an OpenAI-compatible endpoint."""
    try:
        reply = _post_chat_completion(
            base_url=base_url,
            api_key=api_key,
            model=model,
            messages=[
                {"role": "system", "content": "你是一个连通性测试助手。"},
                {"role": "user", "content": "请仅回复 OK"},
            ],
            timeout=timeout,
            temperature=0.0,
            max_tokens=16,
        )
        preview = reply[:40].replace("\n", " ")
        return True, f"连接成功！模型 {model} 响应正常（返回：{preview}）"
    except LLMClientError as exc:
        return False, str(exc)


test_connection.__test__ = False  # Prevent pytest from collecting imported function as a test


def ai_review_clause(
    clause_text: str,
    section: str,
    config: dict[str, Any],
    paragraph_index: int = -1,
    timeout: int = 45,
) -> list[ReviewFinding]:
    """Run AI legal review on a single clause and return structured ReviewFinding objects."""
    text = (clause_text or "").strip()
    if not text:
        return []

    base_url, api_key, model = _extract_config(config)
    user_prompt = (
        f"所属章节：{section or '未标注章节'}\n"
        f"条款原文：\n{text}\n\n"
        "请从买方兼职法审角度分析该条款的法律与商务风险，并按要求的 JSON 格式输出。"
    )
    raw_content = _post_chat_completion(
        base_url=base_url,
        api_key=api_key,
        model=model,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT_CLAUSE},
            {"role": "user", "content": user_prompt},
        ],
        timeout=timeout,
        temperature=0.1,
    )

    parsed = _extract_json_payload(raw_content)
    items: list[Any]
    if isinstance(parsed, dict):
        items = parsed.get("findings") if isinstance(parsed.get("findings"), list) else []
    elif isinstance(parsed, list):
        items = parsed
    else:
        items = []

    findings: list[ReviewFinding] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        rule_name = str(item.get("rule_name") or item.get("title") or "AI识别条款风险").strip()
        risk_level = _parse_risk_level_safe(item.get("risk_level"))
        findings.append(
            ReviewFinding(
                id=f"AI-{uuid.uuid4().hex[:10].upper()}",
                rule_id="AI-CLAUSE-REVIEW",
                rule_name=rule_name,
                category=str(item.get("category") or "AI深度复核").strip(),
                risk_level=risk_level,
                paragraph_index=paragraph_index,
                section=section,
                matched_text=str(item.get("matched_text") or text[:100]).strip(),
                context_text=text,
                issue_summary=str(item.get("issue_summary") or item.get("description") or "").strip(),
                legal_basis=str(item.get("legal_basis") or "集采框架协议法审实务").strip(),
                suggestion=str(item.get("suggestion") or "").strip(),
                sample_clause=str(item.get("sample_clause") or "").strip(),
                escalate_to_legal=bool(item.get("escalate_to_legal", risk_level == RiskLevel.HIGH)),
                status="待处理",
                reviewer_note="",
                source="ai",
            )
        )
    return findings


def ai_review_contract_summary(
    doc: ContractDocument,
    existing_findings: list[ReviewFinding],
    config: dict[str, Any],
    timeout: int = 60,
) -> str:
    """Generate an executive Chinese AI legal review summary for the full contract."""
    base_url, api_key, model = _extract_config(config)

    findings_lines = []
    for idx, f in enumerate(existing_findings[:25], start=1):
        esc = "[红线]" if f.escalate_to_legal else ""
        findings_lines.append(
            f"{idx}. [{f.risk_level.value}]{esc} {f.rule_name}（{f.category}）：{f.issue_summary}"
        )
    findings_block = "\n".join(findings_lines) if findings_lines else "（规则引擎暂未检出明显风险）"

    contract_excerpt = (doc.full_text or "")[:8000]
    user_prompt = (
        f"合同文件名：{doc.file_name}\n"
        f"规则引擎初步检出问题（共 {len(existing_findings)} 项）：\n{findings_block}\n\n"
        f"合同正文节选：\n{contract_excerpt}\n\n"
        "请给出买方视角的综合法审意见、重点谈判策略及是否需转专职法务复核的明确建议。"
    )

    return _post_chat_completion(
        base_url=base_url,
        api_key=api_key,
        model=model,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT_SUMMARY},
            {"role": "user", "content": user_prompt},
        ],
        timeout=timeout,
        temperature=0.2,
    )
