from contextlib import nullcontext
import threading
import time
from typing import Any

from google import genai
from google.genai import types
from langfuse import Langfuse
from pydantic import BaseModel, ConfigDict

from app.config import settings
from app.schemas.documents import ExtractionOutput

GEMINI_MODEL = "gemini-2.5-flash-lite"
MAX_RETRIES = 1
RETRY_BACKOFF_SECONDS = 0.5

_SYSTEM_INSTRUCTION = (
    "You are an Indonesian back-office document parser. "
    "Extract fields strictly from the provided redacted OCR text into the target JSON schema. "
    "Preserve all redaction placeholders such as <ID_NIK_1>, <ID_NPWP_1>, <ID_NAME_1>, "
    "<ID_DOB_1>, <ID_ADDRESS_1>, <ID_PHONE_1>, and <PERSON_1> verbatim. "
    "Never invent numbers or fields that do not appear in the text."
)

_client_lock = threading.Lock()
_genai_client: genai.Client | None = None
_langfuse_client: Langfuse | None = None


class ParseResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    success: bool
    output: ExtractionOutput
    error: str | None = None
    langfuse_trace_id: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0


def get_genai_client() -> genai.Client | None:
    global _genai_client
    if not settings.gemini_api_key:
        return None
    if _genai_client is None:
        with _client_lock:
            if _genai_client is None:
                _genai_client = genai.Client(api_key=settings.gemini_api_key)
    return _genai_client


def get_langfuse_client() -> Langfuse | None:
    global _langfuse_client
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return None
    if _langfuse_client is None:
        with _client_lock:
            if _langfuse_client is None:
                _langfuse_client = Langfuse(
                    public_key=settings.langfuse_public_key,
                    secret_key=settings.langfuse_secret_key,
                    host=settings.langfuse_host,
                )
    return _langfuse_client


def _extract_parsed_output(response: Any) -> ExtractionOutput:
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, ExtractionOutput):
        return parsed
    if isinstance(parsed, dict):
        return ExtractionOutput.model_validate(parsed)

    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return ExtractionOutput.model_validate_json(text)

    raise ValueError("Empty or unparseable Gemini structured output.")


def _extract_token_counts(response: Any) -> tuple[int, int]:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return 0, 0
    in_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
    out_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
    return in_tokens, out_tokens


def parse_redacted_document(
    redacted_text: str,
    *,
    genai_client: Any | None = None,
    langfuse_client: Any | None = None,
    model: str = GEMINI_MODEL,
    max_retries: int = MAX_RETRIES,
    retry_backoff_seconds: float = RETRY_BACKOFF_SECONDS,
) -> ParseResult:
    start_ts = time.perf_counter()
    client = genai_client if genai_client is not None else get_genai_client()
    lf = langfuse_client if langfuse_client is not None else get_langfuse_client()

    if client is None:
        return ParseResult(
            success=False,
            output=ExtractionOutput(doc_type="UNKNOWN"),
            error="LLM_PARSING_FAILED",
            latency_ms=int((time.perf_counter() - start_ts) * 1000),
        )

    config = types.GenerateContentConfig(
        system_instruction=_SYSTEM_INSTRUCTION,
        temperature=0.0,
        response_mime_type="application/json",
        response_schema=ExtractionOutput,
    )

    obs_ctx = nullcontext(None)
    if lf is not None:
        try:
            obs_ctx = lf.start_as_current_observation(
                name="gemini_structured_parse",
                as_type="generation",
                model=model,
                input={"redacted_text": redacted_text},
            )
        except Exception:
            obs_ctx = nullcontext(None)

    trace_id: str | None = None
    total_in = 0
    total_out = 0

    with obs_ctx as obs:
        if obs is not None:
            trace_id = getattr(obs, "trace_id", None) or (
                lf.get_current_trace_id() if lf is not None else None
            )

        last_exc: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=redacted_text,
                    config=config,
                )
                in_tok, out_tok = _extract_token_counts(response)
                total_in += in_tok
                total_out += out_tok
                output = _extract_parsed_output(response)
                latency_ms = int((time.perf_counter() - start_ts) * 1000)

                if obs is not None:
                    try:
                        obs.update(
                            output=output.model_dump(),
                            usage_details={"input": total_in, "output": total_out},
                            metadata={"latency_ms": latency_ms, "attempts": attempt + 1},
                        )
                    except Exception:
                        pass

                return ParseResult(
                    success=True,
                    output=output,
                    langfuse_trace_id=trace_id,
                    input_tokens=total_in,
                    output_tokens=total_out,
                    latency_ms=latency_ms,
                )
            except Exception as exc:
                last_exc = exc
                if attempt < max_retries and retry_backoff_seconds > 0:
                    time.sleep(retry_backoff_seconds * (attempt + 1))

        latency_ms = int((time.perf_counter() - start_ts) * 1000)
        if obs is not None:
            try:
                obs.update(
                    level="ERROR",
                    status_message=type(last_exc).__name__ if last_exc else "LLM_PARSING_FAILED",
                    usage_details={"input": total_in, "output": total_out},
                    metadata={"latency_ms": latency_ms, "attempts": max_retries + 1},
                )
            except Exception:
                pass

    return ParseResult(
        success=False,
        output=ExtractionOutput(doc_type="UNKNOWN"),
        error="LLM_PARSING_FAILED",
        langfuse_trace_id=trace_id,
        input_tokens=total_in,
        output_tokens=total_out,
        latency_ms=latency_ms,
    )
