"""Capture, context, and generation coverage for brand-new repositories."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.auth import get_token
from api.payload import build_payload, validate_payload
from api.server import app
from core.capture import get_git_diff
from tests.helpers_fresh_repos import (
    make_plain_directory,
    make_zero_commit_staged,
    make_zero_commit_untracked,
)


def _fake_capture(working_dir: str) -> dict:
    return {
        "screenshot": {
            "success": True,
            "path": "storage/data/screenshots/fresh.png",
            "timestamp": "20261224_000000",
        },
        "working_dir": working_dir,
        "git_diff": get_git_diff(working_dir),
        "timestamp": "20261224_000000",
    }


def _fake_ocr() -> dict:
    return {
        "text": "",
        "raw_text": "",
        "confidence": 0,
        "use_vision_fallback": False,
    }


def test_zero_commit_untracked_repo_returns_file_contents(tmp_path):
    repo = make_zero_commit_untracked(tmp_path)

    result = get_git_diff(str(repo))

    assert result["success"] is True
    assert result["reason"] != "no_git"
    assert "app.py" in result["diff"]
    assert "def greet" in result["diff"]


def test_zero_commit_staged_repo_returns_staged_diff(tmp_path):
    repo = make_zero_commit_staged(tmp_path)

    result = get_git_diff(str(repo))

    assert result["success"] is True
    assert result["reason"] != "no_git"
    assert "app.py" in result["diff"]
    assert "def greet" in result["diff"]
    assert "Staged Greeter" in result["diff"] or "README.md" in result["diff"]


def test_plain_directory_is_not_treated_as_git_failure_for_context(tmp_path):
    project = make_plain_directory(tmp_path)

    result = get_git_diff(str(project))

    assert result["reason"] == "no_git"
    assert result["success"] is False


def test_unified_context_includes_repo_map_and_new_file_contents(tmp_path):
    from core.context import collect_working_context

    repo = make_zero_commit_untracked(tmp_path)
    ctx = collect_working_context(str(repo))

    assert ctx["working_dir"] == str(repo.resolve())
    assert "app.py" in ctx["repo_map"]
    assert "def greet" in ctx["changed_files"]
    assert "fastapi" in (ctx.get("package_info") or "").lower() or "fastapi" in ctx["repo_map"].lower()
    assert ctx["project_context"]
    assert "def greet" in ctx["project_context"]


def test_plain_directory_context_reads_source_files(tmp_path):
    from core.context import collect_working_context

    project = make_plain_directory(tmp_path)
    ctx = collect_working_context(str(project))

    assert "main.py" in ctx["repo_map"]
    assert "plain folder app" in ctx["changed_files"] or "plain folder app" in ctx["project_context"]
    assert ctx["project_name"] == "plain-folder"


def test_payload_uses_working_dir_and_fallback_thought(tmp_path):
    from core.context import collect_working_context, fallback_thought

    repo = make_zero_commit_staged(tmp_path)
    ctx = collect_working_context(str(repo))
    thought = fallback_thought("", ctx, str(repo))
    payload = build_payload(
        raw_thought=thought,
        ocr_result=_fake_ocr(),
        capture_result=_fake_capture(str(repo)),
        project_ctx=ctx,
    )

    assert payload["working_dir"] == str(repo)
    assert payload["raw_thought"]
    assert payload["raw_thought"].strip()
    assert payload["readme_content"]
    assert "Staged Greeter" in payload["readme_content"]
    assert payload.get("repo_map")
    assert payload.get("changed_files")
    assert "def greet" in payload["user_message"]
    is_valid, _warnings = validate_payload(payload)
    assert is_valid is True


def test_generator_forwards_context_fields_and_nonempty_thought():
    from ai.generator import generate_posts

    captured = {}

    async def fake_cloud(payload):
        captured.update(payload)
        return {"quick_win": "Shipped greet()."}

    payload = {
        "raw_thought": "",
        "ocr_text": "",
        "git_diff": "diff --git a/app.py b/app.py\n+def greet(name):",
        "git_diff_available": True,
        "narrative": "",
        "user_message": "context",
        "format_keys": ["quick_win"],
        "project_name": "fresh-untracked",
        "readme_content": "",
        "tech_stack": "Python",
        "package_info": "fastapi==0.115.0",
        "doc_summaries": "docs",
        "recent_commits": "",
        "main_language": "Python",
        "repo_map": "app.py\n  def greet",
        "changed_files": "def greet(name):",
        "project_context": "repo map and files",
        "working_dir": "/tmp/fresh-untracked",
    }

    with patch("core.cloud_client.cloud_generate", side_effect=fake_cloud):
        results = asyncio.run(generate_posts(payload))

    assert results["quick_win"] == "Shipped greet()."
    assert captured["raw_thought"].strip()
    assert captured["package_info"] == "fastapi==0.115.0"
    assert captured["doc_summaries"] == "docs"
    assert captured["main_language"] == "Python"
    assert captured["repo_map"] == "app.py\n  def greet"
    assert captured["changed_files"] == "def greet(name):"
    assert captured["project_context"] == "repo map and files"


@pytest.mark.parametrize(
    "factory,expect_readme",
    [
        (make_zero_commit_untracked, False),
        (make_zero_commit_staged, True),
        (make_plain_directory, False),
    ],
)
def test_three_fresh_repos_build_generation_payloads(tmp_path, factory, expect_readme):
    from core.context import assemble_generation_payload

    project = factory(tmp_path)
    payload = assemble_generation_payload(
        raw_thought="",
        ocr_result=_fake_ocr(),
        capture_result=_fake_capture(str(project)),
        working_dir=str(project),
    )

    assert payload["raw_thought"].strip()
    assert payload["working_dir"] == str(project)
    assert payload["project_context"]
    assert payload["repo_map"]
    if expect_readme:
        assert "Staged Greeter" in payload["readme_content"]
    source_blob = "\n".join(
        [
            payload.get("git_diff") or "",
            payload.get("changed_files") or "",
            payload.get("project_context") or "",
            payload.get("user_message") or "",
        ]
    )
    assert "def greet" in source_blob or "plain folder app" in source_blob
    is_valid, _warnings = validate_payload(payload)
    assert is_valid is True


def test_dashboard_capture_on_zero_commit_repo_sends_cloud_payload(tmp_path):
    repo = make_zero_commit_untracked(tmp_path)
    sent = {}

    async def fake_generate(payload):
        sent.update(payload)
        return {"quick_win": "Started a greeter.", "deep_tech": "Added greet()."}

    client = TestClient(app, client=("127.0.0.1", 50000))
    draft_path = tmp_path / "current_draft.json"

    with patch("core.capture.run_capture", return_value=_fake_capture(str(repo))), patch(
        "core.ocr.run_ocr", return_value=_fake_ocr()
    ), patch("ai.generator.generate_posts", side_effect=fake_generate), patch(
        "api.routes.CURRENT_DRAFT", draft_path
    ):
        response = client.post(
            "/api/capture/trigger",
            headers={"X-Session-Token": get_token()},
            json={"delay": 0},
        )

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert sent["raw_thought"].strip()
    assert sent["working_dir"] == str(repo)
    assert sent.get("project_context")
    assert "def greet" in (
        (sent.get("changed_files") or "")
        + (sent.get("git_diff") or "")
        + (sent.get("project_context") or "")
        + (sent.get("user_message") or "")
    )
    saved = json.loads(draft_path.read_text(encoding="utf-8"))
    assert saved["payload"]["raw_thought"].strip()


def test_cli_trigger_on_staged_repo_includes_readme_and_thought(tmp_path):
    repo = make_zero_commit_staged(tmp_path)
    sent = {}

    async def fake_generate(payload):
        sent.update(payload)
        return {"quick_win": "Staged the greeter."}

    client = TestClient(app, client=("127.0.0.1", 50000))
    draft_path = tmp_path / "current_draft.json"

    with patch("core.capture.run_capture", return_value=_fake_capture(str(repo))), patch(
        "core.ocr.run_ocr", return_value=_fake_ocr()
    ), patch("ai.generator.generate_posts", side_effect=fake_generate), patch(
        "api.routes.CURRENT_DRAFT", draft_path
    ):
        response = client.post(
            "/api/cli/trigger",
            headers={"X-Session-Token": get_token()},
            json={"thought": "scaffolded the greeter"},
        )

    assert response.status_code == 200
    assert sent["raw_thought"] == "scaffolded the greeter"
    assert "Staged Greeter" in (sent.get("readme_content") or "")
    assert sent.get("repo_map")


def test_article_generation_honors_include_codebase(tmp_path):
    repo = make_zero_commit_staged(tmp_path)
    captured = {}

    async def fake_article(payload):
        captured.update(payload)
        return "# Article"

    client = TestClient(app, client=("127.0.0.1", 50000))
    with patch("core.cloud_client.cloud_generate_article", side_effect=fake_article), patch(
        "core.capture.detect_working_directory", return_value=str(repo)
    ):
        response = client.post(
            "/api/article/generate",
            json={"include_codebase": True, "repo_path": str(repo)},
        )

    assert response.status_code == 200
    assert "def greet" in (captured.get("project_context") or "")
    assert "Staged Greeter" in (captured.get("readme_content") or "")


def test_local_supabase_client_is_optional_without_env(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_KEY", raising=False)

    import config.settings as settings
    from storage.supabase_client import get_client, is_configured

    monkeypatch.setattr(settings, "SUPABASE_URL", "", raising=False)
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", "", raising=False)

    assert is_configured() is False
    assert get_client() is None


def test_waitlist_falls_back_locally_without_supabase(tmp_path, monkeypatch):
    client = TestClient(app, client=("127.0.0.1", 50000))
    waitlist_file = tmp_path / "waitlist.txt"

    with patch("storage.supabase_client.is_configured", return_value=False), patch(
        "api.routes.WAITLIST_FILE", waitlist_file
    ):
        response = client.post("/api/waitlist", json={"email": "Dev@Example.com"})

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert "dev@example.com" in waitlist_file.read_text(encoding="utf-8")


def test_gitignore_skips_ignored_files_in_repo_map(tmp_path):
    from core.codebase_reader import summarise_for_prompt

    repo = make_zero_commit_untracked(tmp_path)
    (repo / ".gitignore").write_text("secret.py\n", encoding="utf-8")
    (repo / "secret.py").write_text("API_KEY = 'should-not-appear'\n", encoding="utf-8")

    summary = summarise_for_prompt(str(repo))

    assert "app.py" in summary
    assert "should-not-appear" not in summary
    assert "secret.py" not in summary
