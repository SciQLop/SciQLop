"""A minimal ACP agent over stdio (newline-delimited JSON-RPC), for tests that need the real client SDK on the wire.

Usage: python acp_fake_agent.py STATE_FILE [--deletes] [--commands]
STATE_FILE holds {"sessions": [{"sessionId", "cwd"}...], "created": [cwd...]} so that separate spawns see the same
sessions, and a test can see where deleted sessions were opened.
--deletes advertises sessionCapabilities.delete and serves session/delete.
--signs-in refuses sessions until `authenticate`, or until STATE_FILE says "signed_in" when the process first looks:
like Vibe, it remembers what it saw for as long as it runs. Its sessions offer two models.
--sign-in-fails, --sign-in-hangs: what `authenticate` does instead.
--commands sends an available_commands_update right after answering session/new, as opencode does.
"""
import json
import sys
from pathlib import Path

state_file = Path(sys.argv[1])
deletes = "--deletes" in sys.argv[2:]
commands = "--commands" in sys.argv[2:]
signs_in = "--signs-in" in sys.argv[2:]
signed_in = None
MODELS = [{"id": "model", "name": "Model", "category": "model", "type": "select", "currentValue": "big",
           "options": [{"value": "big", "name": "Big"}, {"value": "small", "name": "Small"}]}]


class Refused(Exception):
    pass


def _load() -> dict:
    return json.loads(state_file.read_text()) if state_file.exists() else {"sessions": []}


def _save(state: dict) -> None:
    state_file.write_text(json.dumps(state))


def _initialize(_params):
    capabilities = {"sessionCapabilities": {"list": {}, **({"delete": {}} if deletes else {})}}
    methods = [{"id": "browser", "name": "Sign in to Fake", "description": "Or run `fake login`"}] if signs_in else []
    return {"protocolVersion": 1, "agentCapabilities": capabilities, "authMethods": methods}


def _authenticate(_params):
    global signed_in
    if "--sign-in-fails" in sys.argv:
        raise Refused(-32603, "the page timed out")
    if "--sign-in-hangs" in sys.argv:
        _save(dict(_load(), waiting=True))
        sys.stdin.read()
    signed_in = True
    _save(dict(_load(), signed_in=True))
    return {}


def _check_signed_in():
    global signed_in
    if signed_in is None:
        signed_in = _load().get("signed_in", False)
    if signs_in and not signed_in:
        raise Refused(-32000, "Sign in to Fake to continue.")


def _prompt(params):
    _check_signed_in()
    _send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": params["sessionId"], "update": {
        "sessionUpdate": "agent_message_chunk",
        "content": {"type": "text", "text": "answer to " + params["prompt"][0]["text"]}}}})
    return {"stopReason": "end_turn"}


def _new_session(params):
    _check_signed_in()
    state = _load()
    session_id = f"s{len(state['sessions']) + 1}"
    state["sessions"].append({"sessionId": session_id, "cwd": params["cwd"]})
    state.setdefault("created", []).append(params["cwd"])
    _save(state)
    return {"sessionId": session_id, **({"configOptions": MODELS} if signs_in else {})}


def _list_sessions(params):
    return {"sessions": [dict(s, title=s["sessionId"]) for s in _load()["sessions"] if s["cwd"] == params["cwd"]]}


def _delete_session(params):
    state = _load()
    state["sessions"] = [s for s in state["sessions"] if s["sessionId"] != params["sessionId"]]
    _save(state)
    return {}


_METHODS = {"initialize": _initialize, "session/new": _new_session, "session/list": _list_sessions,
            "session/prompt": _prompt, "authenticate": _authenticate}
if deletes:
    _METHODS["session/delete"] = _delete_session


def _reply(message: dict) -> dict:
    handler = _METHODS.get(message["method"])
    if handler is None:
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "Method not found"}}
    try:
        return {"jsonrpc": "2.0", "id": message["id"], "result": handler(message.get("params") or {})}
    except Refused as refusal:
        code, text = refusal.args
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": code, "message": text}}


def _commands_update(session_id: str) -> dict:
    update = {"sessionUpdate": "available_commands_update",
              "availableCommands": [{"name": "review", "description": "Review"},
                                    {"name": "sciqlop-catalogs", "description": "A skill"}]}
    return {"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": session_id, "update": update}}


def _send(message: dict) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


for line in sys.stdin:
    message = json.loads(line)
    if "id" in message and "method" in message:
        reply = _reply(message)
        _send(reply)
        if commands and message["method"] == "session/new":
            _send(_commands_update(reply["result"]["sessionId"]))
