import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch


class TestDoctorGitHub(unittest.TestCase):
    def _run(self, token):
        import sys
        import types
        import core.cloud_client
        from cli.gitcast import _run_doctor

        ocr = types.ModuleType("core.ocr")
        ocr.get_tesseract_status = lambda: {"available": True, "message": ""}
        sys.modules["core.ocr"] = ocr
        output = io.StringIO()
        with patch("core.cloud_client.check_server_health", return_value={"status": "ok"}):
            with patch("core.ocr.get_tesseract_status", return_value={"available": True, "message": ""}):
                with patch("config.settings.GITHUB_TOKEN", token):
                    with patch("config.settings.get_active_byok_key", return_value=""):
                        with redirect_stdout(output):
                            _run_doctor()
        return output.getvalue()

    def test_doctor_reports_missing_github_token(self):
        text = self._run("")
        self.assertIn("GitHub PR publish: TOKEN MISSING (optional)", text)
        self.assertIn("gitcast --setup", text)

    def test_doctor_reports_github_token_ok(self):
        text = self._run("github_pat_example")
        self.assertIn("GitHub PR publish: OK", text)


if __name__ == "__main__":
    unittest.main()
