"""Session listing and transcript replay for ACP agents.

Both operations are async and need a live agent process, while the
`AgentBackend` protocol is sync and called on the GUI thread — so each spawns
a short-lived agent in a worker thread with its own event loop.

Replay translation turns the session/load update stream back into
ChatMessages, with the translator of the live answers.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional

from ...sciqlop_logging import getLogger
from ...storage import cache_dir
from ..backend import SessionEntry
from ..chat import (
    ChatMessage,
    ImageBlock,
    TextBlock,
    write_b64_image,
)
from ..chat.messages import SlashCommand, append_block
from ..workspace import current_workspace_dir
from .stream import AcpStreamTranslator

__all__ = [
    "acp_can_delete",
    "acp_config_options",
    "acp_delete_session",
    "acp_list_sessions",
    "acp_probed_commands",
    "acp_load_session_messages",
    "async_acp_load_session_messages",
    "current_workspace_dir",
    "replay_to_messages",
]

log = getLogger(__name__)


def _run_async(coro_factory, timeout: float = 20.0):
    """Run a coroutine from sync code while qasync's loop is already running.

    The coroutine runs on a worker thread, so it must not call anything marshalled to the main thread
    (`@on_main_thread`): the main thread is the one waiting here. Resolve such values before calling.
    """
    def _blocking():
        return asyncio.run(asyncio.wait_for(coro_factory(), timeout=timeout))

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(_blocking).result(timeout=timeout + 2.0)
    finally:
        # Not `with`: its exit joins the worker with no limit, so a worker stuck in a blocking call outlived
        # the timeout. simplify: such a worker thread leaks until its call returns.
        pool.shutdown(wait=False)


# Whether each agent command advertised session/delete, learned from its initialize reply: the dock asks
# synchronously, right after listing sessions has started that agent.
_DELETES_SESSIONS: dict[tuple, bool] = {}


def advertises_delete(initialize_response) -> bool:
    capabilities = getattr(initialize_response, "agent_capabilities", None)
    return getattr(getattr(capabilities, "session_capabilities", None), "delete", None) is not None


def remember_capabilities(command: List[str], initialize_response) -> None:
    _DELETES_SESSIONS[tuple(command)] = advertises_delete(initialize_response)


def acp_can_delete(command: List[str]) -> bool:
    """Whether this agent deletes sessions; False until one of its processes has been initialized."""
    return _DELETES_SESSIONS.get(tuple(command), False)


async def delete_session_on(conn, session_id: str) -> None:
    if hasattr(conn, "delete_session"):
        await conn.delete_session(session_id=session_id)
        return
    # simplify: agent-client-protocol 0.12.1 defines session/delete but has no method to send it, so this goes
    # through its private Connection; drop it once SciQLop requires a release with delete_session.
    from acp.meta import AGENT_METHODS
    from acp.schema import DeleteSessionRequest, DeleteSessionResponse
    from acp.utils import request_model_from_dict
    await request_model_from_dict(conn._conn, AGENT_METHODS["session_delete"],
                                  DeleteSessionRequest(session_id=session_id), DeleteSessionResponse)


# The slash commands each agent command announced on the model probe's session: an ACP agent announces them only
# once a session exists, and the dock wants them before the user's first message opens one.
_PROBED_COMMANDS: dict[tuple, List[str]] = {}
_COMMANDS_SEEN: dict[tuple, asyncio.Event] = {}


def slash_names(update) -> List[str]:
    return [SlashCommand("/" + c.name.lstrip("/"), c.description or "") for c in update.available_commands]


def acp_probed_commands(command: List[str]) -> List[str]:
    return list(_PROBED_COMMANDS.get(tuple(command), []))


# What ACP answers when nobody is signed in to the agent, and the agent commands that last answered it.
SIGN_IN_NEEDED = -32000
_SIGNED_OUT: set[tuple] = set()


def remember_signed_in(command: List[str], signed_in: bool) -> None:
    (_SIGNED_OUT.discard if signed_in else _SIGNED_OUT.add)(tuple(command))


def acp_signed_out(command: List[str]) -> bool:
    return tuple(command) in _SIGNED_OUT


def option_choices(opened) -> dict[str, list[tuple[str, str]]]:
    """`{config_id: [(label, value), …]}` of a session just opened."""
    listed = {
        str(getattr(option, "id", "")): [
            (str(getattr(o, "name", "") or getattr(o, "value", "")), str(getattr(o, "value", "")))
            for o in getattr(option, "options", None) or []]
        for option in getattr(opened, "config_options", None) or []}
    return {name: choices for name, choices in listed.items() if choices}


async def _wait_for_commands(command: List[str], timeout: float = 1.0) -> None:
    """opencode announces its commands just after session/new returns; an agent that announces none costs the
    timeout once, at plugin load."""
    seen = _COMMANDS_SEEN.get(tuple(command))
    if seen is None:
        return
    try:
        await asyncio.wait_for(seen.wait(), timeout)
    except asyncio.TimeoutError:
        pass


async def _spawn_agent(command: List[str]):
    """A fresh agent process with an initialized ACP connection."""
    import acp
    from acp.schema import (
        ClientCapabilities,
        FileSystemCapabilities,
        Implementation,
    )

    proc = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )

    seen = _COMMANDS_SEEN[tuple(command)] = asyncio.Event()

    class _Client:
        async def session_update(self, session_id, update, **kwargs):
            if getattr(update, "available_commands", None) is not None:
                _PROBED_COMMANDS[tuple(command)] = slash_names(update)
                seen.set()

        def on_connect(self, conn):
            pass

    conn = acp.connect_to_agent(_Client(), proc.stdin, proc.stdout)
    initialized = await conn.initialize(
        protocol_version=acp.PROTOCOL_VERSION,
        client_capabilities=ClientCapabilities(
            fs=FileSystemCapabilities(read_text_file=False, write_text_file=False),
            terminal=False,
        ),
        client_info=Implementation(name="sciqlop", title="SciQLop", version="1.0"),
    )
    remember_capabilities(command, initialized)
    return proc, conn


async def _kill(proc, conn) -> None:
    try:
        await conn.close()
    except Exception:
        pass
    try:
        proc.kill()
    except ProcessLookupError:
        pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
    except Exception:
        pass


def _parse_mtime(value: Any) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    return 0.0


def acp_list_sessions(command: List[str], cwd: Optional[Path] = None) -> List[SessionEntry]:
    """All sessions the agent reports for `cwd` (paginates to completion)."""
    work_dir = str(cwd or current_workspace_dir())

    async def _list():
        proc, conn = await _spawn_agent(command)
        try:
            entries = []
            cursor = None
            while True:
                resp = await conn.list_sessions(cwd=work_dir, cursor=cursor)
                for s in resp.sessions:
                    entries.append(SessionEntry(
                        id=s.session_id,
                        label=s.title or s.session_id,
                        mtime=_parse_mtime(s.updated_at),
                    ))
                if not resp.next_cursor:
                    return entries
                cursor = resp.next_cursor
        finally:
            await _kill(proc, conn)

    try:
        return _run_async(_list)
    except Exception:
        return []


async def _delete_probe(conn, session_id: str) -> None:
    try:
        await delete_session_on(conn, session_id)
    except Exception as error:
        log.warning("deleting the ACP probe session %s failed: %r", session_id, error)


def acp_delete_session(command: List[str], session_id: str) -> None:
    """Delete a session for good; raises when the agent refuses or fails."""
    async def _delete():
        proc, conn = await _spawn_agent(command)
        try:
            await delete_session_on(conn, session_id)
        finally:
            await _kill(proc, conn)

    _run_async(_delete)


def acp_config_options(
    command: List[str], cwd: Optional[Path] = None
) -> dict[str, list[tuple[str, str]]]:
    """`{config_id: [(label, value), …]}` for the agent's session config options.

    ACP only reports these on a live session, but the model dropdown is built at
    plugin load — so this opens a throwaway session purely to read them. The
    session also announces the agent's slash commands, kept for
    `acp_probed_commands`. Costs
    one short-lived agent process; the payoff is a model list that inherits the
    agent's own provider filtering instead of a plugin re-deriving it from
    config files that drift.

    Agents persist every session, and the dock's history lists the workspace's
    sessions. An agent that deletes sessions probes in the workspace (so it reads
    project-level config such as an opencode.json) and the session is deleted
    afterwards; any other agent (opencode 1.x) probes in a fixed scratch dir —
    one empty "New session" per SciQLop start otherwise.
    """
    workspace = cwd or current_workspace_dir()  # here, not in the worker: it is an @on_main_thread call

    async def _read():
        proc, conn = await _spawn_agent(command)
        deletes = acp_can_delete(command)
        work_dir = str(cwd or (workspace if deletes else cache_dir("acp-probe")))
        _PROBED_COMMANDS.pop(tuple(command), None)
        try:
            resp = await conn.new_session(cwd=work_dir, mcp_servers=[])
            await _wait_for_commands(command)
            if deletes:
                await _delete_probe(conn, resp.session_id)
            return option_choices(resp)
        finally:
            await _kill(proc, conn)

    try:
        choices = _run_async(_read, timeout=30.0)
    except Exception as error:
        if getattr(error, "code", None) == SIGN_IN_NEEDED:
            remember_signed_in(command, False)
        return {}
    remember_signed_in(command, True)
    return choices


async def async_acp_load_session_messages(
    command: List[str],
    session_id: str,
    image_tempdir: Path,
    cwd: Optional[Path] = None,
) -> List[ChatMessage]:
    """Replay a session's history into ChatMessages via session/load.

    This is the coroutine variant; it must run on the qasync event loop so the
    GUI stays responsive while the short-lived replay agent starts up.
    """
    import acp
    from acp.schema import (
        ClientCapabilities,
        FileSystemCapabilities,
        Implementation,
    )

    collected: list = []

    proc = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )

    class _Client:
        async def session_update(self, session_id, update, **kwargs):
            collected.append(update)

        def on_connect(self, conn):
            pass

    conn = acp.connect_to_agent(_Client(), proc.stdin, proc.stdout)
    try:
        await conn.initialize(
            protocol_version=acp.PROTOCOL_VERSION,
            client_capabilities=ClientCapabilities(
                fs=FileSystemCapabilities(read_text_file=False, write_text_file=False),
                terminal=False,
            ),
            client_info=Implementation(name="sciqlop", title="SciQLop", version="1.0"),
        )
        await conn.load_session(
            cwd=str(cwd or current_workspace_dir()),
            session_id=session_id,
            mcp_servers=[],
        )
    finally:
        await _kill(proc, conn)

    return replay_to_messages(collected, Path(image_tempdir))


def acp_load_session_messages(
    command: List[str],
    session_id: str,
    image_tempdir: Path,
    cwd: Optional[Path] = None,
) -> List[ChatMessage]:
    """Replay a session's history into ChatMessages via session/load."""
    work_dir = cwd or current_workspace_dir()  # here, not in the worker: it is an @on_main_thread call
    try:
        return _run_async(
            lambda: async_acp_load_session_messages(
                command, session_id, image_tempdir, work_dir
            )
        )
    except Exception:
        return []


def replay_to_messages(updates: list, image_tempdir: Path) -> List[ChatMessage]:
    """Turn a session/load update stream into ChatMessages: the agent's part as it was shown live."""
    from acp.schema import UserMessageChunk
    messages: List[ChatMessage] = []
    stream = AcpStreamTranslator(image_tempdir)

    def message_of(role: str) -> ChatMessage:
        if not messages or messages[-1].role != role:
            messages.append(ChatMessage(role=role, blocks=[], done=True))
        return messages[-1]

    for update in updates:
        is_user = isinstance(update, UserMessageChunk)
        for block in _user_blocks(update, image_tempdir) if is_user else stream.feed(update):
            if block is not None:
                append_block(message_of("user" if is_user else "assistant"), block)
    return [m for m in messages if m.blocks]


def _user_blocks(update, image_tempdir: Path) -> list:
    text = getattr(update.content, "text", "")
    if text:
        return [TextBlock(text=text)]
    data = getattr(update.content, "data", None)
    path = data and write_b64_image(
        data, getattr(update.content, "mime_type", None) or "image/png", image_tempdir, prefix="replay")
    return [ImageBlock(path=path)] if path else []
