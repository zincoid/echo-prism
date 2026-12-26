"""OpenAI-compatible LLMGateway built on `langchain-openai` with native Pydantic binding."""

import json
import re
from collections.abc import AsyncIterator, Sequence
from typing import Any, TypeVar

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from pydantic import BaseModel, SecretStr

from app.config import Settings
from app.domain.analysis import TokenUsage
from app.domain.errors import PermanentError, TransientError
from app.logging import get_logger

logger = get_logger(__name__)
SchemaT = TypeVar("SchemaT", bound=BaseModel)
_LEAKED_MARKUP_RE = re.compile(r"<\s*/?\s*[|｜]\s*(?:DSML|tool[_\u2581]calls?)", re.IGNORECASE)


def _chunk_text(chunk: Any) -> str:
    content = getattr(chunk, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(p.get("text", "")) if isinstance(p, dict) else str(p) for p in content)
    return ""


def _extract_usage(message: Any) -> TokenUsage:
    meta = getattr(message, "usage_metadata", None) or {}
    if isinstance(meta, dict) and meta:
        prompt = int(meta.get("input_tokens") or 0)
        completion = int(meta.get("output_tokens") or 0)
        total = int(meta.get("total_tokens") or (prompt + completion))
        return TokenUsage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=total)
    resp_meta = getattr(message, "response_metadata", None) or {}
    token_usage = resp_meta.get("token_usage") if isinstance(resp_meta, dict) else None
    if isinstance(token_usage, dict):
        prompt = int(token_usage.get("prompt_tokens") or 0)
        completion = int(token_usage.get("completion_tokens") or 0)
        total = int(token_usage.get("total_tokens") or (prompt + completion))
        return TokenUsage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=total)
    return TokenUsage()


class OpenAICompatibleLLMGateway:
    """Implements `LLMGateway` using SiliconFlow or OpenAI-compatible tiered endpoints."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        api_key = SecretStr(settings.llm_api_key or "sk-unconfigured")
        self._reasoning = ChatOpenAI(
            model=settings.llm_reasoning_model,
            api_key=api_key,
            base_url=settings.llm_base_url,
            temperature=0.1,
            max_tokens=8192,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
        self._fast = ChatOpenAI(
            model=settings.llm_fast_model,
            api_key=api_key,
            base_url=settings.llm_base_url,
            temperature=0.0,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
        self._embeddings = OpenAIEmbeddings(
            model=settings.llm_embedding_model,
            api_key=api_key,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            check_embedding_ctx_length=False,
        )

    def _ensure_key(self) -> None:
        if not self._settings.llm_api_key:
            raise PermanentError(
                "LLM_API_KEY is not configured; set a valid OpenAI-compatible API key in .env"
            )

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[SchemaT],
        fast: bool = False,
    ) -> tuple[SchemaT, TokenUsage]:
        self._ensure_key()
        model = self._fast if fast else self._reasoning
        messages: list[BaseMessage] = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ]
        # Prefer `function_calling`; fall back to schema-guided `json_mode` if truncated.
        last_err: Exception | None = None
        for method in ("function_calling", "json_mode"):
            if method == "function_calling":
                call_msgs = messages
            else:
                schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
                call_msgs = [
                    SystemMessage(
                        content=(
                            f"{system_prompt}\n\n"
                            "Return ONLY a valid JSON object strictly matching this JSON Schema "
                            f"(use the exact property names):\n{schema_json}"
                        )
                    ),
                    messages[1],
                ]
            runner = model.with_structured_output(schema, method=method, include_raw=True)
            try:
                outcome = await runner.ainvoke(call_msgs)
            except Exception as exc:
                logger.warning(
                    "structured_output_method_failed",
                    schema=schema.__name__,
                    method=method,
                    error=str(exc)[:200],
                )
                last_err = exc
                continue
            if isinstance(outcome, dict):
                parsed = outcome.get("parsed")
                raw_msg = outcome.get("raw")
                if isinstance(parsed, schema):
                    return parsed, _extract_usage(raw_msg)
                parse_err = outcome.get("parsing_error")
                if parse_err is not None:
                    logger.warning(
                        "structured_output_validation_failed",
                        schema=schema.__name__,
                        method=method,
                        error=str(parse_err)[:200],
                    )
                    last_err = parse_err if isinstance(parse_err, Exception) else None
            elif isinstance(outcome, schema):
                return outcome, TokenUsage()
        if last_err is not None:
            raise TransientError(f"LLM structured call failed: {last_err}") from last_err
        raise TransientError(f"LLM failed to produce valid {schema.__name__} payload")

    async def invoke_with_tools(
        self,
        *,
        messages: Sequence[Any],
        tools: Sequence[Any],
    ) -> tuple[Any, TokenUsage]:
        self._ensure_key()
        bound = self._reasoning.bind_tools(list(tools)) if tools else self._reasoning
        try:
            ai_message = await bound.ainvoke(list(messages))
        except Exception as exc:
            raise TransientError(f"LLM tool invocation failed: {exc}") from exc
        return ai_message, _extract_usage(ai_message)

    async def stream_with_tools(
        self,
        *,
        messages: Sequence[Any],
        tools: Sequence[Any],
    ) -> AsyncIterator[tuple[str, Any]]:
        """Stream answer tokens live while accumulating full AIMessage & tool_calls."""
        self._ensure_key()
        bound = self._reasoning.bind_tools(list(tools)) if tools else self._reasoning
        merged: Any = None
        saw_tool_chunks = False
        leaked_markup = False
        seen_text = ""
        try:
            async for chunk in bound.astream(list(messages)):
                merged = chunk if merged is None else merged + chunk
                if getattr(chunk, "tool_call_chunks", None):
                    saw_tool_chunks = True
                if not saw_tool_chunks and not leaked_markup:
                    delta = _chunk_text(chunk)
                    if delta:
                        seen_text += delta
                        if _LEAKED_MARKUP_RE.search(seen_text):
                            leaked_markup = True
                        else:
                            yield ("token", delta)
        except Exception as exc:
            raise TransientError(f"LLM streaming invocation failed: {exc}") from exc
        if merged is None:
            ai_message = AIMessage(content="")
        else:
            ai_message = AIMessage(
                content=merged.content,
                tool_calls=list(getattr(merged, "tool_calls", None) or []),
                additional_kwargs=dict(getattr(merged, "additional_kwargs", None) or {}),
                response_metadata=dict(getattr(merged, "response_metadata", None) or {}),
                usage_metadata=getattr(merged, "usage_metadata", None),
            )
        yield ("done", (ai_message, _extract_usage(ai_message)))

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]] | None:
        if not self._settings.llm_embedding_enabled or not self._settings.llm_api_key:
            return None
        if not texts:
            return []
        try:
            vectors: list[list[float]] = []
            batch_size = 32
            for start in range(0, len(texts), batch_size):
                chunk = [t[:2000] if t else " " for t in texts[start : start + batch_size]]
                vectors.extend(await self._embeddings.aembed_documents(chunk))
            return vectors
        except Exception as exc:
            logger.warning("embedding_fallback_degraded", error=str(exc))
            return None
