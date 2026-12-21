import asyncio
import unittest

from jarvis.brain import Plan, friendly, make_hook


class Hook(unittest.TestCase):
    def run_hook(self, tool, args, answer):
        asked = []

        async def confirm(q):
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

        async def confirm(q):
            asked.append(q)
            return True

        async def refuse(q):
            return False

        plan = Plan(confirm)
        actions = [{"strumento": "Write", "argomento": r"C:\x\a.txt"}, {"strumento": "Bash", "argomento": "mkdir y"}]
        self.assertTrue(asyncio.run(plan.propose(actions)))
        self.assertEqual(len(asked), 1)
        self.assertIn("mkdir y", asked[0])
        self.assertTrue(plan.allows("Write", {"file_path": r"C:\x\A.TXT"}))
        self.assertFalse(plan.allows("Write", {"file_path": r"C:\x\b.txt"}))
        self.assertFalse(plan.allows("Bash", {"command": "mkdir y && del z"}))
        self.assertTrue(plan.allows("Bash", {"command": "mkdir y"}))
        self.assertFalse(plan.allows("Bash", {"command": "mkdir y"}))
        denied = Plan(refuse)
        self.assertFalse(asyncio.run(denied.propose(actions)))
        self.assertFalse(denied.allows("Bash", {"command": "mkdir y"}))

    def test_friendly(self):
        self.assertIn("autenticato", friendly("Not logged in · Please run /login"))
        self.assertIn("limite", friendly("usage limit reached"))


if __name__ == "__main__":
    unittest.main()
