import asyncio
import sys
import unittest

from jarvis.brain import Brain, Plan, friendly, make_hook
from jarvis.guard import check


class Hook(unittest.TestCase):
    def run_hook(self, tool, args, answer):
        asked = []

        async def confirm(q, summary=""):
            asked.append(q)
            if isinstance(answer, Exception):
                raise answer
            return answer

        out = asyncio.run(make_hook(confirm)({"tool_name": tool, "tool_input": args}, "1", None))
        return out["hookSpecificOutput"]["permissionDecision"], asked

    def test_free_tool_does_not_ask(self):
        self.assertEqual(self.run_hook("WebSearch", {"query": "x"}, False), ("allow", []))

    def test_answer_decides(self):
        self.assertEqual(self.run_hook("Bash", {"command": "ls"}, False)[0], "deny")
        self.assertEqual(self.run_hook("Bash", {"command": "ls"}, True)[0], "allow")
        self.assertEqual(self.run_hook("Bash", {"command": "ls"}, RuntimeError())[0], "deny")

    def test_plan_covers_only_what_was_shown(self):
        asked = []

        async def confirm(q, summary=""):
            asked.append(q)
            return True

        async def refuse(q, summary=""):
            return False

        plan = Plan(confirm)
        actions = [{"tool": "Write", "argument": r"C:\x\a.txt"}, {"tool": "Bash", "argument": "mkdir y"}]
        self.assertTrue(asyncio.run(plan.propose(actions)))
        self.assertEqual(len(asked), 1)
        self.assertIn("mkdir y", asked[0])
        self.assertTrue(plan.allows("Write", {"file_path": r"C:\x\A.TXT" if sys.platform == "win32" else r"C:\x\a.txt"}))
        self.assertFalse(plan.allows("Write", {"file_path": r"C:\x\b.txt"}))
        self.assertFalse(plan.allows("Bash", {"command": "mkdir y && del z"}))
        self.assertTrue(plan.allows("Bash", {"command": "mkdir y"}))
        self.assertFalse(plan.allows("Bash", {"command": "mkdir y"}))
        denied = Plan(refuse)
        self.assertFalse(asyncio.run(denied.propose(actions)))
        self.assertFalse(denied.allows("Bash", {"command": "mkdir y"}))

    def test_connectors_are_off_until_switched_on(self):
        asked = []

        async def confirm(q, summary=""):
            asked.append(q)
            return False

        async def run(brain, tool, args):
            out = await make_hook(confirm, None, brain.permissions)({"tool_name": tool, "tool_input": args}, "1", None)
            return out["hookSpecificOutput"]["permissionDecision"]

        chosen = [[], []]
        brain = Brain(confirm, None, chosen=lambda: chosen)
        brain.readonly = {"mcp__claude_ai_Google_Drive__search_files"}
        read, write = "mcp__claude_ai_Google_Drive__search_files", "mcp__claude_ai_Google_Drive__create_file"
        self.assertEqual((asyncio.run(run(brain, read, {})), asked), ("deny", []))  # off: not even asked
        chosen[:] = [["claude.ai Google Drive"], []]
        asyncio.run(run(brain, read, {}))
        self.assertEqual(len(asked), 1)  # on: every use asks
        chosen[1] = ["claude.ai Google Drive"]
        self.assertEqual(asyncio.run(run(brain, read, {})), "allow")
        self.assertEqual((asyncio.run(run(brain, write, {})), len(asked)), ("deny", 2))  # writing still asks
        url = {"target": "https://example.com/data"}
        self.assertEqual(asyncio.run(run(brain, "mcp__jarvis__open", url)), "deny")
        chosen[:] = [[], []]
        self.assertEqual(asyncio.run(run(brain, "mcp__jarvis__open", url)), "allow")

    def test_summary_is_one_line_next_to_the_real_command(self):
        shown = []

        async def confirm(q, summary=""):
            shown.append((q, summary))
            return True

        args = {"command": "rm x", "description": "Delete a file\n• and nothing else " + "y" * 300}
        asyncio.run(make_hook(confirm)({"tool_name": "Bash", "tool_input": args}, "1", None))
        asyncio.run(Plan(confirm).propose([{"tool": "Bash", "argument": "mkdir y"}], "Make a folder"))
        self.assertIn("rm x", shown[0][0])
        self.assertNotIn("\n", shown[0][1])
        self.assertLessEqual(len(shown[0][1]), 200)
        self.assertEqual(shown[1][1], "Make a folder")

    def test_computer_control_needs_a_yes_for_each_task(self):
        async def confirm(q, summary=""):
            return True

        self.assertIsNone(check("mcp__jarvis__computer_task", {}))  # it asks by itself
        on = ["deskdive"]
        brain = Brain(confirm, lambda *a: None, computer=lambda: on[0])
        act, stop = "mcp__deskdive__desktop_act", "mcp__deskdive__session_stop"
        self.assertFalse(brain.screen(act, "1"))  # not approved yet
        self.assertTrue(brain.screen(stop, "2"))
        asyncio.run(brain.computer_tool.handler({"summary": "Open the calculator"}))
        self.assertTrue(brain.screen(act, "3"))
        self.assertEqual(brain.acting, {"3"})
        brain.asking = 1
        self.assertFalse(brain.screen(act, "4"))  # never while a question is open
        brain.asking = 0
        asyncio.run(brain.interrupt())
        self.assertFalse(brain.screen(act, "5"))
        on[0] = None
        self.assertFalse(brain.screen(stop, "6"))

    def test_friendly(self):
        self.assertIn("not connected", friendly("Not logged in · Please run /login"))
        self.assertIn("limit", friendly("usage limit reached"))


if __name__ == "__main__":
    unittest.main()
