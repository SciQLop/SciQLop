"""Agent backend protocol — contract a chat-capable plugin implements."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import (
    Any,
    AsyncIterator,
    Awaitable,
    Callable,
    List,
    Optional,
    Protocol,
    Sequence,
    Tuple,
    runtime_checkable,
)

from .chat import ChatMessage, ImageBlock, TextBlock, ThinkingBlock, ToolActivityBlock

StreamBlock = TextBlock | ThinkingBlock | ImageBlock | ToolActivityBlock


class ConfirmCallback(Protocol):
    """Asks the user whether a tool may run. ``sciqlop_tool=True`` says that SciQLop itself runs it, so that its name
    is certain: only such a tool can be allowed for the whole conversation. Pass the name the agent's program gives;
    a title written by the model goes in quotes."""

    def __call__(self, tool_name: str, tool_input: dict, *, sciqlop_tool: bool = False) -> Awaitable[bool]:
        ...


# questions: list of {question, header, options:[{label, description}], multiSelect}
# returns: {question_text: chosen_label | [chosen_labels]}
AskQuestionCallback = Callable[[list], Awaitable[dict]]


@dataclass
class BackendContext:
    main_window: Any
    tools: List[dict]
    tempdir: Path
    confirm_cb: ConfirmCallback
    write_mode: str = "confirm"
    ask_question_cb: Optional[AskQuestionCallback] = None
    # The workspace `AGENTS.md` — SciQLop's operating guidance plus whatever the
    # user added for this workspace. Backends that spawn a CLI in the workspace
    # dir (claude, kimi, opencode) already read the file themselves and should
    # ignore this; backends talking to a plain HTTP API (albert, copilot) must
    # send it as their system prompt, or the user's rules never reach them.
    guidance: str = ""

    @property
    def allow_writes(self) -> bool:
        """Backward compatibility for plugins that predate the three-state
        write mode. New code should use :attr:`write_mode`."""
        from .settings import AgentWriteMode
        return self.write_mode not in (AgentWriteMode.NONE, AgentWriteMode.NONE.value)


@dataclass
class SessionEntry:
    id: str
    label: str
    mtime: float


@dataclass(frozen=True)
class TokenCounts:
    """Token usage for a session. All fields optional — backends differ."""
    input: Optional[int] = None
    output: Optional[int] = None
    cache_read: Optional[int] = None
    cache_write: Optional[int] = None
    reasoning: Optional[int] = None

    @property
    def total(self) -> Optional[int]:
        # cache_read/cache_write are excluded on purpose: providers disagree on
        # whether cached tokens are already inside input_tokens, so summing them
        # would double-count on some backends.
        known = [v for v in (self.input, self.output) if v is not None]
        return sum(known) if known else None


@dataclass(frozen=True)
class Cost:
    """Session cost. `unit` is "USD" for real currency, or a backend-specific
    unit such as "credits" (Copilot bills in nano-AIU, not currency)."""
    amount: float
    unit: str = "USD"
    estimated: bool = False  # what it would have cost at API prices, billed to nobody (a subscription)


@dataclass(frozen=True)
class Quota:
    """One allowance window — a Claude rate-limit window, Copilot premium
    requests, an Albert budget.

    `percent_remaining` is the canonical figure because Copilot reports it
    natively; displays that want consumption use `percent_used`.
    """
    label: str
    percent_remaining: Optional[float] = None
    remaining: Optional[float] = None
    entitlement: Optional[float] = None
    unlimited: bool = False
    resets_at: Optional[float] = None      # unix epoch seconds

    @property
    def percent_used(self) -> Optional[float]:
        if self.percent_remaining is None:
            return None
        return 100.0 - self.percent_remaining


@dataclass(frozen=True)
class CarbonFootprint:
    """Environmental impact of a request. Albert (OpenGateLLM) only."""
    kwh: Optional[float] = None
    kg_co2eq: Optional[float] = None


@dataclass(frozen=True)
class ContextCategory:
    """One row of a context-window breakdown (system prompt, MCP tools, …)."""
    name: str
    tokens: int


@dataclass(frozen=True)
class UsageSnapshot:
    """What a backend knows about the live session, as of now.

    Every field is optional and independently rendered: a backend that reports
    only tokens still produces a useful strip.
    """
    model: Optional[str] = None
    tokens: Optional[TokenCounts] = None
    cost: Optional[Cost] = None
    context_tokens: Optional[int] = None
    context_max: Optional[int] = None
    context_categories: Tuple[ContextCategory, ...] = ()
    # a tuple, not one entry: Claude reports a 5-hour AND a weekly window, and
    # Copilot reports chat/completions/premium-interactions separately.
    quotas: Tuple[Quota, ...] = ()
    carbon: Optional[CarbonFootprint] = None
    num_turns: Optional[int] = None
    duration_api_ms: Optional[int] = None
    session_id: Optional[str] = None

    @property
    def context_percent(self) -> Optional[float]:
        if not self.context_max or self.context_tokens is None:
            return None
        return 100.0 * self.context_tokens / self.context_max


@runtime_checkable
class UsageReportingBackend(Protocol):
    """OPTIONAL companion to `AgentBackend` — implement any subset.

    Never fold these into `AgentBackend`: that protocol describes the *required*
    contract, and backends without usage reporting are still perfectly valid.
    The dock probes each member with `getattr`.
    """

    async def usage_snapshot(self) -> Optional[UsageSnapshot]:
        """Current session usage. May do I/O. Returns None when unavailable."""
        ...

    def effort_values(self) -> Tuple[str, ...]:
        """Effort levels accepted for the CURRENTLY selected model.

        Empty tuple means the backend cannot vary effort. Lives here rather than
        in core because the valid set is a join of two things only the backend
        knows: what its SDK accepts on the wire, and what the model supports.
        """
        ...

    async def set_effort(self, effort: Optional[str]) -> None:
        """Select an effort level. None restores the backend default."""
        ...


@runtime_checkable
class SessionArchivingBackend(Protocol):
    """OPTIONAL companion to `AgentBackend` — implement any subset.

    Agent CLIs prune their own transcripts (Claude Code deletes anything
    untouched for `cleanupPeriodDays`, 30 by default), which would take with it
    sessions the user deliberately named or filed away. A backend implementing
    this keeps those beyond its CLI's retention; the dock probes with `getattr`.
    """

    def archive_sessions(self, session_ids: Sequence[str]) -> None:
        """Preserve these sessions indefinitely. Idempotent, called on refresh.

        Additive: a session dropped from later calls keeps its copy, since
        un-naming a session is not a request to destroy its transcript.
        """
        ...

    def delete_session(self, session_id: str) -> None:
        """Erase a session for good — live transcript and archived copy."""
        ...

    def current_session_id(self) -> Optional[str]:
        """The session the backend is writing to right now, if it knows.

        A session started from the dock has no resume id, so this is the only
        way to tell which entry is live — the one to select in the list and the
        one that must never be deleted under the user.
        """
        ...


@runtime_checkable
class ClosableBackend(Protocol):
    """OPTIONAL companion to `AgentBackend`; the dock probes with `getattr`."""

    async def aclose(self) -> None:
        """Release processes and servers. Called once, on the event loop, when the dock drops the backend
        (New conversation after a tool or skill change, a replaced or withdrawn backend). Errors are logged."""
        ...


class SignInNeeded(RuntimeError):
    """Raised by `ask` when nobody is signed in to the agent: the chat offers `SigningInBackend.sign_in`."""


class ProgramUpdate(Protocol):
    program: str
    installed: str
    latest: str


@runtime_checkable
class UpdatingBackend(Protocol):
    """OPTIONAL companion to `AgentBackend`, for an agent that runs a program of its own; the dock probes with
    `getattr`, once a day."""

    async def available_update(self) -> Optional[ProgramUpdate]:
        """A newer version of the program, or None, also when it cannot tell."""
        ...

    async def install_update(self) -> None:
        """Returns once installed, with `model_choices` up to date; raises with what to tell the user. Every open
        conversation uses the new version from its next message."""
        ...


@runtime_checkable
class SigningInBackend(Protocol):
    """OPTIONAL companion to `AgentBackend`; the dock probes with `getattr`."""

    def signed_out(self) -> bool:
        """Whether the agent is known to need a sign-in, from what it said last. No I/O."""
        ...

    async def sign_in(self) -> None:
        """Returns once signed in, with `model_choices` up to date. Raises with what to tell the user;
        cancelled when the user gives up."""
        ...


@runtime_checkable
class AgentBackend(Protocol):
    display_name: str
    model_choices: List[Tuple[str, Optional[str]]]
    supports_sessions: bool

    def ask(
        self, prompt: str, image_paths: Optional[List[str]] = None
    ) -> AsyncIterator[StreamBlock]:
        ...

    async def reset(self) -> None:
        ...

    async def cancel(self) -> None:
        ...

    async def resume(self, session_id: str) -> None:
        ...

    async def set_model(self, model: Optional[str]) -> None:
        ...

    def set_write_mode(self, mode: str) -> None:
        ...

    async def list_slash_commands(self) -> List[str]:
        ...

    def list_sessions(self) -> List[SessionEntry]:
        ...

    def load_session(self, session_id: str, image_tempdir: Path) -> List[ChatMessage]:
        """Replay a saved session's transcript into ChatMessages.

        This method is part of the required sync protocol, but it may block for
        seconds while spawning an agent process. Backends that can load without
        blocking the GUI thread should also implement ``async_load_session``
        with the same signature; the chat dock prefers that coroutine when
        available and falls back to running this method in a worker thread.
        """
        ...
