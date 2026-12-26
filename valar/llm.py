"""Model client (step 2a, decisions 4, 5, 67, 142 and 153 to 157).

Speaks the OpenAI format (chat completions) with a chain of providers: if a provider's quota is
used up (HTTP 429), credit is missing (402) or it is overloaded (503, decisions 210 and 213), the
next one takes over. Every answer is checked against a Pydantic schema; if it is
invalid there is exactly one retry with the error as a hint, then an error. Cost is logged
per call; once the monthly budget is reached, the client calls nothing more. A log (`CallLog`,
decision 200) gets prompt, answer, duration and error of every call, without a key.

The client never touches the save. Keys come only from the environment and never stand in database,
settings or error messages. Tests run without the net against a fake (`Transport`).
"""

import ipaddress
import json
import math
import os
import re
import sqlite3
import time
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Literal, Protocol, TypeVar
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from valar import apply
from valar.setting import current_names

T = TypeVar("T")

MAX_RESPONSE_BYTES = 1_000_000
MAX_LOGGED_ERROR = 500  # this much of an error answer stands in the log
MAX_LOGGED_RAW = 2000  # this much of an answer that is not in chat format
CHARS_PER_TOKEN = 4  # an estimate when a provider reports no token counts (as in the context builder)
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TAILNET = ipaddress.ip_network("100.64.0.0/10")  # Tailscale addresses (decision 274)
HOME_SUFFIXES = (".ts.net", ".local", ".lan", ".home.arpa")


def home_host(host: str) -> bool:
    """This machine, the home network or the tailnet: plain http may go there (decision 274), e.g. from the Synology to
    a local model on the PC. A name without a dot is a machine in the home network."""
    if host in LOCAL_HOSTS or host.endswith(HOME_SUFFIXES) or ("." not in host and ":" not in host):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private or address in TAILNET

UNCENSORED_HOST = "api.openuncensored.com"  # decision 358


def uncensored_host(provider: "ProviderSettings") -> bool:
    return urlsplit(provider.base_url).hostname == UNCENSORED_HOST


def template_thinking(provider: "ProviderSettings") -> bool | None:
    """What goes out as `enable_thinking`. OpenUncensored's models think at length unless told not to (measured with
    DeepSeek V4.1 Flash, decision 358); its models named "-thinking" are chosen for it."""
    if provider.thinking is None and uncensored_host(provider) and not provider.model.endswith("-thinking"):
        return False
    return provider.thinking


OutputMode = Literal["json_schema", "json_object", "none"]
Outcome = Literal["ok", "invalid", "quota", "error"]
ErrorCode = Literal["budget", "no_provider", "invalid_reply", "provider_error"]


# --- settings (file, without keys) ---


class ProviderSettings(BaseModel):
    """A provider with a model. Prices in euros per million tokens; 0 means free."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=40)
    base_url: str
    model: str = Field(min_length=1)
    key_env: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")  # name of the environment variable, never the key itself
    input_eur_per_million: float = Field(default=0, ge=0)
    output_eur_per_million: float = Field(default=0, ge=0)
    output: OutputMode = "json_schema"  # how the provider enforces JSON
    timeout_s: float = Field(default=60, gt=0, le=300)  # Gemini Flash took up to 32 s per call in the stress test
    # decision 274: a streamed call that sends nothing this long hands over (Gemini hung 60 s a turn in play); a local
    # model reading a long prompt may need more. Also the longest pause between two pieces of the stream.
    first_token_s: float = Field(default=20, gt=0, le=300)
    temperature: float | None = Field(default=None, ge=0, le=2)  # None: the provider's default
    top_p: float | None = Field(default=None, gt=0, le=1)
    # decision 356: False asks llama.cpp and vLLM to answer without the model's long thinking; None sends nothing
    thinking: bool | None = None
    max_tokens: int | None = Field(default=None, gt=0, le=32_000)

    @field_validator("base_url")
    @classmethod
    def _https_only(cls, url: str) -> str:
        """Keys go out only encrypted; unencrypted only into the home network (decision 274)."""
        parts = urlsplit(url)
        local = parts.scheme == "http" and bool(parts.hostname) and home_host(parts.hostname)
        if not (parts.scheme == "https" or local) or not parts.hostname or parts.query or parts.fragment:
            raise ValueError("Address must be https:// (http:// only in the home network or tailnet), without a ?-part")
        return url.rstrip("/")


class BudgetSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    warn_eur: float = Field(default=10, ge=0)
    stop_eur: float = Field(default=20, gt=0)

    @model_validator(mode="after")
    def _order(self) -> "BudgetSettings":
        if self.warn_eur > self.stop_eur:
            raise ValueError("Die Warnung muss vor dem Stopp kommen")
        return self


class EmbeddingSettings(BaseModel):
    """Where recall gets its vectors (decision 288). Without this section, an OpenRouter provider's key is used with
    EMBEDDING_MODEL; `model = ""` switches vectors off."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: str = "https://openrouter.ai/api/v1"
    model: str = "openai/text-embedding-3-large"  # decision 330
    key_env: str = Field(default="", pattern=r"^([A-Z][A-Z0-9_]*)?$")  # empty: the key of an OpenRouter provider
    dimensions: int = Field(default=512, ge=64, le=4096)
    timeout_s: float = Field(default=15, gt=0, le=120)


class ModelSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    embedding: EmbeddingSettings | None = None  # decision 288
    budget: BudgetSettings = BudgetSettings()
    # which game master runs the turn (decision 252): the old two calls, or one call with proposed changes
    pipeline: Literal["two_calls", "one_call"] = "one_call"  # default since the measurement of decision 253
    provider: tuple[ProviderSettings, ...] = Field(min_length=1)  # in dieser Reihenfolge versucht

    @model_validator(mode="after")
    def _unique(self) -> "ModelSettings":
        names = [p.name for p in self.provider]
        if len(set(names)) != len(names):
            raise ValueError("Jeder Anbieter braucht einen eigenen Namen")
        return self


def load_settings(path: str | Path) -> ModelSettings:
    """Reads the settings from a TOML file (template: modelle.example.toml)."""
    with open(path, "rb") as file:
        return ModelSettings.model_validate(tomllib.load(file))


def cost_micro_eur(provider: ProviderSettings, input_tokens: int, output_tokens: int) -> int:
    """Cost in millionths of a euro, rounded up: euros per million tokens times tokens."""
    return math.ceil(input_tokens * provider.input_eur_per_million + output_tokens * provider.output_eur_per_million)


# --- transport: the only way to the net ---


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: bytes


class TransportError(Exception):
    """Timeout or network error, no answer."""


class Transport(Protocol):
    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float) -> HttpResponse: ...

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> HttpResponse: ...


class CallLog(Protocol):
    """Records for every call what happened (`journal.CallRecorder`). Must never get a key."""

    def record(self, **call) -> None: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects are not followed: the key in the header would go to another address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class UrllibTransport:
    """HTTP with the standard library. Follows no redirect, reads at most MAX_RESPONSE_BYTES.

    `timeout` counts for the whole call, not only per read: OpenRouter sends spaces while waiting, and urllib's
    limit would never take hold (in the stress test a call hung for over 15 minutes). After the deadline the
    call ends at the next read; a single read waits `timeout` at most."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_NoRedirect)

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float) -> HttpResponse:
        return self._send(urllib.request.Request(url, data=body, headers=dict(headers), method="POST"), timeout)

    def post_stream(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float, first_byte: float | None = None):
        """A streamed POST (decision 270): the status and the lines as they come, within the whole timeout. Nothing for
        `first_byte` seconds, at the start or between two lines, ends it too (decision 274)."""
        deadline = time.monotonic() + timeout
        request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
        try:
            response = self._opener.open(request, timeout=min(timeout, first_byte or timeout))  # address checked
        except urllib.error.HTTPError as error:
            return error.code, iter([error.read(MAX_RESPONSE_BYTES)])
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise TransportError(type(error).__name__) from None

        def lines():
            size = 0
            with response:
                while size < MAX_RESPONSE_BYTES:
                    if time.monotonic() > deadline:
                        raise TransportError("Gesamtzeit überschritten")
                    try:
                        line = response.readline(65_536)
                    except (TimeoutError, OSError) as error:
                        raise TransportError(type(error).__name__) from None
                    if not line:
                        return
                    size += len(line)
                    yield line

        return response.status, lines()

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> HttpResponse:
        return self._send(urllib.request.Request(url, headers=dict(headers), method="GET"), timeout)

    def _send(self, request: urllib.request.Request, timeout: float) -> HttpResponse:
        deadline = time.monotonic() + timeout
        try:
            with self._opener.open(request, timeout=timeout) as response:  # address checked in ProviderSettings
                return HttpResponse(response.status, _read_until(response, deadline))
        except urllib.error.HTTPError as error:
            return HttpResponse(error.code, error.read(MAX_RESPONSE_BYTES))
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise TransportError(type(error).__name__) from None


def _read_until(response, deadline: float) -> bytes:
    """Reads what comes, up to the end, to MAX_RESPONSE_BYTES or to the deadline; after the deadline an error."""
    chunks: list[bytes] = []
    size = 0
    while size < MAX_RESPONSE_BYTES:
        if time.monotonic() > deadline:
            raise TimeoutError("Gesamtzeit überschritten")
        chunk = response.read1(min(65_536, MAX_RESPONSE_BYTES - size))
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
    return b"".join(chunks)


# --- Kostenprotokoll ---


class Ledger:
    """Cost per call in the table `model_call`, every entry in a transaction of its own."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def spent_micro_eur(self, month: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(cost_micro_eur), 0) FROM model_call WHERE month = ?", (month,)
        ).fetchone()
        return row[0]

    def record(self, *, month: str, provider: ProviderSettings, input_tokens: int, output_tokens: int, outcome: Outcome) -> int:
        cost = cost_micro_eur(provider, input_tokens, output_tokens)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            apply.record_model_call(
                self.conn,
                month=month,
                provider=provider.name,
                model=provider.model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_micro_eur=cost,
                outcome=outcome,
            )
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        return cost


# --- Client ---


class ModelError(RuntimeError):
    """No valid result. The save is untouched. The message never holds a key."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Reply[V]:
    value: V
    provider: str
    model: str
    attempts: int  # calls to the provider that answered, 1 or 2
    budget_warning: bool  # the month's warning threshold is reached


@dataclass(frozen=True)
class _Answer:
    """A provider's answer, not yet checked. `log` writes it to the log as soon as the result is known."""

    text: str | None
    input_tokens: int
    output_tokens: int
    log: Callable[..., None]


