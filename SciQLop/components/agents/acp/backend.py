"""`AcpAgentBackend` — the AgentBackend protocol for ACP-speaking agent CLIs.

A plugin subclasses this and supplies the agent-specific bits:

- `acp_command()` — how to spawn the agent's ACP server (e.g. ["kimi", "acp"]);
- `cli_label` — display name used in error messages;
- model discovery (`model_choices`) — ACP's config-options cover model
  *selection* (config_id "model"), not enumeration, which differs per agent.

Everything else is shared: subprocess lifecycle, initialize handshake,
in-process MCP tool server, prompt streaming (turn correlation is JSON-RPC
request/response — no per-turn stream sniffing), permission gating, slash
commands, session list/resume/replay/delete (delete when the agent advertises it).

One known ACP limitation: the protocol has no system-prompt channel, so the
agent runs with its own persona. SciQLop's tool descriptions carry the
operational guidance instead.
"""

from __future__ import annotations

import asyncio
import base64
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Awaitable, Callable, List, Optional

from ..backend import BackendContext, Cost, SessionEntry, SignInNeeded, StreamBlock, UsageSnapshot
from ..chat import ChatMessage, ToolActivityBlock
from ..settings import AgentWriteMode
from . import sessions as _acp_sessions
from .client import AcpClientHandler, permission_answer
from .permissions import ToolCall, ToolCalls, sciqlop_tool
from .stream import AcpStreamTranslator, step_name
from .tool_server import SciqlopToolServer

try:
    import acp
    from acp.schema import (
        AvailableCommandsUpdate,
        ClientCapabilities,
        FileSystemCapabilities,
        HttpHeader,
        HttpMcpServer,
        ImageContentBlock,
        Implementation,
        TextContentBlock,
        ToolCallProgress,
        ToolCallStart,
        UsageUpdate,
    )

    _ACP_AVAILABLE = True
    _ACP_IMPORT_ERROR: Optional[str] = None
except Exception as e:  # pragma: no cover
    _ACP_AVAILABLE = False
    _ACP_IMPORT_ERROR = str(e)


_CUT_SHORT = {
    "refusal": "the agent declined to answer this message",
    "max_tokens": "the answer was cut, the model reached its output limit",
    "max_turn_requests": "the agent used all the steps it may take for one message",
}


def acp_available() -> tuple[bool, Optional[str]]:
    return _ACP_AVAILABLE, _ACP_IMPORT_ERROR


_ASK = "ask"


def _values(option) -> set:
    choices = [c for choice in getattr(option, "options", None) or [] for c in getattr(choice, "options", [choice])]
    return {getattr(choice, "value", None) for choice in choices}


