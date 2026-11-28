"""Regression tests for the get_git_diff() fallback chain in core/capture.py.

Each test builds its own throwaway git repository with real ``git`` subprocess
calls, so nothing here depends on the network or on the checkout gitcast itself
being in a particular state.  A recorder wrapped around ``subprocess.run``
captures the exact git commands that get_git_diff() issues, which lets us prove
the order in which the diff sources are tried, not just the final text.
"""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.capture as capture_module
from core.capture import get_git_diff

TRACKED_FILE = "app.py"
HEAD_CONTENT = "committed version\n"

# Keep a reference to the real function so setup helpers are never recorded.
_REAL_RUN = subprocess.run


def git(repo, *args):
    """Run a git command in the temp repo and return stdout."""
    result = _REAL_RUN(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return result.stdout


@pytest.fixture
def repo(tmp_path):
    """A two-commit repo whose HEAD commit modifies a tracked file."""
    repo = str(tmp_path / "repo")
    Path(repo).mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Diff Test")
    git(repo, "config", "user.email", "diff@example.com")

    file_path = Path(repo) / TRACKED_FILE
    file_path.write_text("first version\n", encoding="utf-8")
    git(repo, "add", TRACKED_FILE)
    git(repo, "commit", "-q", "-m", "first")

    file_path.write_text(HEAD_CONTENT, encoding="utf-8")
    git(repo, "commit", "-q", "-am", "second")

    assert git(repo, "status", "--porcelain") == ""
    return repo


@pytest.fixture
def commands(monkeypatch):
    """Record the argument vectors passed to subprocess.run by get_git_diff()."""
    recorded = []
    real_run = capture_module.subprocess.run

    def recording_run(args, **kwargs):
        recorded.append(list(args))
        return real_run(args, **kwargs)

    monkeypatch.setattr(capture_module.subprocess, "run", recording_run)
    return recorded


def diff_commands(recorded):
    """Only the ``git diff ...`` invocations, in the order they were made."""
    return [c for c in recorded if c[:2] == ["git", "diff"]]


def test_unstaged_change_is_found_by_git_diff_head_first(repo, commands):
    """With an unstaged edit, `git diff HEAD` is tried first and short-circuits."""
    (Path(repo) / TRACKED_FILE).write_text("unstaged work in progress\n", encoding="utf-8")

    result = get_git_diff(repo)

    assert result["success"] is True
    assert "unstaged work in progress" in result["diff"]
    assert result["is_recent_commit"] is False
    assert result["reason"] == "ok"

    issued = diff_commands(commands)
    assert issued[0][:4] == ["git", "diff", "HEAD", "--"]
    # The first source won, so neither fallback should have been attempted.
    assert len(issued) == 1


def test_staged_change_is_used_when_head_diff_is_empty(repo, commands):
    """When the worktree matches HEAD but the index does not, --cached is next.

    Staging a change and then restoring the worktree file to its HEAD content
    makes `git diff HEAD` empty while `git diff --cached` still shows the edit.
    That is the only way to exercise the second rung of the fallback chain.
    """
    file_path = Path(repo) / TRACKED_FILE
    file_path.write_text("staged only change\n", encoding="utf-8")
    git(repo, "add", TRACKED_FILE)
    file_path.write_text(HEAD_CONTENT, encoding="utf-8")

    assert git(repo, "diff", "HEAD") == ""
    assert "staged only change" in git(repo, "diff", "--cached")

    result = get_git_diff(repo)

    assert result["success"] is True
    assert "staged only change" in result["diff"]
    assert result["is_recent_commit"] is False
    assert result["reason"] == "ok"

    issued = diff_commands(commands)
    assert issued[0][:4] == ["git", "diff", "HEAD", "--"]
    assert issued[1][:4] == ["git", "diff", "--cached", "--"]
    # A staged diff won, so the last-commit fallback must not run.
    assert len(issued) == 2


def test_clean_worktree_and_index_fall_back_to_head_range(repo, commands):
    """With no local changes at all, HEAD~1..HEAD is the final diff source."""
    assert git(repo, "diff", "HEAD") == ""
    assert git(repo, "diff", "--cached") == ""

    result = get_git_diff(repo)

    assert result["success"] is True
    assert result["is_recent_commit"] is True
    assert result["reason"] == "recent_commit"
    assert result["diff"].startswith("[Recent Commit Diff]\n")
    assert "committed version" in result["diff"]
    assert "first version" in result["diff"]

    issued = diff_commands(commands)
    assert issued[0][:4] == ["git", "diff", "HEAD", "--"]
    assert issued[1][:4] == ["git", "diff", "--cached", "--"]
    assert issued[2][:5] == ["git", "diff", "HEAD~1", "HEAD", "--"]
    assert len(issued) == 3
