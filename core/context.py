"""Unified repository context builder for every GitCast capture path."""

import os
from pathlib import Path

from api.payload import GENERIC_THOUGHTS, build_payload
from config.settings import get_project_narrative
from core.capture import detect_working_directory, get_git_diff
from core.codebase_reader import list_repo_files, summarise_for_prompt
from core.project_reader import read_project_context

CHANGED_FILE_LIMIT = 10
CHANGED_FILE_CHARS = 1200
CHANGED_TOTAL_CHARS = 6000
SKIP_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".pyc", ".exe", ".bin", ".so", ".dll",
}


def _resolve_working_dir(working_dir: str = None) -> str:
    if working_dir:
        return str(Path(working_dir).resolve())
    return str(Path(detect_working_directory()).resolve())


def _read_snippet(path: Path, limit: int = CHANGED_FILE_CHARS) -> str:
    try:
        if not path.is_file() or path.suffix.lower() in SKIP_SUFFIXES:
            return ""
        data = path.read_bytes()
        if b"\x00" in data[:1024]:
            return ""
        text = data.decode("utf-8", errors="ignore").strip()
        if len(text) > limit:
            return text[:limit] + "\n... [truncated]"
        return text
    except Exception:
        return ""


def _changed_paths_from_git(working_dir: str) -> list:
    import subprocess

    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=working_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
    except Exception:
        return []
    if result.returncode != 0:
        return []

    paths = []
    for line in result.stdout.splitlines():
        if len(line) < 4:
            continue
        rel = line[3:].strip()
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1]
        if rel.startswith('"') and rel.endswith('"'):
            rel = rel[1:-1]
        if rel:
            paths.append(rel)
    return paths


def read_changed_file_contents(working_dir: str, git_diff: dict = None) -> str:
    """Read truncated contents of new, staged, changed, or plain source files."""
    root = Path(working_dir)
    git_diff = git_diff or {}
    paths = []

    if git_diff.get("reason") != "no_git":
        paths = _changed_paths_from_git(working_dir)

    if not paths:
        listed = list_repo_files(working_dir)
        source_ext = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".md", ".toml", ".txt", ".json"}
        paths = [rel for rel in listed if Path(rel).suffix.lower() in source_ext][:CHANGED_FILE_LIMIT]

    parts = []
    total = 0
    for rel in paths[:CHANGED_FILE_LIMIT]:
        snippet = _read_snippet(root / rel)
        if not snippet:
            continue
        entry = f"--- {rel} ---\n{snippet}"
        if total + len(entry) > CHANGED_TOTAL_CHARS:
            break
        parts.append(entry)
        total += len(entry)
    return "\n\n".join(parts)


def collect_working_context(working_dir: str = None) -> dict:
    """Read project metadata, repo map, and changed-file contents for a directory."""
    resolved = _resolve_working_dir(working_dir)
    project = read_project_context(resolved)
    git_diff = get_git_diff(resolved)
    repo_map = summarise_for_prompt(resolved)
    changed_files = read_changed_file_contents(resolved, git_diff)

    context_parts = []
    if project.get("project_name"):
        context_parts.append(f"Project: {project['project_name']}")
    if project.get("tech_stack"):
        context_parts.append(f"Tech stack: {project['tech_stack']}")
    if project.get("main_language"):
        context_parts.append(f"Main language: {project['main_language']}")
    if project.get("package_info"):
        context_parts.append(f"Package info:\n{project['package_info']}")
    if project.get("readme_content"):
        context_parts.append(f"README:\n{project['readme_content'][:1500]}")
    if project.get("doc_summaries"):
        context_parts.append(f"Docs:\n{project['doc_summaries'][:800]}")
    if project.get("recent_commits"):
        context_parts.append(f"Recent commits:\n{project['recent_commits']}")
    if repo_map:
        context_parts.append(repo_map)
    if changed_files:
        context_parts.append("Changed and new files:\n" + changed_files)
    if git_diff.get("diff"):
        context_parts.append("Git diff:\n" + git_diff["diff"][:4000])

    project_context = "\n\n".join(context_parts).strip()
    return {
        **project,
        "working_dir": resolved,
        "git_diff": git_diff,
        "repo_map": repo_map,
        "changed_files": changed_files,
        "project_context": project_context,
        "all_docs": project.get("doc_summaries", ""),
    }


def fallback_thought(raw_thought: str, project_ctx: dict = None, working_dir: str = None) -> str:
    """Return a usable thought, filling a project-based fallback when empty."""
    thought = (raw_thought or "").strip()
    if thought and thought.lower() not in GENERIC_THOUGHTS and len(thought) >= 5:
        return thought

    project_ctx = project_ctx or {}
    directory = working_dir or project_ctx.get("working_dir") or os.getcwd()
    narrative = get_project_narrative(directory)
    if narrative:
        return narrative

    name = project_ctx.get("project_name") or Path(directory).name or "this project"
    readme = (project_ctx.get("readme_content") or "").strip()
    if readme:
        first = next((line.strip("# ").strip() for line in readme.splitlines() if line.strip()), "")
        if first:
            return f"Working on {name}: {first[:120]}"
    return f"Working on {name}"


def assemble_generation_payload(
    raw_thought: str,
    ocr_result: dict,
    capture_result: dict,
    working_dir: str = None,
    format_keys: list = None,
    multi_screenshots: list = None,
) -> dict:
    """Build a generation payload from capture output and the target working directory."""
    resolved = _resolve_working_dir(
        working_dir or (capture_result or {}).get("working_dir")
    )
    project_ctx = collect_working_context(resolved)

    capture = dict(capture_result or {})
    capture["working_dir"] = resolved
    git_diff = capture.get("git_diff") or {}
    if not git_diff.get("diff") and project_ctx.get("git_diff", {}).get("diff"):
        capture["git_diff"] = project_ctx["git_diff"]
    elif not git_diff.get("diff") and project_ctx.get("changed_files"):
        capture["git_diff"] = {
            "success": True,
            "diff": project_ctx["changed_files"][:8000],
            "reason": "file_context",
        }

    thought = fallback_thought(raw_thought, project_ctx, resolved)
    payload = build_payload(
        raw_thought=thought,
        ocr_result=ocr_result or {},
        capture_result=capture,
        format_keys=format_keys,
        multi_screenshots=multi_screenshots,
        project_ctx=project_ctx,
    )
    payload["working_dir"] = resolved
    payload["repo_map"] = project_ctx.get("repo_map", "")
    payload["changed_files"] = project_ctx.get("changed_files", "")
    payload["project_context"] = project_ctx.get("project_context", "")
    payload["all_docs"] = project_ctx.get("all_docs", "")
    return payload
