"""Link to Claude Code. Every tool goes through guard.check before it runs."""
import os
import platform
import re
import subprocess
from pathlib import Path

from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, HookMatcher,
                              ResultMessage, TextBlock, ToolUseBlock, create_sdk_mcp_server, tool)

from . import i18n
from .guard import check
from .system import WINDOWS, open_path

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
        self.confirm = confirm
        self.approved = set()

    def key(self, tool, args):
        value = str(args.get(self.KEYS.get(tool, ""), ""))
        if self.KEYS.get(tool) == "file_path" and value:
            value = os.path.normcase(os.path.abspath(value))
        return (tool, value) if value else None

    async def propose(self, actions) -> bool:
        calls = [(a["tool"], {self.KEYS[a["tool"]]: a["argument"]}) for a in actions]
        if not 0 < len(calls) <= 8:  # more than that cannot be read before saying yes
            raise ValueError("A plan must have 1 to 8 actions.")
        # the question is built from the real arguments, not the model's summary
        lines = [d for d in (check(t, a) for t, a in calls) if d]
        ok = not lines or await self.confirm("\n".join(lines)) is True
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


PLAN_SCHEMA = {"type": "object", "required": ["actions"], "properties": {"actions": {"type": "array", "items": {
    "type": "object", "required": ["tool", "argument"], "properties": {
        "tool": {"type": "string", "enum": list(Plan.KEYS)},
        "argument": {"type": "string", "description": "full file path, or exact command"}}}}}}


def make_hook(confirm, plan=None):
    async def hook(data, tool_use_id, context):
        try:
            question = check(data["tool_name"], data["tool_input"])
            ok = (question is None or (plan is not None and plan.allows(data["tool_name"], data["tool_input"]))
                  or await confirm(question) is True)
        except Exception:  # when in doubt, do not run
            ok = False
        out = {"hookEventName": "PreToolUse", "permissionDecision": "allow" if ok else "deny"}
        if not ok:
            out["permissionDecisionReason"] = "The user did not give consent."
        return {"hookSpecificOutput": out}
    return hook


class Brain:
    def __init__(self, confirm, on_event, api_key=lambda: None, cli=lambda: None, model=lambda: ""):
        self.api_key = api_key
        self.model = model
        self.cli = cli
        self.confirm = confirm
        self.on_event = on_event
        self.client = None
        self.plan = Plan(confirm)

        @tool("plan", "Asks for consent to several actions at once, before running them.", PLAN_SCHEMA)
        async def plan_tool(args):
            try:
                ok = await self.plan.propose(args["actions"])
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

    def options(self) -> ClaudeAgentOptions:
        key = self.api_key()
        return ClaudeAgentOptions(
            system_prompt={"type": "preset", "preset": "claude_code", "append": system_prompt()},
            setting_sources=[],  # no personal settings, plugins or CLAUDE.md
            strict_mcp_config=True,  # no account connectors
            mcp_servers={"jarvis": create_sdk_mcp_server("jarvis", tools=[open_target, self.plan_tool, self.model_tool])},
            hooks={"PreToolUse": [HookMatcher(hooks=[make_hook(self.confirm, self.plan)], timeout=90)]},
            env={"ENABLE_TOOL_SEARCH": "false", **({"ANTHROPIC_API_KEY": key} if key else {})},  # no tool search: open and plan are there at once
            cwd=str(Path.home()),
            cli_path=self.cli() or None,
            model=self.model() or None,
        )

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
            if self.client is None:
                client = ClaudeSDKClient(self.options())
                await client.connect()
                self.client = client
            self.plan.approved.clear()
            await self.client.query(text)
            parts = []
            async for msg in self.client.receive_response():
                if isinstance(msg, AssistantMessage):
                    for block in msg.content:
                        if isinstance(block, TextBlock):
                            parts.append(block.text)
                        elif isinstance(block, ToolUseBlock):
                            self.on_event("tool", block.name)
                elif isinstance(msg, ResultMessage) and msg.is_error:
                    return friendly(msg.result or " ".join(parts) or msg.subtype)
            return "\n".join(parts).strip()
        except Exception as e:
            await self.reset()
            return friendly(str(e))

    async def interrupt(self):
        if self.client:
            await self.client.interrupt()

    async def reset(self):
        client, self.client = self.client, None
        if client:
            try:
                await client.disconnect()
            except Exception:
                pass  # la conversazione è comunque abbandonata
