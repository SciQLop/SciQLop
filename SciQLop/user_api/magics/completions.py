"""Shared completion and parsing helpers for all SciQLop cell/line magics."""
import shlex
from datetime import datetime, timezone


def _normalize_product_path(path: str) -> str:
    """Normalize a product path: strip root// prefix, convert // separators to /."""
    if path.startswith("root//"):
        path = path[6:]
    return path.replace("//", "/")


def _parse_time(value: str) -> float:
    """Parse a time argument as either a float timestamp or an ISO 8601 string.

    Naive ISO strings are assumed UTC. Tz-aware strings are converted to UTC.
    """
    try:
        return float(value)
    except ValueError:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).timestamp()


def _complete_products(prefix: str, max_results: int = 20) -> list[str]:
    """Fuzzy-match product paths using ProductsFlatFilterModel.

    Dispatches to the Qt main thread since it creates Qt objects and pumps events.
    """
    from SciQLop.user_api.threading import invoke_on_main_thread

    def _do_complete():
        from SciQLopPlots import ProductsModel, ProductsFlatFilterModel
        from SciQLop.components.products.search import matching_paths

        flat = ProductsFlatFilterModel(ProductsModel.instance())
        return [_normalize_product_path("//".join(path)) for path in matching_paths(flat, prefix, max_results)]

    return invoke_on_main_thread(_do_complete)


def _complete_panels() -> list[str]:
    """Return panel names, most recent first."""
    from SciQLop.user_api.threading import invoke_on_main_thread

    def _do_complete():
        from SciQLop.user_api.gui import get_main_window
        mw = get_main_window()
        if mw is None:
            return []
        return list(reversed(mw.plot_panels()))

    return invoke_on_main_thread(_do_complete)


# --- Matcher API v2 completers (work across JupyterLab + QtConsole) ---

def _quote_if_needed(value: str) -> str:
    """Quote a completion value if it contains characters that would break shlex parsing."""
    if " " in value or '"' in value or "'" in value:
        return shlex.quote(value)
    return value


def _shlex_split_partial(line: str) -> list[str]:
    """shlex.split that tolerates incomplete quoting (mid-typing)."""
    try:
        return shlex.split(line)
    except ValueError:
        # Unclosed quote — close it so shlex can parse what we have
        return shlex.split(line + '"')


def _v2(func):
    """Mark a function as a Matcher API v2 completer (receives CompletionContext)."""
    func.matcher_api_version = 2
    return func


_VP_FLAGS = ["--path", "--debug", "--start", "--stop"]


def _make_result(matches, suppress=True):
    """Build a SimpleMatcherResult dict from a list of strings."""
    from IPython.core.completer import SimpleCompletion
    return {
        "completions": [SimpleCompletion(text=_quote_if_needed(m)) for m in matches],
        "suppress": suppress if matches else False,
        "ordered": True,
    }


@_v2
def _match_plot(context):
    """Matcher for %plot: product (1st arg), panel (2nd arg)."""
    line = context.line_with_cursor
    if not line.lstrip().startswith("%plot "):
        return _make_result([])
    parts = _shlex_split_partial(line)
    token = context.token
    if len(parts) <= 2:
        return _make_result(_complete_products(token))
    token_lower = token.lower()
    return _make_result([p for p in _complete_panels() if p.lower().startswith(token_lower)])


@_v2
def _match_timerange(context):
    """Matcher for %timerange: panel name on 1st arg or 4th token."""
    line = context.line_with_cursor
    if not line.lstrip().startswith("%timerange"):
        return _make_result([])
    parts = _shlex_split_partial(line)
    token = context.token
    if len(parts) <= 2 or len(parts) == 4:
        token_lower = token.lower()
        return _make_result([p for p in _complete_panels() if p.lower().startswith(token_lower)])
    return _make_result([])


@_v2
def _match_vp(context):
    """Matcher for %%vp: --path -> product, -- -> flags."""
    line = context.line_with_cursor
    if not line.lstrip().startswith("%%vp"):
        return _make_result([])
    parts = _shlex_split_partial(line)
    token = context.token
    prev = parts[-2] if len(parts) >= 2 else ""
    if prev == "--path":
        return _make_result(_complete_products(token))
    if token.startswith("-"):
        return _make_result([f for f in _VP_FLAGS if f.startswith(token)])
    return _make_result([])


def _complete_examples(prefix: str) -> list[str]:
    """Return example names matching *prefix*."""
    from SciQLop.user_api.magics.workspace_magic import _list_examples
    prefix_lower = prefix.lower()
    return [ex.name for ex in _list_examples() if ex.name.lower().startswith(prefix_lower)]


@_v2
def _match_workspace(context):
    """Matcher for %workspace: subcommand names and subcommand arguments."""
    line = context.line_with_cursor
    if not line.lstrip().startswith("%workspace "):
        return _make_result([])
    parts = _shlex_split_partial(line)
    token = context.token
    from SciQLop.user_api.magics.workspace_magic import SUBCOMMANDS

    # Determine if we're past the subcommand (cursor after "subcmd ")
    has_subcmd = len(parts) >= 2 and parts[1] in SUBCOMMANDS
    past_subcmd = has_subcmd and (len(parts) > 2 or (len(parts) == 2 and line.rstrip() != line))

    if not past_subcmd:
        token_lower = token.lower()
        return _make_result([s for s in SUBCOMMANDS if s.startswith(token_lower)])

    subcmd = parts[1]
    if subcmd == "add-example":
        return _make_result(_complete_examples(token))

    return _make_result([])


def _complete_job_ids(prefix: str) -> list[str]:
    """Return known job ids matching *prefix*."""
    from SciQLop.user_api.jobs import list_jobs
    prefix_lower = prefix.lower()
    return [j["id"] for j in list_jobs() if j["id"].lower().startswith(prefix_lower)]


@_v2
def _match_job(context):
    """Matcher for %job: subcommand names on the first token, job ids for status/cancel."""
    line = context.line_with_cursor
    if not line.lstrip().startswith("%job "):
        return _make_result([])
    parts = _shlex_split_partial(line)
    token = context.token
    from SciQLop.user_api.magics.job_magic import SUBCOMMANDS

    has_subcmd = len(parts) >= 2 and parts[1] in SUBCOMMANDS
    past_subcmd = has_subcmd and (len(parts) > 2 or (len(parts) == 2 and line.rstrip() != line))

    if not past_subcmd:
        token_lower = token.lower()
        return _make_result([s for s in SUBCOMMANDS if s.startswith(token_lower)])

    subcmd = parts[1]
    if subcmd in ("status", "cancel"):
        return _make_result(_complete_job_ids(token))

    return _make_result([])
