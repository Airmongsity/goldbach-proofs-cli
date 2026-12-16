import re
import subprocess
import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = REPO_ROOT / ".agents" / "skills"
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


class PromptLintTests(unittest.TestCase):
    def test_goldbach_cli_skill_size_and_directives(self) -> None:
        skill = SKILLS_ROOT / "goldbach-cli" / "SKILL.md"
        text = skill.read_text(encoding="utf-8")
        size_bytes = len(text.encode("utf-8"))
        self.assertLessEqual(
            size_bytes,
            6500,
            f"goldbach-cli/SKILL.md grew too large ({size_bytes} bytes > 6500)",
        )
        required_markers = [
            "verified-imports.json",
            "import",
            "hard_flag",
            "points",
            "erdos",
            "goldbach",
            "sorry",
            "native_decide",
        ]
        for marker in required_markers:
            self.assertIn(marker, text, f"Missing required directive {marker!r} in goldbach-cli/SKILL.md")

    def test_research_loop_entry_skill_size_and_weapon_reuse(self) -> None:
        skill = SKILLS_ROOT / "goldbach-research-loop" / "SKILL.md"
        text = skill.read_text(encoding="utf-8")
        size_bytes = len(text.encode("utf-8"))
        self.assertLessEqual(
            size_bytes,
            11000,
            f"goldbach-research-loop/SKILL.md grew too large ({size_bytes} bytes > 11000)",
        )
        self.assertIn("verified-imports.json", text)
        self.assertNotIn("D:\\AIForMath\\backups", text)

    def test_skill_markdown_relative_links_exist(self) -> None:
        for skill_md in SKILLS_ROOT.glob("*/SKILL.md"):
            text = skill_md.read_text(encoding="utf-8")
            for raw_target in LINK_RE.findall(text):
                if raw_target.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                rel_path = raw_target.split("#", 1)[0]
                if not rel_path:
                    continue
                resolved = (skill_md.parent / rel_path).resolve()
                self.assertTrue(
                    resolved.exists(),
                    f"Broken relative link {raw_target!r} in {skill_md.relative_to(REPO_ROOT)}",
                )


    def test_behavior_eval_smoke_test(self) -> None:
        script = REPO_ROOT / "evals" / "behavior_eval.py"
        proc = subprocess.run(
            [sys.executable, str(script), "--smoke-test"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"behavior_eval smoke test failed: {proc.stderr}")
        self.assertIn("Behavioral A/B Prompt Eval", proc.stdout)


if __name__ == "__main__":
    unittest.main()