# A troubled provider rests this long: it moves back in the chain (decision 223).
REST_S = 300
# Not available now: no credit, quota used up, gateway trouble, overloaded. A timeout too.
UNAVAILABLE = (402, 429, 502, 503, 504)
# ponytail: kept in the process, empty after a restart; enough for a server with one player.
RESTING: dict[str, float] = {}  # provider name → monotonic time until which it rests


class _Unavailable(Exception):
    """This provider cannot now (UNAVAILABLE or no answer). It rests, the next one takes over."""


class _Failed(Exception):
    """This provider failed this call (another HTTP error, or two invalid replies). The next one gets the call without
    a rest for this one (decision 251); if every provider fails, the first such error is raised."""

    def __init__(self, error: "ModelError") -> None:
        super().__init__(str(error))
        self.error = error


class ModelClient:
    def __init__(
        self,
        settings: ModelSettings,
        ledger: Ledger,
        *,
        transport: Transport | None = None,
        environ: Mapping[str, str] = os.environ,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        call_log: CallLog | None = None,
        resting: dict[str, float] = RESTING,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        self.ledger = ledger
        self.resting = resting
        self.clock = clock
        self.transport = transport or UrllibTransport()
        self.environ = environ
        self.now = now
        self.call_log = call_log

    on_text: Callable[[str], None] | None = None  # decision 270: the story as it is written, for the web page

    def request(self, messages: list[dict[str, str]], adapter: TypeAdapter[T], *, schema_name: str = "antwort") -> Reply[T]:
        """Asks the providers in turn until one gives a valid answer or all are used up.
        Whoever rests comes after the others, but never not at all (decision 223)."""
        messages = [{**m, "content": current_names(m["content"])} for m in messages]  # decision 339
        month = self.now().strftime("%Y-%m")
        usable = [(p, self.environ.get(p.key_env, "")) for p in self.settings.provider]
        usable = [(p, key) for p, key in usable if key]
        if not usable:
            raise ModelError("no_provider", "No provider has a key in the environment.")
        now = self.clock()
        usable.sort(key=lambda pair: self.resting.get(pair[0].name, 0) > now)  # stable: the chain stays the same otherwise
        failures: list[ModelError] = []
        for provider, key in usable:
            try:
                value, attempts = self._ask(provider, key, month, messages, adapter, schema_name)
            except _Unavailable:
                self.resting[provider.name] = self.clock() + REST_S
                continue
            except _Failed as failure:  # decision 251: a real error or two invalid replies hand over, without rest
                failures.append(failure.error)
                continue
            self.resting.pop(provider.name, None)
            warn = self.ledger.spent_micro_eur(month) >= self.settings.budget.warn_eur * 1_000_000
            return Reply(value, provider.name, provider.model, attempts, warn)
        if failures:
            raise failures[0]
        raise ModelError(
            "no_provider", "No provider answers right now: quota, credit, overload or timeout."
        )

    def _ask(
        self,
        provider: ProviderSettings,
        key: str,
        month: str,
        messages: list[dict[str, str]],
        adapter: TypeAdapter[T],
        schema_name: str,
    ) -> tuple[T, int]:
        conversation = list(messages)
        rest: dict | None = None  # decision 325: the reply without its story; the second call asks for that alone
        for attempt in (1, 2, 3):  # the third only for a story still missing when all the rest is there (343)
            if self.ledger.spent_micro_eur(month) >= self.settings.budget.stop_eur * 1_000_000:
                raise ModelError("budget", f"Monthly budget of {self.settings.budget.stop_eur:g} € reached.")
            answer = self._call(provider, key, month, conversation, adapter, schema_name, attempt,
                                plain=rest is not None)
            try:
                text = _strip_fences(answer.text or "")
                if rest is not None:
                    text = json.dumps(rest | {"text": _told(text)})
                value = _read(adapter, text, last=attempt >= 2)
            except ValidationError as error:
                answer.log("invalid", error=_redact(_problems(error), key))
                self.ledger.record(
                    month=month,
                    provider=provider,
                    input_tokens=answer.input_tokens,
                    output_tokens=answer.output_tokens,
                    outcome="invalid",
                )
                asked, rest = rest is not None, _storyless(answer.text or "") if schema_name in STREAMED else None
                if attempt > 1 and (asked or rest is None):
                    raise _Failed(
                        ModelError("invalid_reply", f"{provider.name}: the retry does not fit the schema either.")
                    ) from None
                if rest is not None:
                    conversation = list(messages) + [{"role": "assistant", "content": json.dumps(rest, ensure_ascii=False)},
                                     {"role": "user", "content": STORY_ONLY}]
                    continue
                conversation += [
                    {"role": "assistant", "content": answer.text or ""},
                    {"role": "user", "content": _correction(error)},
                ]
                continue
            answer.log("ok")
            self.ledger.record(
                month=month,
                provider=provider,
                input_tokens=answer.input_tokens,
                output_tokens=answer.output_tokens,
                outcome="ok",
            )
            return value, attempt
        raise AssertionError("unerreichbar")

    def _call(
        self,
        provider: ProviderSettings,
        key: str,
        month: str,
        messages: list[dict[str, str]],
        adapter: TypeAdapter[T],
        schema_name: str,
        attempt: int = 1,
        plain: bool = False,
    ) -> _Answer:
        body: dict = {"model": provider.model, "messages": messages}
        if provider.temperature is not None:
            body["temperature"] = provider.temperature
        if provider.max_tokens is not None:
            body["max_tokens"] = provider.max_tokens
        if provider.top_p is not None:
            body["top_p"] = provider.top_p
        if (think := template_thinking(provider)) is not None:
            body["chat_template_kwargs"] = {"enable_thinking": think}
        if plain:
            pass  # decision 325: a story as it is, no JSON around it
        elif provider.output == "json_schema" and (form := _schema_form(provider)) < NO_SCHEMA:
            schema = provider_schema(adapter.json_schema())
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": without_limits(schema) if form else schema},
            }
        elif provider.output == "json_schema":
            body["response_format"] = {"type": "json_object"}
        elif provider.output == "json_object":
            body["response_format"] = {"type": "json_object"}
        if "openrouter.ai" in provider.base_url and provider.model not in NO_REASONING_FIELD:
            reasoning = thinking(provider.model, schema_name)
            if reasoning is not None:
                body["reasoning"] = reasoning
        if "response_format" in body and "openrouter.ai" in provider.base_url:
            # Only sub-providers that can do the format; chance decides otherwise (decision 214).
            body["provider"] = {"require_parameters": True}
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        estimate = sum(len(m.get("content", "")) for m in messages) // CHARS_PER_TOKEN
        started = time.monotonic()

        def log(outcome: Outcome, *, status: int | None = None, error: str | None = None, reply: str | None = None,
                input_tokens: int = 0, output_tokens: int = 0) -> None:
            """To the log, never with a key: text is cleaned, of sign-in errors only the code is left."""
            if self.call_log is None:
                return
            self.call_log.record(
                purpose=schema_name,
                provider=provider.name,
                model=provider.model,
                attempt=attempt,
                duration_ms=round((time.monotonic() - started) * 1000),
                outcome=outcome,
                http_status=status,
                error=_redact(error, key) if error else None,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                messages=_redact(json.dumps(messages, ensure_ascii=False), key),
                reply=_redact(reply, key) if reply is not None else None,
            )

        def failed(outcome: Outcome, **details) -> None:
            log(outcome, **details)
            self.ledger.record(month=month, provider=provider, input_tokens=0, output_tokens=0, outcome=outcome)

        stream = self.on_text is not None and schema_name in STREAMED and hasattr(self.transport, "post_stream")
        if stream:  # decision 270
            body["stream"] = True
        try:
            if stream:
                status, lines = self.transport.post_stream(
                    f"{provider.base_url}/chat/completions", headers, json.dumps(body).encode(), provider.timeout_s,
                    first_byte=provider.first_token_s,
                )
                if status == 200:
                    try:
                        text, usage = read_stream(lines, self.on_text, plain)
                    except ValueError as error:
                        failed("error", status=200, error=str(error))
                        raise _Failed(ModelError("provider_error", f"{provider.name}: error in the stream.")) from None
                    input_tokens = int(usage.get("prompt_tokens", estimate))
                    output_tokens = int(usage.get("completion_tokens", len(text) // CHARS_PER_TOKEN))
                    return _Answer(text or None, max(input_tokens, 0), max(output_tokens, 0),
                                   partial(log, status=200, reply=text, input_tokens=input_tokens,
                                           output_tokens=output_tokens))
                response = HttpResponse(status, b"".join(lines))
            else:
                response = self.transport.post(
                    f"{provider.base_url}/chat/completions", headers, json.dumps(body).encode(), provider.timeout_s
                )
        except TransportError as error:  # no answer: the next one, this one rests (decision 223)
            failed("error", error=f"keine Antwort ({error})")
            raise _Unavailable() from None
        if response.status in UNAVAILABLE:  # decisions 210, 213, 223: the next one, this one rests
            failed("quota" if response.status == 429 else "error", status=response.status, error=_error_body(response))
            raise _Unavailable()
        if response.status in (400, 404) and "reasoning" in body:
            # decision 311: this model does not take the wish to think less; ask again without it, and remember it
            failed("error", status=response.status, error=_error_body(response))
            NO_REASONING_FIELD.add(provider.model)
            return self._call(provider, key, month, messages, adapter, schema_name, attempt)
        if response.status == 400 and "json_schema" in body.get("response_format", {}) and "schema" in (_error_body(response) or "").casefold():
            # decision 350: the reply's form is too much for this model; ask again with a simpler one, and remember it
            failed("error", status=response.status, error=_error_body(response))
            SCHEMA_FORM[provider.model] = _schema_form(provider) + 1
            return self._call(provider, key, month, messages, adapter, schema_name, attempt)
        if response.status != 200:
            failed("error", status=response.status, error=_error_body(response))
            raise _Failed(ModelError("provider_error", f"{provider.name}: error {response.status}."))
        raw = response.body.decode("utf-8", errors="replace")
        try:
            data = json.loads(response.body)
            text = data["choices"][0]["message"].get("content")
            usage = data.get("usage") or {}
            input_tokens = int(usage.get("prompt_tokens", estimate))
            output_tokens = int(usage.get("completion_tokens", len(text or "") // CHARS_PER_TOKEN))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            # Not in chat format: like an invalid answer, without token counts; the estimate counts.
            return _Answer(None, estimate, 0, partial(log, status=200, reply=raw[:MAX_LOGGED_RAW], input_tokens=estimate))
        text = text if isinstance(text, str) else None
        input_tokens, output_tokens = max(input_tokens, 0), max(output_tokens, 0)
        return _Answer(
            text, input_tokens, output_tokens,
            partial(log, status=200, reply=text, input_tokens=input_tokens, output_tokens=output_tokens),
        )


# Models that think before they write; on OpenRouter they are asked to think less (decisions 272, 311).
# While the player waits for the story (STREAMED), as the table says; the summaries, secrets and nights after it
# too, for the next turn waits for them. Only the character's own questline, written once, is worth a little thought
# (measured: left alone, it took up to 47 s). Measured on one turn of 7,800 tokens:
# DeepSeek 0.7 to 1.9 s to the first word instead of 5 to 30 s, GLM about 1 s instead of up to 12.6 s.
TURN_THINKING: dict[str, dict] = {
    "nvidia/nemotron": {"enabled": False},  # thought 1,000 to 5,000 tokens a turn: 19 to 101 s (357)
    "deepseek/": {"enabled": False},
    **{prefix: {"effort": "low"} for prefix in
       ("x-ai/", "z-ai/", "google/gemini-", "qwen/", "moonshotai/", "minimax/", "openai/gpt-5")},
}
NO_REASONING_FIELD: set[str] = set()  # models that refused the field since the start


def thinking(model: str, purpose: str) -> dict | None:
    """What is asked of the model's thinking in this call (OpenRouter's `reasoning`), or None to leave it alone."""
    found = next((wish for prefix, wish in TURN_THINKING.items() if model.startswith(prefix)), None)
    if found is None:
        return None
    if purpose == "eigene" and not model.startswith("nvidia/nemotron"):  # a little thought took those 35 to over 120 s (357)
        return {"effort": "low"}
    return dict(found)


# --- Streaming (decision 270) ---

STREAMED = {"zug", "ausgang", "einstieg", "erzaehlung"}  # calls whose "text" the player reads as it comes
_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "r": "", "b": "", "f": ""}


def story_text(partial: str) -> str | None:
    """The "text" field of a reply that is still being written, as far as it has come; None before it starts."""
    found = re.search(r'"text"\s*:\s*"', partial)
    if found is None:
        return None
    out, i = [], found.end()
    while i < len(partial):
        char = partial[i]
        if char == '"':
            break
        if char == "\\":
            if i + 1 >= len(partial):
                break
            following = partial[i + 1]
            if following == "u":
                if i + 6 > len(partial):
                    break
                try:
                    out.append(chr(int(partial[i + 2:i + 6], 16)))
                except ValueError:
                    break
                i += 6
                continue
            out.append(_ESCAPES.get(following, following))
            i += 2
            continue
        out.append(char)
        i += 1
    return "".join(out)


MAX_BLANK = 400  # characters of nothing: a small model that writes only blanks until its limit is cut off (decision 319)


def read_stream(lines, on_text: Callable[[str], None], plain: bool = False) -> tuple[str, dict]:
    """Reads an OpenAI-style event stream: the whole content and the usage; on_text gets the story so far."""
    content, usage, shown, blank, piece = [], {}, None, 0, None
    for raw in lines:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:"):
            continue  # comments (": OPENROUTER PROCESSING") and blank lines
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        try:
            data = json.loads(payload)
        except ValueError:
            continue
        if "error" in data:
            raise ValueError(str(data["error"])[:200])
        usage = data.get("usage") or usage
        for choice in data.get("choices") or ():
            piece = (choice.get("delta") or {}).get("content")
            if piece:
                content.append(piece)
        so_far = "".join(content)
        text = so_far if plain and so_far.strip() and so_far.lstrip()[0] not in "{`" else story_text(so_far)
        if text is not None and text != shown:
            shown = text
            on_text(text)
        blank = blank + len(piece) if piece and not piece.strip() else 0 if piece else blank
        if blank > MAX_BLANK:
            break
    return "".join(content), usage


# --- ping: is the provider there, does the key count, does the model answer? (decisions 212 and 213) ---

PING_TIMEOUT_S = 10  # Modellliste
PING_CALL_TIMEOUT_S = 20  # a tiny call: an overloaded model takes longer, the page should not wait forever
PING_MESSAGES = [{"role": "user", "content": "Reply only with: OK"}]
PING_MAX_TOKENS = 5


USD_EUR = 0.92  # ponytail: a fixed rate for OpenRouter's prices; from a source of rates, should it be far off
OPENROUTER_FEE = 1.055  # fee when topping up (decision 214)


@dataclass(frozen=True)
class ModelOption:
    """A model from the provider's list (decision 236). Prices in euros per million tokens; None: unknown."""

    model: str
    input_eur_per_million: float | None = None
    output_eur_per_million: float | None = None


def list_models(provider: ProviderSettings, environ: Mapping[str, str], transport: Transport | None = None) -> list[ModelOption]:
    """The provider's chat models (`GET …/models`, free). At OpenRouter only what can do `response_format` (like
    `require_parameters` in play), with prices including the fee; at Mistral only chat models. Error: empty list."""
    key = environ.get(provider.key_env, "")
    if not key:
        return []
    try:
        response = (transport or UrllibTransport()).get(f"{provider.base_url}/models", {"Authorization": f"Bearer {key}"}, PING_TIMEOUT_S)
        data = json.loads(response.body)["data"] if response.status == 200 else []
    except (TransportError, ValueError, KeyError, TypeError):
        return []
    options = {}
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        if "supported_parameters" in entry and "response_format" not in (entry["supported_parameters"] or ()):
            continue
        if (entry.get("capabilities") or {}).get("completion_chat") is False:
            continue
        model = str(entry["id"]).removeprefix("models/")
        price = entry.get("pricing") or {}
        try:
            costs = [round(float(price[k]) * 1_000_000 * USD_EUR * OPENROUTER_FEE, 3) for k in ("prompt", "completion")]
        except (KeyError, TypeError, ValueError):
            costs = [None, None]
        if any(c is not None and c < 0 for c in costs):
            continue  # OpenRouter marks models with a changing price like this
        options[model] = ModelOption(model, *costs)
    return sorted(options.values(), key=lambda o: o.model)


@dataclass(frozen=True)
class PingResult:
    ok: bool  # reachable, the key counts, the model answers
    text: str  # for the page, without the provider's answer text
    status: int | None
    duration_ms: int


def ping(
    provider: ProviderSettings,
    environ: Mapping[str, str],
    *,
    transport: Transport | None = None,
    call_log: CallLog | None = None,
    ledger: Ledger | None = None,
    budget: BudgetSettings | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    resting: dict[str, float] = RESTING,
) -> PingResult:
    """First the list of models (`GET …/models`, free): reachable, key valid, model known. Then a tiny
    real call: only it shows missing credit (402), a used-up quota or overload. It counts against the budget like
    every call and is left out once the stop is reached."""
    key = environ.get(provider.key_env, "")
    if not key:
        return PingResult(False, "no key", None, 0)
    transport = transport or UrllibTransport()
    started = time.monotonic()

    def log(purpose: str, began: float, ok: bool, status: int | None, text: str, error: str | None, **call) -> None:
        if call_log is None:
            return
        call_log.record(
            purpose=purpose,
            provider=provider.name,
            model=provider.model,
            attempt=1,
            duration_ms=round((time.monotonic() - began) * 1000),
            outcome="ok" if ok else ("quota" if status == 429 else "error"),
            http_status=status,
            error=_redact(error, key) if error else (None if ok else text),
            input_tokens=call.get("input_tokens", 0),
            output_tokens=call.get("output_tokens", 0),
            messages=call.get("messages", "[]"),
            reply=_redact(call["reply"], key) if call.get("reply") is not None else None,
        )

    def done(ok: bool, text: str, status: int | None) -> PingResult:
        return PingResult(ok, _redact(text, key), status, round((time.monotonic() - started) * 1000))

    # 1. Modellliste
    try:
        response = transport.get(f"{provider.base_url}/models", {"Authorization": f"Bearer {key}"}, PING_TIMEOUT_S)
    except TransportError as problem:
        text = f"not reachable ({problem})"
        log("ping", started, False, None, text, f"keine Antwort ({problem})")
        return done(False, text, None)
    listed, text = _list_text(provider, response)
    log("ping", started, listed is not False, response.status, text, None if response.status == 200 else _error_body(response))
    if listed is False:
        return done(False, text, response.status)

    # 2. Mini-Aufruf
    month = now().strftime("%Y-%m")
    if ledger is not None and budget is not None and ledger.spent_micro_eur(month) >= budget.stop_eur * 1_000_000:
        return done(False, f"{text}; no test call, the monthly budget is reached", response.status)
    began = time.monotonic()
    body = {"model": provider.model, "messages": PING_MESSAGES, "max_tokens": PING_MAX_TOKENS}
    if (think := template_thinking(provider)) is not None:
        body["chat_template_kwargs"] = {"enable_thinking": think}
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    messages = json.dumps(PING_MESSAGES, ensure_ascii=False)
    try:
        answer = transport.post(f"{provider.base_url}/chat/completions", headers, json.dumps(body).encode(), PING_CALL_TIMEOUT_S)
    except TransportError as problem:
        text = f"the model does not answer within {PING_CALL_TIMEOUT_S} s ({problem}), probably overloaded"
        log("ping-aufruf", began, False, None, text, f"keine Antwort ({problem})", messages=messages)
        if ledger is not None:
            ledger.record(month=month, provider=provider, input_tokens=0, output_tokens=0, outcome="error")
        return done(False, text, None)
    ok, text, tokens = _call_text(provider, answer)
    reply = answer.body[:MAX_LOGGED_RAW].decode("utf-8", errors="replace") if ok else None
    log("ping-aufruf", began, ok, answer.status, text, None if ok else _error_body(answer), messages=messages, reply=reply, **tokens)
    if ledger is not None:
        outcome: Outcome = "ok" if ok else ("quota" if answer.status == 429 else "error")
        ledger.record(month=month, provider=provider, outcome=outcome, **({"input_tokens": 0, "output_tokens": 0} | tokens))
    if ok:
        resting.pop(provider.name, None)  # a green check: the provider is in front again at once
    return done(ok, text, answer.status)


def _list_text(provider: ProviderSettings, response: HttpResponse) -> tuple[bool | None, str]:
    """What the list of models says. False: failed here already; None: unreadable, the call decides."""
    if response.status in (401, 403):
        return False, f"key invalid or without rights (error {response.status})"
    if response.status == 429:
        return False, "reachable, key valid, but the quota is used up right now (error 429)"
    if response.status == 503:
        return False, "reachable, but overloaded (error 503)"
    if response.status != 200:
        return False, f"error {response.status}"
    try:
        # Mistral lists short names like `mistral-medium-latest` as `aliases` beside the ID (decision 232)
        names = {str(n) for m in json.loads(response.body)["data"] for n in [m["id"], *(m.get("aliases") or ())]}
    except (ValueError, KeyError, TypeError):
        return None, "reachable, key valid"
    if provider.model in names or f"models/{provider.model}" in names:
        return True, "reachable, key valid"
    return False, f"reachable, key valid, but the provider does not know the model {provider.model}"


def _call_text(provider: ProviderSettings, response: HttpResponse) -> tuple[bool, str, dict[str, int]]:
    """What the tiny call says, with tokens for the budget."""
    start = "reachable, key valid, but "
    if response.status == 402:
        return False, start + "no credit (error 402). For Gemini: use a key from a project without billing.", {}
    if response.status == 429:
        return False, start + "the quota is used up right now (error 429)", {}
    if response.status == 503:
        return False, start + f"the model {provider.model} is overloaded (error 503)", {}
    if response.status in (401, 403):
        return False, start + f"blocked for calls (error {response.status})", {}
    if response.status != 200:
        return False, start + f"the call fails (error {response.status})", {}
    try:
        usage = json.loads(response.body).get("usage") or {}
        tokens = {"input_tokens": max(int(usage.get("prompt_tokens", 0)), 0),
                  "output_tokens": max(int(usage.get("completion_tokens", 0)), 0)}
    except (ValueError, TypeError, AttributeError):
        tokens = {}
    return True, f"reachable, key valid, model {provider.model} answers", tokens


_DROPPED_KEYS = {"$defs", "discriminator", "title", "default"}


def provider_schema(schema: dict) -> dict:
    """The schema in the subset all providers understand (stress test 2c): references filled in, `anyOf` instead of
    `oneOf`, `enum` instead of `const`, no titles and defaults, and every field required.

    Gemini throws the unknown away otherwise and gives only {"action": {"type": "…"}} in call A; with DeepSeek
    the enforcing pushed the answer into the simplest branch. Required also means `type` with a default, so that the provider
    names the action; an optional field stays optional through `null` in the `anyOf`. Pydantic checks it afterwards as always.
    """
    defs = schema.get("$defs", {})

    def walk(node: object, seen: tuple[str, ...]) -> object:
        if isinstance(node, list):
            return [walk(item, seen) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            name = node["$ref"].rsplit("/", 1)[-1]
            if name in seen or name not in defs:
                raise ValueError(f"Schema mit Kreis oder unbekanntem Verweis: {name}")
            return walk(defs[name], seen + (name,))
        flat: dict = {}
        for key, value in node.items():
            if key in _DROPPED_KEYS or (key == "description" and isinstance(value, str)):  # the code's own notes (324)
                continue
            if key == "oneOf":
                flat["anyOf"] = walk(value, seen)
            elif key == "const":
                flat["enum"] = [value]
            else:
                flat[key] = walk(value, seen)
        if isinstance(flat.get("properties"), dict):
            flat["required"] = list(flat["properties"])
        return flat

    return walk(schema, ())


# Decision 350: how much of the reply's form a model is held to: 0 all of it, 1 without lengths and bounds, 2 only "JSON".
# What comes back is checked against the whole form either way.
SCHEMA_FORM: dict[str, int] = {}  # by model, since the start
NO_SCHEMA = 2
_LIMITS = {"minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minItems", "maxItems", "pattern"}


def _schema_form(provider: ProviderSettings) -> int:
    # measured in December 2026: every Gemini model refuses the turn's whole form ("too many states"), after up to 30 s
    return SCHEMA_FORM.get(provider.model, 1 if "generativelanguage.googleapis.com" in provider.base_url else 0)


def without_limits(node: object, names: bool = False) -> object:
    """The schema without lengths and bounds; `names`: the keys here are the fields' own names, not the schema's words."""
    if isinstance(node, list):
        return [without_limits(item) for item in node]
    if not isinstance(node, dict):
        return node
    return {key: without_limits(value, key == "properties" and not names) for key, value in node.items() if names or key not in _LIMITS}


def _strip_fences(text: str) -> str:
    """Small models like to put JSON in ```json … ```; the content counts."""
    match = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, flags=re.DOTALL)
    return match.group(1) if match else text


MAX_REPAIRS = 6  # rounds; a reply that needs more is asked again


def _read(adapter: TypeAdapter[T], text: str, *, last: bool) -> T:
    """The reply as the schema wants it. What is only too long is cut without a second call (decision 319; measured: a
    small model's description of 230 instead of 200 characters threw whole turns away). On the `last` try the story also
    survives a field nobody asked for, a broken end of the JSON or a broken entry of a list. Raises the first
    ValidationError when that does not help."""
    try:
        return adapter.validate_json(text)
    except ValidationError as error:
        first = problem = error
    if any(e["type"] == "json_invalid" for e in first.errors()):
        data, whole = _salvaged(text)
        if not data or not (whole or last):
            raise first
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise first
    for _ in range(MAX_REPAIRS):
        try:
            return adapter.validate_json(json.dumps(data))
        except ValidationError as error:
            problem = error
        if not _mended(data, problem, last):
            break
    raise first


STORY_ONLY = ("The rest of this reply is fine and stays. Only the story is missing. Write it now: the story alone as plain text, no"
              " JSON, no field name, no heading. It fits the changes above; what the answer above says is spoken in it. With a"
              " roll it ends before the outcome.")


def _storyless(text: str) -> dict | None:
    """A reply that is whole but for its story (measured with a small model: "text": [[true]], twice in a row), without
    the story; None when more is wrong with it (decision 325)."""
    data, _ = _salvaged(_strip_fences(text))
    if "changes" not in data or not isinstance(data["changes"], list) or isinstance(data.get("text"), str):
        return None
    return {key: value for key, value in data.items() if key in ("answer", "changes", "roll")}


def _told(text: str) -> str:
    """The story from a reply that should hold nothing else."""
    if text.lstrip().startswith("{"):
        found = _salvaged(text)[0].get("text")
        return found if isinstance(found, str) else ""
    text = re.sub(r'^\s*"?text"?\s*:\s*', "", text).strip()
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] == '"' else text


def _salvaged(text: str) -> tuple[dict, bool]:
    """The top-level fields of a JSON object that can still be read, and whether nothing that counts was lost."""
    decoder, found = json.JSONDecoder(strict=False), {}
    at = text.find("{")
    if at < 0:
        return {}, False
    try:
        data, _ = decoder.raw_decode(text, at)
        return (data, True) if isinstance(data, dict) else ({}, False)
    except (ValueError, RecursionError):
        pass
    at += 1
    done = at
    try:
        while True:
            at = _blank(text, at)
            key, at = decoder.raw_decode(text, at)
            at = _blank(text, at)
            if not isinstance(key, str) or text[at : at + 1] != ":":
                if isinstance(key, str) and len(key) > 100:  # the story without a name, whole (measured, decision 319)
                    found[key], done = None, at
                break
            found[key], at = decoder.raw_decode(text, _blank(text, at + 1))
            at = _blank(text, at)
            done = at
            if text[at : at + 1] != ",":
                break
            at += 1
    except (ValueError, RecursionError):
        pass
    # changes and a story are whole, and what broke off behind them was no roll: nothing is lost
    whole = "changes" in found and len(found) > 1 and '"roll' not in text[done:] and '"text' not in text[done:]
    return found, whole


def _blank(text: str, at: int) -> int:
    while at < len(text) and text[at].isspace():
        at += 1
    return at


def _mended(data: dict, problem: ValidationError, last: bool) -> bool:
    """Mends in place what the errors name; False when nothing could be done."""
    done, drop = False, set()
    for error in problem.errors():
        holder, key = _at(data, error["loc"])
        if holder is None:
            continue
        value, limit = holder[key], (error.get("ctx") or {}).get("max_length")
        if error["type"] == "string_too_long" and isinstance(value, str):
            holder[key] = _shorter(value, limit)
        elif last and error["type"] == "extra_forbidden" and isinstance(holder, dict) and "text" in data:  # a story is at stake
            del holder[key]
        elif last and len(error["loc"]) > 1 and isinstance(error["loc"][1], int) and isinstance(data.get(error["loc"][0]), list):
            drop.add(error["loc"][:2])
            continue
        else:
            continue
        done = True
    for field, number in sorted(drop, key=lambda one: -one[1]):
        if number < len(data[field]):
            del data[field][number]
            done = True
    return done


def _at(data, loc: tuple) -> tuple[dict | list | None, str | int | None]:
    """Holder and key of the value an error names. Pydantic puts the kind of a union into the path; it is no key."""
    holder, key = None, None
    here = data
    for part in loc:
        if isinstance(here, dict) and part in here or isinstance(here, list) and isinstance(part, int) and part < len(here):
            holder, key, here = here, part, here[part]
    return holder, key


def _shorter(text: str, limit: int) -> str:
    """Cut to `limit`, a long text behind its last whole sentence."""
    cut = text[:limit]
    end = max(cut.rfind(mark) for mark in (". ", "! ", "? ", ".“", "!“", "?“", '."', ".\n"))
    return cut[: end + 2].rstrip() if end > limit // 2 else cut


def _problems(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'Antwort'}: {e['msg']}" for e in error.errors()[:5])


def _correction(error: ValidationError) -> str:
    """The hint for the one retry: what did not fit in the JSON, without repeating the input."""
    # decision 294: in English like every instruction (the game is English, decision 292)
    hint = ""
    if any(e["loc"] == ("text",) for e in error.errors()):  # measured: "text": [[null]] twice in a row (decision 319)
        hint = (' "text" must hold the whole story as one string in double quotes; it opens with a word of narration, never'
                " with a bracket.")
    return f"The reply does not fit the schema ({_problems(error)}).{hint} Reply only with valid JSON that fits the schema."


def _error_body(response: HttpResponse) -> str | None:
    """The start of an error answer for the log. Nothing for sign-in errors (401, 403): providers like to
    repeat parts of the key there."""
    if response.status in (401, 403):
        return None
    return response.body[:MAX_LOGGED_ERROR].decode("utf-8", errors="replace") or None


def _redact(text: str, key: str) -> str:
    return text.replace(key, "***") if key else text
