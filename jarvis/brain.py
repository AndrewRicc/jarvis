"""Link to Claude Code. Every tool goes through guard.check before it runs."""
import asyncio
import os
import platform
import re
import subprocess
from pathlib import Path

from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, HookMatcher,
                              ResultMessage, TextBlock, ToolUseBlock, create_sdk_mcp_server, tool)

from . import i18n, traces
from .guard import check, connector, slug
from .system import WINDOWS, claude_env, open_path

PROMPT = Path(__file__).with_name("prompt.md")


@tool("open", "Opens a file, folder, web address or program (full path or name).",
      {"target": str})
async def open_target(args):
    try:
        open_path(args["target"])
    except (OSError, subprocess.SubprocessError) as e:
        return {"content": [{"type": "text", "text": f"Could not open it: {e}"}], "is_error": True}
    return {"content": [{"type": "text", "text": "Opened."}]}


def friendly(error: str) -> str:
    low = error.lower()
    if "claude code not found" in low or "not logged" in low or "/login" in low or "auth" in low or "api key" in low:
        return i18n.t("err_login")
    if "limit" in low:
        return i18n.t("err_limit")
    if "connect" in low or "network" in low or "fetch failed" in low:
        return i18n.t("err_network")
    return i18n.t("err_generic", error=error[:200])


def system_prompt() -> str:
    apps = (r"To find an installed program, look for its `.lnk` shortcut in the Start menu "
            r"(`C:\ProgramData\Microsoft\Windows\Start Menu\Programs` and `%APPDATA%\Microsoft\Windows\Start Menu\Programs`)."
            if WINDOWS else "Installed programs are in `/Applications` on macOS and listed by `.desktop` files on Linux.")
    name = {"Darwin": "macOS"}.get(platform.system(), platform.system())
    return (PROMPT.read_text("utf-8").replace("{os}", name).replace("{apps}", apps)
            .replace("{language}", i18n.t("english_name")).replace("{sir}", i18n.t("sir")))


MODEL_NAME = re.compile(r"default|fable|opus|sonnet|haiku|claude-[a-z0-9.\-]+(\[1m\])?")


class Plan:
    """Actions approved together: valid only exactly as shown, and only for this request."""
    KEYS = {"Write": "file_path", "Edit": "file_path", "Bash": "command", "PowerShell": "command"}

    def __init__(self, confirm):
        self.confirm = confirm  # confirm(details, summary)
        self.approved = set()

    def key(self, tool, args):
        value = str(args.get(self.KEYS.get(tool, ""), ""))
        if self.KEYS.get(tool) == "file_path" and value:
            value = os.path.normcase(os.path.abspath(value))
        return (tool, value) if value else None

    async def propose(self, actions, summary: str = "") -> bool:
        calls = [(a["tool"], {self.KEYS[a["tool"]]: a["argument"]}) for a in actions]
        if not 0 < len(calls) <= 8:  # more than that cannot be read before saying yes
            raise ValueError("A plan must have 1 to 8 actions.")
        # the question is built from the real arguments, not the model's summary
        lines = [d for d in (check(t, a) for t, a in calls) if d]
        ok = not lines or await self.confirm("\n".join(lines), one_line(summary)) is True
        if ok:
            self.approved.update(k for k in (self.key(t, a) for t, a in calls) if k)
        return ok

    def allows(self, tool, args) -> bool:
        key = self.key(tool, args)
        if key not in self.approved:
            return False
        if self.KEYS[tool] == "command":  # an approved command runs once
            self.approved.discard(key)
        return True


PLAN_SCHEMA = {"type": "object", "required": ["summary", "actions"], "properties": {
    "summary": {"type": "string", "description": "one short plain sentence, in the user's language: what you are about to do and why"},
    "actions": {"type": "array", "items": {"type": "object", "required": ["tool", "argument"], "properties": {
        "tool": {"type": "string", "enum": list(Plan.KEYS)},
        "argument": {"type": "string", "description": "full file path, or exact command"}}}}}}


def one_line(text) -> str:
    """The model's own words: kept to one short line, so they cannot pose as further actions."""
    return " ".join(str(text or "").split())[:200]


