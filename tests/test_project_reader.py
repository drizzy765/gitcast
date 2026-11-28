import json
import tempfile
import unittest
from pathlib import Path

from core.project_reader import read_project_context


class TestReadProjectContext(unittest.TestCase):
    def test_reads_readme_package_json_and_github_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Demo App\nSome description.", encoding="utf-8")
            (root / "package.json").write_text(
                json.dumps({"name": "demo-app", "version": "1.2.3"}),
                encoding="utf-8",
            )
            (root / ".github" / "workflows").mkdir(parents=True)

            ctx = read_project_context(str(root))

            self.assertEqual(ctx["project_name"], "demo-app")
            self.assertIn("# Demo App", ctx["readme_content"])
            self.assertIn("JS/TS project: demo-app v1.2.3", ctx["tech_stack"])
            self.assertIn("GitHub Actions CI", ctx["tech_stack"])
            self.assertIn("package.json name: demo-app (v1.2.3)", ctx["package_info"])

    def test_empty_directory_returns_minimal_context_without_raising(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            ctx = read_project_context(str(root))

            self.assertEqual(ctx["project_name"], root.name)
            self.assertEqual(ctx["readme_content"], "")
            self.assertEqual(ctx["tech_stack"], "")
            self.assertEqual(ctx["package_info"], "")
            self.assertEqual(ctx["project_type"], "")


if __name__ == "__main__":
    unittest.main()
