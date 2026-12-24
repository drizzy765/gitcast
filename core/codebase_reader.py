import ast
import os
import subprocess
from pathlib import Path

DEFAULT_IGNORE_DIRS = {
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "__pycache__",
    ".npm-global",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".tox",
    "htmlcov",
}
SKIP_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pyc",
    ".pyo",
    ".exe",
    ".bin",
    ".so",
    ".dll",
    ".woff",
    ".woff2",
    ".ttf",
    ".zip",
    ".gz",
    ".pdf",
    ".webp",
}
MANIFEST_NAMES = {
    "README.md",
    "readme.md",
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "setup.py",
    "main.py",
    "app.py",
    "cli.py",
    "server.py",
    "index.js",
    "index.ts",
}
MAP_CHAR_LIMIT = 8000
FILE_SNIPPET_LIMIT = 400


def _run_git(args, cwd):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=5,
    )


def _is_git_repo(repo_root: Path) -> bool:
    try:
        result = _run_git(["rev-parse", "--is-inside-work-tree"], str(repo_root))
    except Exception:
        return False
    return result.returncode == 0 and result.stdout.strip() == "true"


def list_repo_files(repo_path: str) -> list:
    """Return relative file paths, honoring .gitignore when git is available."""
    repo_root = Path(repo_path)
    if not repo_root.exists():
        return []

    files = []
    if _is_git_repo(repo_root):
        try:
            result = _run_git(
                ["ls-files", "-co", "--exclude-standard"],
                str(repo_root),
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    rel = line.strip()
                    if rel:
                        files.append(rel.replace("\\", "/"))
                return files
        except Exception:
            pass

    for root, dirs, filenames in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in DEFAULT_IGNORE_DIRS]
        for name in filenames:
            path = Path(root) / name
            rel = path.relative_to(repo_root).as_posix()
            files.append(rel)
    return files


def _is_skipped(rel_path: str) -> bool:
    suffix = Path(rel_path).suffix.lower()
    if suffix in SKIP_SUFFIXES:
        return True
    parts = Path(rel_path).parts
    return any(part in DEFAULT_IGNORE_DIRS for part in parts)


def _read_text(path: Path, limit: int) -> str:
    try:
        data = path.read_bytes()
        if b"\x00" in data[:1024]:
            return ""
        text = data.decode("utf-8", errors="ignore")
        if len(text) > limit:
            return text[:limit] + "\n... [truncated]"
        return text
    except Exception:
        return ""


def _python_symbols(source: str) -> list:
    symbols = []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return symbols
    module_doc = ast.get_docstring(tree)
    if module_doc:
        symbols.append(module_doc.strip().splitlines()[0][:160])
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            doc = ast.get_docstring(node)
            label = f"{type(node).__name__.replace('Def', '').lower()} {node.name}"
            if doc:
                label += f" — {doc.strip().splitlines()[0][:120]}"
            symbols.append(label)
        if len(symbols) >= 12:
            break
    return symbols


def _generic_symbols(source: str) -> list:
    symbols = []
    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith(("def ", "class ", "async def ", "function ", "export function ", "export class ", "fn ", "pub fn ")):
            symbols.append(stripped[:160])
        if len(symbols) >= 12:
            break
    return symbols


def build_repo_map(repo_path: str, char_limit: int = MAP_CHAR_LIMIT) -> str:
    """Build a gitignore-aware tree plus key manifests, entrypoints, and symbols."""
    repo_root = Path(repo_path)
    if not repo_root.exists():
        return "Repo path does not exist."

    files = [rel for rel in list_repo_files(str(repo_root)) if not _is_skipped(rel)]
    files.sort()

    parts = ["Repository map:"]
    tree_lines = files[:80]
    if tree_lines:
        parts.append("Files:")
        parts.extend(f"- {rel}" for rel in tree_lines)
        if len(files) > 80:
            parts.append(f"- ... {len(files) - 80} more files")

    key_files = [rel for rel in files if Path(rel).name in MANIFEST_NAMES or rel in MANIFEST_NAMES]
    source_files = [
        rel for rel in files
        if Path(rel).suffix.lower() in {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java"}
    ]
    prioritized = []
    for rel in key_files + source_files:
        if rel not in prioritized:
            prioritized.append(rel)

    parts.append("Key files and symbols:")
    for rel in prioritized[:25]:
        path = repo_root / rel
        snippet = _read_text(path, FILE_SNIPPET_LIMIT)
        if not snippet:
            continue
        parts.append(f"--- {rel} ---")
        if path.suffix.lower() == ".py":
            symbols = _python_symbols(snippet)
        else:
            symbols = _generic_symbols(snippet)
        if symbols:
            parts.append("symbols: " + "; ".join(symbols[:8]))
        preview = "\n".join(snippet.splitlines()[:12])
        parts.append(preview)
        current = "\n".join(parts)
        if len(current) >= char_limit:
            parts.append("... [repo map truncated]")
            break

    summary = "\n".join(parts)
    if len(summary) > char_limit:
        return summary[:char_limit] + "\n... [truncated]"
    return summary


def read_repo_structure(repo_path: str) -> str:
    """Walk the repo and return filename snippets within a size budget."""
    return build_repo_map(repo_path, char_limit=4000)


def get_key_files(repo_path: str) -> str:
    """Return contents of key files like README or main entry points."""
    repo_root = Path(repo_path)
    summary_parts = []
    for name in sorted(MANIFEST_NAMES):
        file_path = repo_root / name
        if file_path.exists():
            content = _read_text(file_path, 2000)
            if content:
                summary_parts.append(f"=== KEY FILE: {name} ===\n{content}\n")
    return "\n".join(summary_parts)


def summarise_for_prompt(repo_path: str) -> str:
    """Combine structure and key files into a single string for AI injection."""
    structure = build_repo_map(repo_path)
    key_files = get_key_files(repo_path)
    summary = f"CODEBASE ARCHITECTURE SUMMARY:\n\n{key_files}\n\nFILE STRUCTURE SNIPPETS:\n{structure}"
    if len(summary) > MAP_CHAR_LIMIT + 2000:
        return summary[: MAP_CHAR_LIMIT + 2000] + "\n... [truncated]"
    return summary


if __name__ == "__main__":
    current_dir = os.getcwd()
    summary = summarise_for_prompt(current_dir)
    print(summary[:1000] + "...")
    print(f"\nTotal summary length: {len(summary)} chars")
