"""Collegamento a Claude Code. Ogni strumento passa da guard.check prima di essere eseguito."""
import os
from pathlib import Path

from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, HookMatcher,
                              ResultMessage, TextBlock, ToolUseBlock, create_sdk_mcp_server, tool)

from .guard import check

PROMPT = Path(__file__).with_name("prompt.md")


@tool("apri", "Apre un file, una cartella, un indirizzo web o un programma (percorso completo o nome).",
      {"target": str})
async def apri(args):
    try:
        os.startfile(args["target"])
    except OSError as e:
        return {"content": [{"type": "text", "text": f"Non riesco ad aprirlo: {e}"}], "is_error": True}
    return {"content": [{"type": "text", "text": "Aperto."}]}


def friendly(error: str) -> str:
    low = error.lower()
    if "log" in low and "in" in low and ("not logged" in low or "/login" in low or "auth" in low):
        return "Claude Code non è autenticato, signore. Apra un terminale, avvii claude e faccia l'accesso."
    if "limit" in low:
        return "Abbiamo raggiunto il limite del piano Claude, signore. Riproviamo più tardi."
    if "connect" in low or "network" in low or "fetch failed" in low:
        return "Non riesco a raggiungere Claude, signore. Controlli la connessione."
    return f"Qualcosa è andato storto: {error[:200]}"


class Plan:
    """Azioni approvate tutte insieme: valgono solo identiche a quelle mostrate, e solo per questa richiesta."""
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
        calls = [(a["strumento"], {self.KEYS[a["strumento"]]: a["argomento"]}) for a in actions]
        if not 0 < len(calls) <= 8:  # oltre, non si leggono prima di dire sì
            raise ValueError("Il piano deve avere da 1 a 8 azioni.")
        # la domanda nasce dagli argomenti veri, non dal riassunto del modello
        lines = [d for d in (check(t, a) for t, a in calls) if d]
        ok = not lines or await self.confirm("\n".join(lines)) is True
        if ok:
            self.approved.update(k for k in (self.key(t, a) for t, a in calls) if k)
        return ok

    def allows(self, tool, args) -> bool:
        key = self.key(tool, args)
        if key not in self.approved:
            return False
        if self.KEYS[tool] == "command":  # un comando approvato si esegue una volta
            self.approved.discard(key)
        return True


PLAN_SCHEMA = {"type": "object", "required": ["azioni"], "properties": {"azioni": {"type": "array", "items": {
    "type": "object", "required": ["strumento", "argomento"], "properties": {
        "strumento": {"type": "string", "enum": list(Plan.KEYS)},
        "argomento": {"type": "string", "description": "percorso completo del file, o comando esatto"}}}}}}


def make_hook(confirm, plan=None):
    async def hook(data, tool_use_id, context):
        try:
            question = check(data["tool_name"], data["tool_input"])
            ok = (question is None or (plan is not None and plan.allows(data["tool_name"], data["tool_input"]))
                  or await confirm(question) is True)
        except Exception:  # nel dubbio non si esegue
            ok = False
        out = {"hookEventName": "PreToolUse", "permissionDecision": "allow" if ok else "deny"}
        if not ok:
            out["permissionDecisionReason"] = "L'utente non ha dato il consenso."
        return {"hookSpecificOutput": out}
    return hook


class Brain:
    def __init__(self, confirm, on_event):
        self.on_event = on_event
        self.client = None
        self.plan = Plan(confirm)

        @tool("piano", "Chiede in una volta sola il consenso per più azioni, prima di eseguirle.", PLAN_SCHEMA)
        async def piano(args):
            try:
                ok = await self.plan.propose(args["azioni"])
            except (KeyError, TypeError, ValueError) as e:
                return {"content": [{"type": "text", "text": f"Piano non valido: {e}"}], "is_error": True}
            text = "Approvato: esegui esattamente queste azioni." if ok else "Negato: non eseguire nessuna di queste azioni."
            return {"content": [{"type": "text", "text": text}]}

        self.options = ClaudeAgentOptions(
            system_prompt={"type": "preset", "preset": "claude_code", "append": PROMPT.read_text("utf-8")},
            setting_sources=[],  # niente impostazioni, plugin o CLAUDE.md personali
            strict_mcp_config=True,  # niente connettori dell'account
            mcp_servers={"jarvis": create_sdk_mcp_server("jarvis", tools=[apri, piano])},
            hooks={"PreToolUse": [HookMatcher(hooks=[make_hook(confirm, self.plan)], timeout=90)]},
            env={"ENABLE_TOOL_SEARCH": "false"},  # apri e piano subito disponibili, senza doverli cercare
            cwd=str(Path.home()),
        )

    async def ask(self, text: str) -> str:
        try:
            if self.client is None:
                client = ClaudeSDKClient(self.options)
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