class AcpAgentBackend:
    """Base class for ACP backends. Subclasses MUST set `display_name`,
    `model_choices` and `supports_sessions` per the AgentBackend protocol,
    and implement `acp_command()`."""

    cli_label: str = "agent"

    def __init__(self, ctx: BackendContext):
        if not _ACP_AVAILABLE:
            raise RuntimeError(
                f"agent-client-protocol not importable: {_ACP_IMPORT_ERROR}"
            )
        self.check_prerequisites()
        self._main_window = ctx.main_window
        self._tools = list(ctx.tools)
        self._gated_names = {t["name"] for t in ctx.tools if t.get("gated")}
        self._tempdir = Path(ctx.tempdir)
        self._tempdir.mkdir(parents=True, exist_ok=True)
        self._confirm_cb = ctx.confirm_cb
        self._write_mode = ctx.write_mode
        self._model: Optional[str] = None
        self._resume: Optional[str] = None
        self._lock = asyncio.Lock()
        self._mcp = SciqlopToolServer(
            self._tools,
            self._gated_names,
            write_mode=lambda: self._write_mode,
            confirm_cb=self._confirm_cb,
        )
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._conn = None
        self._session_id: Optional[str] = None
        self._updates: Optional[asyncio.Queue] = None
        self._calls = ToolCalls()
        self._slash_commands: List[str] = []
        self._usage = None
        self._sign_in_methods: list = []

    # -------------------------------------------------------- subclass hooks

    def acp_command(self) -> List[str]:
        """The argv that starts the agent's ACP server on stdio."""
        raise NotImplementedError

    def check_prerequisites(self) -> None:
        """Fail fast with an actionable message when the agent is missing."""
        if shutil.which(self.acp_command()[0]) is None:
            raise RuntimeError(
                f"{self.acp_command()[0]} CLI not found on PATH — install "
                f"{self.cli_label} first."
            )

    # ------------------------------------------------------------------ ACP

    async def _ensure_connection(self):
        if self._conn is not None:
            return
        mcp_url = await self._mcp.start()
        self._mcp_servers = [
            HttpMcpServer(
                name="sciqlop",
                url=mcp_url,
                type="http",
                headers=[HttpHeader(name=name, value=value) for name, value in self._mcp.headers.items()],
            )
        ]
        self._proc = await asyncio.create_subprocess_exec(
            *self.acp_command(),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        self._conn = acp.connect_to_agent(
            AcpClientHandler(self),
            self._proc.stdin,
            self._proc.stdout,
        )
        initialized = await self._conn.initialize(
            protocol_version=acp.PROTOCOL_VERSION,
            client_capabilities=ClientCapabilities(
                fs=FileSystemCapabilities(read_text_file=False, write_text_file=False),
                terminal=False,
            ),
            client_info=Implementation(name="sciqlop", title="SciQLop", version="1.0"),
        )
        _acp_sessions.remember_capabilities(self.acp_command(), initialized)
        self._sign_in_methods = initialized.auth_methods or []

    async def _apply_model(self) -> None:
        if self._model and self._conn is not None and self._session_id is not None:
            await self._conn.set_config_option(
                session_id=self._session_id,
                config_id="model",
                value=self._model,
            )

    async def _ensure_session(self):
        if self._session_id is not None:
            return
        await self._ensure_connection()
        if self._resume:
            resp = await self._conn.resume_session(
                cwd=str(_acp_sessions.current_workspace_dir()),
                session_id=self._resume,
                mcp_servers=self._mcp_servers,
            )
            await self._make_it_ask(self._resume, resp)
            self._session_id = self._resume
            self._resume = None
        else:
            resp = await self._conn.new_session(
                cwd=str(_acp_sessions.current_workspace_dir()),
                mcp_servers=self._mcp_servers,
            )
            await self._make_it_ask(resp.session_id, resp)
            self._session_id = resp.session_id
        await self._apply_model()
        self._list_models(resp)

    def _list_models(self, opened) -> None:
        """The models of an agent that could not name them when its plugin loaded: nobody was signed in."""
        _acp_sessions.remember_signed_in(self.acp_command(), True)
        if any(value for _label, value in self.model_choices):
            return
        found = [(label, value) for label, value in _acp_sessions.option_choices(opened).get("model", []) if value]
        type(self).model_choices = [*self.model_choices, *found]

    # -------------------------------------------------------------- sign-in

    def signed_out(self) -> bool:
        return _acp_sessions.acp_signed_out(self.acp_command())

    async def sign_in(self) -> None:
        """The agent opens the browser itself and answers once the user is done there."""
        async with self._lock:
            await self._ensure_connection()
            if not self._sign_in_methods:
                raise RuntimeError(f"{self.cli_label} has no sign-in SciQLop can start.")
            method = self._sign_in_methods[0]
            try:
                await self._conn.authenticate(method.id)
                await self._ensure_session()
            except asyncio.CancelledError:
                await self._disconnect()  # the agent would go on waiting for the browser
                raise
            except acp.RequestError as error:
                raise RuntimeError(". ".join(filter(None, [str(error), method.description]))) from error

    @asynccontextmanager
    async def _noticing_signed_out(self):
        """Vibe remembers "signed out" for as long as it runs. Its process is dropped, so that a sign-in done
        elsewhere counts at the next message; the conversation is taken up again there."""
        try:
            yield
        except acp.RequestError as error:
            if error.code != _acp_sessions.SIGN_IN_NEEDED:
                raise
            _acp_sessions.remember_signed_in(self.acp_command(), False)
            conversation = self._session_id or self._resume
            await self._disconnect()
            self._resume = conversation
            raise SignInNeeded(str(error)) from error

    async def _make_it_ask(self, session_id: str, opened) -> None:
        """SciQLop answers for the user, by the mode of the chat: an agent that approves its own edits (Vibe's
        accept-edits) would write files in Read-only. For this session only: the agent's settings stay as they are."""
        switch = self._switch_to_asking(session_id, opened)
        if switch is None:
            return
        try:
            await switch()
        except Exception as error:
            raise RuntimeError(f"{self.display_name} can't be made to ask before it changes files: {error}") from error

    def _switch_to_asking(self, session_id: str, opened) -> Optional[Callable[[], Awaitable]]:
        """None for an agent that asks already, or that has no such mode (opencode: its own rules say when it asks)."""
        option = next((o for o in getattr(opened, "config_options", None) or []
                       if o.category == "mode" and _ASK in _values(o)), None)
        if option is not None:
            return None if option.current_value == _ASK else lambda: self._conn.set_config_option(
                session_id=session_id, config_id=option.id, value=_ASK)
        modes = getattr(opened, "modes", None)
        if modes is None or modes.current_mode_id == _ASK or _ASK not in {m.id for m in modes.available_modes}:
            return None
        return lambda: self._conn.set_session_mode(session_id=session_id, mode_id=_ASK)

    def _on_update(self, update) -> None:
        if isinstance(update, AvailableCommandsUpdate):
            self._slash_commands = _acp_sessions.slash_names(update)
            return
        if isinstance(update, UsageUpdate):
            self._usage = update
            return
        if isinstance(update, (ToolCallStart, ToolCallProgress)):
            self._calls.remember(update)
            if update.tool_call_id in self._calls.refused:
                return  # its step says why; what the agent makes of a refusal says less
        queue = self._updates
        if queue is not None:
            queue.put_nowait(update)

    async def usage_snapshot(self) -> Optional[UsageSnapshot]:
        """Last reported context/cost for this session (`UsageReportingBackend`).

        ACP reports usage once per turn as a session update, so this is the
        state as of the last turn — no I/O, and None until one has run.
        """
        usage = self._usage
        if usage is None:
            return None
        cost = getattr(usage, "cost", None)
        return UsageSnapshot(
            model=self._model,
            context_tokens=usage.used,
            context_max=usage.size,
            cost=(
                Cost(amount=cost.amount, unit=cost.currency)
                if cost is not None
                else None
            ),
        )

    async def _decide_permission(self, options, tool_call):
        """Answer the agent's permission prompts (see client.py for the policy)."""
        call = self._calls.complete(tool_call)
        reason = await self._reason_to_refuse(call)
        if reason is not None:
            self._show_refusal(tool_call.tool_call_id, call, reason)
        return permission_answer(options, allow=reason is None)

    async def _reason_to_refuse(self, call: ToolCall) -> Optional[str]:
        sciqlop_name = sciqlop_tool(call, {t["name"]: t for t in self._tools})
        if sciqlop_name is not None and sciqlop_name not in self._gated_names:
            return None
        if self._write_mode == AgentWriteMode.NONE:
            return "the chat is in Read-only."
        if self._write_mode == AgentWriteMode.YOLO:
            return None
        if sciqlop_name is not None:
            return None  # the tool server asks: one call, one question
        if self._confirm_cb is None:
            return "nobody could be asked."
        try:
            allowed = await self._confirm_cb(
                call.name or (f"“{call.title}”" if call.title else "a tool"), call.raw_input or {})
        except Exception:
            return "asking you failed."
        return None if allowed else "you did not allow it."

    def _show_refusal(self, call_id: str, call: ToolCall, reason: str) -> None:
        """Some agents just end their answer after a refusal: without this the user sees nothing at all."""
        self._calls.refused.add(call_id)
        if self._updates is not None:
            name, arguments = step_name(call)
            self._updates.put_nowait(ToolActivityBlock(
                tool_name=name, tool_input=arguments, tool_use_id=call_id, result=f"Refused: {reason}", failed=True))

    # ------------------------------------------------------------- protocol

    async def ask(
        self, prompt: str, image_paths: Optional[List[str]] = None
    ) -> AsyncIterator[StreamBlock]:
        async with self._lock, self._noticing_signed_out():
            await self._ensure_session()
            queue: asyncio.Queue = asyncio.Queue()
            self._updates = queue
            self._calls = ToolCalls()
            self._mcp.forget_pictures()
            prompt_task = asyncio.create_task(
                self._conn.prompt(
                    session_id=self._session_id,
                    prompt=prompt_blocks(prompt, image_paths),
                )
            )
            prompt_task.add_done_callback(lambda _t: queue.put_nowait(None))
            stream = AcpStreamTranslator(self._tempdir, self._mcp.take_picture)
            try:
                while True:
                    update = await queue.get()
                    if update is None:  # prompt response arrived; turn is over
                        break
                    for block in stream.feed(update):
                        if block is not None:
                            yield block
                for block in stream.flush():
                    if block is not None:
                        yield block
                # propagate a protocol-level failure as an exception the dock
                # renders as an error message
                stop_reason = getattr(await prompt_task, "stop_reason", None)
                if stop_reason in _CUT_SHORT:
                    raise RuntimeError(_CUT_SHORT[stop_reason])
            finally:
                self._updates = None

    async def reset(self) -> None:
        async with self._lock:
            self._session_id = None  # if the new one can't be had, the next message must not go on with this one
            if self._conn is not None:
                resp = await self._conn.new_session(
                    cwd=str(_acp_sessions.current_workspace_dir()),
                    mcp_servers=self._mcp_servers,
                )
                await self._make_it_ask(resp.session_id, resp)
                self._session_id = resp.session_id
                await self._apply_model()
            self._resume = None

    async def cancel(self) -> None:
        # session/cancel is a notification; the in-flight prompt request then
        # resolves with stopReason 'cancelled', ending ask()'s stream.
        conn = self._conn
        if conn is not None and self._session_id is not None:
            await conn.cancel(session_id=self._session_id)

    async def resume(self, session_id: str) -> None:
        async with self._lock:
            self._session_id = None
            self._resume = session_id

    async def set_model(self, model: Optional[str]) -> None:
        async with self._lock:
            self._model = model
            await self._apply_model()

    def set_write_mode(self, mode: str) -> None:
        self._write_mode = mode

    async def list_slash_commands(self) -> List[str]:
        """The live session's commands, else those the model probe's session announced: an ACP agent announces
        them only once a session exists, which is the user's first message."""
        return list(self._slash_commands or _acp_sessions.acp_probed_commands(self.acp_command()))

    def list_sessions(self) -> List[SessionEntry]:
        return _acp_sessions.acp_list_sessions(self.acp_command())

    def can_delete_sessions(self) -> bool:
        return _acp_sessions.acp_can_delete(self.acp_command())

    def delete_session(self, session_id: str) -> None:
        _acp_sessions.acp_delete_session(self.acp_command(), session_id)

    async def async_load_session(
        self, session_id: str, image_tempdir: Path
    ) -> List[ChatMessage]:
        """Non-blocking replay of a saved session; preferred by the chat dock."""
        return await _acp_sessions.async_acp_load_session_messages(
            self.acp_command(),
            session_id,
            image_tempdir,
        )

    def load_session(self, session_id: str, image_tempdir: Path) -> List[ChatMessage]:
        """Synchronous fallback for callers that are not on the async event loop."""
        return _acp_sessions.acp_load_session_messages(
            self.acp_command(),
            session_id,
            image_tempdir,
        )

    def current_session_id(self) -> Optional[str]:
        return self._session_id

    # -------------------------------------------------------------- teardown

    async def _disconnect(self) -> None:
        if self._conn is not None:
            try:
                await self._conn.close()
            except Exception:
                pass
            self._conn = None
        self._session_id = None
        if self._proc is not None:
            try:
                self._proc.kill()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=5)
            except Exception:
                pass
            self._proc = None
        await self._mcp.stop()

    async def aclose(self) -> None:
        await self._disconnect()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self._disconnect()


def prompt_blocks(prompt: str, image_paths: Optional[List[str]] = None) -> list:
    """The ACP content blocks for a chat prompt; unreadable images are skipped."""
    blocks = [TextContentBlock(type="text", text=prompt or "")]
    for path in image_paths or []:
        try:
            data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
        except OSError:
            continue
        blocks.append(ImageContentBlock(type="image", data=data, mime_type=_mime_for(path)))
    return blocks


def _mime_for(path: str) -> str:
    suffix = Path(path).suffix.lower()
    return {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
    }.get(suffix, "image/png")