def make_hook(confirm, plan=None, permissions=lambda: (set(), set()), screen=lambda tool, call: False, connected=lambda: False):
    """permissions() -> (servers of the connectors switched on, tools that may run unasked), read at every call."""
    async def hook(data, tool_use_id, context):
        reason = "The user did not give consent."
        try:
            tool = data["tool_name"]
            enabled, free = permissions()
            server = connector(tool)
            if server == "deskdive":  # mouse, keyboard and screen: only inside an approved task
                ok, reason = screen(tool, tool_use_id), "Call computer_task first and wait for the user's consent."
            elif server and server not in enabled:
                ok, reason = False, "This connector is switched off in Jarvis's settings."
            else:
                question = check(tool, data["tool_input"], free, bool(enabled) or connected())
                ok = (question is None or (plan is not None and plan.allows(tool, data["tool_input"]))
                      or await confirm(question, one_line(data["tool_input"].get("description"))) is True)
        except Exception:  # when in doubt, do not run
            ok = False
        out = {"hookEventName": "PreToolUse", "permissionDecision": "allow" if ok else "deny"}
        if not ok:
            out["permissionDecisionReason"] = reason
        return {"hookSpecificOutput": out}
    return hook


class Brain:
    def __init__(self, confirm, on_event, api_key=lambda: None, cli=lambda: None, model=lambda: "",
                 chosen=lambda: ([], []), computer=lambda: None):
        self.computer = computer  # path of DeskDive if computer control is on, else None
        self.granted = False  # the user approved computer control for this request
        self.asking = 0  # consent questions on screen
        self.acting = set()  # desktop actions in flight
        self.chosen = chosen  # (connectors switched on, those that may be read without asking)
        self.known, self.readonly = set(), set()  # connector names and their read-only tools, once listed
        self.session = None
        self.stopped = False
        self.stale = False  # the options changed: reconnect, keeping the conversation
        self.api_key = api_key
        self.model = model
        self.cli = cli
        self.confirm = confirm = self.counted(confirm)
        self.on_event = on_event
        self.client = None
        self.plan = Plan(confirm)

        @tool("plan", "Asks for consent to one or more actions, before running them.", PLAN_SCHEMA)
        async def plan_tool(args):
            try:
                ok = await self.plan.propose(args["actions"], args.get("summary", ""))
            except (KeyError, TypeError, ValueError) as e:
                return {"content": [{"type": "text", "text": f"Invalid plan: {e}"}], "is_error": True}
            text = "Approved: run exactly these actions." if ok else "Denied: do not run any of these actions."
            return {"content": [{"type": "text", "text": text}]}

        self.plan_tool = plan_tool

        @tool("set_model", "Switch the Claude model of this conversation. Only when the user explicitly asks for it. "
              "model: default, an alias (fable, opus, sonnet, haiku) for the latest, or a full id such as "
              "claude-sonnet-5-6 for a given version.", {"model": str})
        async def model_tool(args):
            name = str(args.get("model", "")).strip().lower()
            if not MODEL_NAME.fullmatch(name):
                return {"content": [{"type": "text", "text": f"Unknown model: {name}"}], "is_error": True}
            try:
                await self.client.set_model(None if name == "default" else name)
            except Exception as e:
                return {"content": [{"type": "text", "text": f"Could not switch: {e}"}], "is_error": True}
            return {"content": [{"type": "text", "text": f"Model switched to {name}."}]}

        self.model_tool = model_tool

        @tool("computer_task", "Asks the user's consent to control mouse, keyboard and screen for the current request. "
              "Call it before any deskdive tool. summary: one plain sentence, in the user's language, saying everything "
              "you are about to do on the computer.", {"summary": str})
        async def computer_tool(args):
            summary = one_line(args.get("summary"))
            if not self.computer() or not summary:
                text = "Computer control is switched off in Jarvis's settings." if summary else "A summary is needed."
                return {"content": [{"type": "text", "text": text}], "is_error": True}
            self.granted = await self.confirm(i18n.t("g_computer"), summary) is True
            if self.granted:
                self.on_event("computer", "on")
            return {"content": [{"type": "text", "text": "Approved for this request." if self.granted else "Denied."}]}

        self.computer_tool = computer_tool

    def counted(self, confirm):
        async def ask(question, summary=""):
            self.asking += 1
            try:
                return await confirm(question, summary)
            finally:
                self.asking -= 1
        return ask

    def screen(self, tool: str, call) -> bool:
        if not self.computer():
            return False
        if tool.endswith(("__session_stop", "__session_status")):
            return True
        # never while a question is on screen: the model must not be able to press "yes" itself
        if not self.granted or self.asking:
            return False
        self.acting.add(call)
        return True

    async def acted(self, data, call, context):
        self.acting.discard(call)
        return {}

    def permissions(self) -> tuple[set, set]:
        on, read = self.chosen()
        enabled = {slug(n) for n in on}
        prefixes = tuple(f"mcp__{slug(n)}__" for n in read if n in on)
        return enabled, {t for t in self.readonly if t.startswith(prefixes)}

    async def _status(self, client) -> list[dict]:
        """The claude.ai connectors of the account, waiting for them to finish loading."""
        for attempt in range(12):
            servers = (await client.get_mcp_status())["mcpServers"]
            if not any(s["status"] == "pending" for s in servers) and (servers or attempt > 4):
                break
            await asyncio.sleep(1)
        found = [s for s in servers if s.get("scope") == "claudeai"]
        for s in found:
            self.known.add(s["name"])
            self.readonly |= {f"mcp__{slug(s['name'])}__{slug(t['name'])}" for t in s.get("tools", [])
                              if (t.get("annotations") or {}).get("readOnly") is True}
        return found

    async def connectors(self) -> list[tuple[str, str]]:
        """(name, status) of each connector. Does not touch the conversation."""
        async with ClaudeSDKClient(self.options(listing=True)) as client:
            return [(s["name"], s["status"]) for s in await self._status(client)]

    def options(self, listing: bool = False) -> ClaudeAgentOptions:
        key = self.api_key()
        on = self.chosen()[0]
        return ClaudeAgentOptions(
            system_prompt={"type": "preset", "preset": "claude_code", "append": system_prompt()},
            setting_sources=[],  # no personal settings, plugins or CLAUDE.md
            # account connectors only if the user switched some on; the hook refuses the others
            # shortcut: MCP servers of the user's own Claude Code are then loaded too (and refused)
            strict_mcp_config=not (on or listing),
            disallowed_tools=[f"mcp__{slug(n)}" for n in self.known if n not in on],
            resume=None if listing else self.session,
            session_id=None if self.session and not listing else traces.new_session(),
            mcp_servers=self.servers(),
            hooks={"PreToolUse": [HookMatcher(hooks=[make_hook(self.confirm, self.plan, self.permissions, self.screen,
                                                              lambda: bool(self.computer()))], timeout=90)],
                   "PostToolUse": [HookMatcher(hooks=[self.acted])],
                   "PostToolUseFailure": [HookMatcher(hooks=[self.acted])]},
            env={**claude_env(), "ENABLE_TOOL_SEARCH": "false", **({"ANTHROPIC_API_KEY": key} if key else {})},  # no tool search: open and plan are there at once
            cwd=str(Path.home()),
            cli_path=self.cli() or None,
            model=self.model() or None,
        )

    def servers(self) -> dict:
        found = {"jarvis": create_sdk_mcp_server("jarvis", tools=[open_target, self.plan_tool, self.model_tool, self.computer_tool])}
        exe = self.computer()
        if exe:
            traces.before_deskdive()
            # it has model providers of its own: give it no key of ours
            found["deskdive"] = {"type": "stdio", "command": str(exe), "args": ["mcp"], "env": {"ANTHROPIC_API_KEY": ""}}
        return found

    async def models(self) -> list[tuple[str, str]]:
        """(id, label) of the models this Claude Code and account offer. Does not touch the conversation."""
        async with ClaudeSDKClient(self.options()) as client:
            info = await client.get_server_info()
        return [(m["value"], m.get("displayName") or m["value"]) for m in (info or {}).get("models", [])]

    async def try_model(self, name: str):
        """Raise if the account cannot use this model."""
        async with ClaudeSDKClient(self.options()) as client:
            await client.set_model(name)

    async def ask(self, text: str) -> str:
        try:
            if self.stale:
                await self.disconnect()
                self.stale = False
            if self.client is None:
                client = ClaudeSDKClient(self.options())
                await client.connect()
                self.client = client
                if self.chosen()[0]:
                    await self._status(client)  # which of their tools only read
            self.plan.approved.clear()
            self.granted, self.stopped = False, False
            self.acting.clear()
            await self.client.query(text)
            parts = []
            async for msg in self.client.receive_response():
                if isinstance(msg, AssistantMessage):
                    for block in msg.content:
                        if isinstance(block, TextBlock):
                            parts.append(block.text)
                        elif isinstance(block, ToolUseBlock):
                            self.on_event("tool", block.name)
                elif isinstance(msg, ResultMessage):
                    self.session = msg.session_id
                    if msg.is_error:
                        return friendly(msg.result or " ".join(parts) or msg.subtype)
            return "\n".join(parts).strip()
        except Exception as e:
            await self.reset()
            return friendly(str(e))
        finally:
            self.granted = False
            self.acting.clear()
            if self.stopped:  # closing the client also ends DeskDive and whatever it was still doing
                self.stopped = False
                await self.disconnect()

    async def interrupt(self):
        self.stopped = self.granted
        self.granted = False
        if self.client:
            await self.client.interrupt()

    async def reset(self):
        self.session = None
        await self.disconnect()

    async def disconnect(self):
        client, self.client = self.client, None
        if client:
            try:
                await client.disconnect()
            except Exception:
                pass  # this client is abandoned anyway
