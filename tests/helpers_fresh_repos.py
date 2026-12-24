"""Helpers that build the three fresh project layouts used by capture tests."""

import subprocess
from pathlib import Path


def git(repo, *args):
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return result.stdout


def make_zero_commit_untracked(root: Path) -> Path:
    """Brand-new git init repo, 0 commits, untracked sources, no README."""
    repo = root / "fresh-untracked"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Fresh Test")
    git(repo, "config", "user.email", "fresh@example.com")
    (repo / "app.py").write_text(
        '"""Tiny greeter used by the fresh untracked repo."""\n\n'
        "def greet(name):\n"
        '    return f"hello {name}"\n',
        encoding="utf-8",
    )
    (repo / "requirements.txt").write_text("fastapi==0.115.0\n", encoding="utf-8")
    return repo


def make_zero_commit_staged(root: Path) -> Path:
    """Brand-new git init repo, 0 commits, staged sources, with a README."""
    repo = root / "fresh-staged"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Fresh Test")
    git(repo, "config", "user.email", "fresh@example.com")
    (repo / "README.md").write_text(
        "# Staged Greeter\n\nA brand-new staged project that greets people.\n",
        encoding="utf-8",
    )
    (repo / "app.py").write_text(
        "def greet(name):\n"
        '    """Return a greeting for name."""\n'
        '    return f"hi {name}"\n',
        encoding="utf-8",
    )
    git(repo, "add", "README.md", "app.py")
    return repo


def make_plain_directory(root: Path) -> Path:
    """Plain project directory that is not a git repository."""
    project = root / "plain-folder"
    project.mkdir()
    (project / "main.py").write_text(
        "def run():\n"
        '    """Start the plain folder app."""\n'
        '    print("plain folder app")\n',
        encoding="utf-8",
    )
    (project / "pyproject.toml").write_text(
        '[project]\nname = "plain-folder"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    return project
