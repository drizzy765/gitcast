import re
import subprocess
import sys
import time
import webbrowser
from importlib.metadata import PackageNotFoundError, version

import httpx

from api.analytics import track
from config import settings
from publisher.clipboard import copy_to_clipboard


API_ROOT = "https://api.github.com"
API_VERSION = "2022-11-28"

_HTTPS_REMOTE = re.compile(
    r"^https?://(?:[^@/]+@)?github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$",
    re.IGNORECASE,
)
_SSH_REMOTE = re.compile(
    r"^git@github\.com:([^/]+)/([^/]+?)(?:\.git)?$",
    re.IGNORECASE,
)
_SSH_URL_REMOTE = re.compile(
    r"^ssh://(?:git@)?github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$",
    re.IGNORECASE,
)


class GitHubLocalError(Exception):
    """A local git or input problem. Safe to show to the user."""


def is_configured() -> bool:
    return bool((settings.GITHUB_TOKEN or "").strip())


def _user_agent() -> str:
    try:
        return f"gitcast/{version('gitcast')}"
    except PackageNotFoundError:
        return "gitcast/development"


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {settings.GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": _user_agent(),
    }


def parse_github_remote(url: str):
    """Return (owner, repo) for a GitHub origin URL."""
    remote = (url or "").strip()
    for pattern in (_HTTPS_REMOTE, _SSH_REMOTE, _SSH_URL_REMOTE):
        match = pattern.match(remote)
        if match:
            return match.group(1), match.group(2)
    raise GitHubLocalError("Origin is not a GitHub repository.")


def _run_git(cwd: str, args: list):
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd or None,
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except FileNotFoundError:
        raise GitHubLocalError("git is not installed or not on PATH.")
    except subprocess.TimeoutExpired:
        raise GitHubLocalError("git timed out while reading the repository.")


def resolve_github_remote(cwd: str):
    result = _run_git(cwd, ["remote", "get-url", "origin"])
    if result.returncode != 0 or not result.stdout.strip():
        raise GitHubLocalError("No origin remote found for this project.")
    return parse_github_remote(result.stdout.strip())


def current_branch(cwd: str) -> str:
    result = _run_git(cwd, ["branch", "--show-current"])
    if result.returncode != 0:
        raise GitHubLocalError("Could not read the current git branch.")
    branch = result.stdout.strip()
    if not branch:
        raise GitHubLocalError("Detached HEAD. Check out a branch before posting to GitHub.")
    return branch


def _working_directory(working_dir: str) -> str:
    if working_dir and str(working_dir).strip():
        return str(working_dir).strip()
    from core.capture import detect_working_directory
    return detect_working_directory()


def _error_message(response) -> str:
    status = response.status_code
    if status == 401:
        return "GitHub token was rejected. Create a new fine-grained PAT and update GITHUB_TOKEN."
    if status == 403:
        return "Token needs Pull requests: Read and write on this repository."
    if status == 404:
        return "Repository or PR not found. Check the remote and token repo access."
    if status == 422:
        try:
            message = response.json().get("message")
        except Exception:
            message = ""
        return message or "GitHub rejected the request."
    return f"GitHub request failed ({status})."


def _retry_delay(response) -> float:
    retry_after = response.headers.get("Retry-After", "")
    if str(retry_after).isdigit():
        return float(retry_after)
    reset = response.headers.get("x-ratelimit-reset", "")
    if str(reset).isdigit():
        return max(0.0, float(reset) - time.time())
    return 1.0


def _get_with_retry(client, url: str, params: dict):
    response = client.get(url, params=params, headers=_headers())
    if response.status_code == 429 or response.status_code >= 500:
        time.sleep(_retry_delay(response))
        response = client.get(url, params=params, headers=_headers())
    return response


def find_open_pr(owner: str, repo: str, branch: str, client=None):
    """Return the first open pull request for this branch, or None."""
    owns_client = client is None
    client = client or httpx.Client(timeout=20.0)
    try:
        response = _get_with_retry(
            client,
            f"{API_ROOT}/repos/{owner}/{repo}/pulls",
            {"head": f"{owner}:{branch}", "state": "open"},
        )
        if response.status_code == 200:
            pulls = response.json() or []
            return pulls[0] if pulls else None
        raise GitHubLocalError(_error_message(response))
    except httpx.TimeoutException:
        raise GitHubLocalError("GitHub did not respond in time.")
    except httpx.HTTPError:
        raise GitHubLocalError("Could not reach GitHub.")
    finally:
        if owns_client:
            client.close()


def _fallback(post_text: str, error: str, compare_url: str = "") -> dict:
    copied = copy_to_clipboard(post_text)
    if compare_url:
        try:
            webbrowser.open(compare_url)
        except Exception as exc:
            print(f"[Publisher] Could not open compare URL: {exc}")
    message = error
    if not copied.get("success") and copied.get("error"):
        message = f"{error} Clipboard: {copied['error']}"
    print(f"[Publisher] GitHub fallback — {message}")
    track("post_published", {"platform": "github", "used_fallback": True})
    result = {
        "success": bool(copied.get("success")),
        "fallback": True,
        "error": message,
        "method": copied.get("method", "clipboard"),
    }
    if compare_url:
        result["compare_url"] = compare_url
    return result


def github_status(working_dir: str = "") -> dict:
    """Describe token and open-PR state for the dashboard button."""
    empty = {
        "configured": False,
        "owner": None,
        "repo": None,
        "branch": None,
        "pr_number": None,
        "pr_url": None,
    }
    if not is_configured():
        return empty
    try:
        cwd = _working_directory(working_dir)
        owner, repo = resolve_github_remote(cwd)
        branch = current_branch(cwd)
        pull = find_open_pr(owner, repo, branch)
        return {
            "configured": True,
            "owner": owner,
            "repo": repo,
            "branch": branch,
            "pr_number": pull.get("number") if pull else None,
            "pr_url": pull.get("html_url") if pull else None,
        }
    except GitHubLocalError as exc:
        return {
            "configured": True,
            "owner": None,
            "repo": None,
            "branch": None,
            "pr_number": None,
            "pr_url": None,
            "error": str(exc),
        }


def publish_pr_description(post_text: str, working_dir: str = "", action: str = "comment") -> dict:
    """
    Comment on the open PR for this branch, or replace its body.
    Falls back to the clipboard when GitHub cannot accept the post.
    """
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", post_text or "").strip()[:65000]
    chosen = (action or "comment").strip()
    if chosen not in {"comment", "replace_body"}:
        return _fallback(text, "Unknown GitHub action. Use comment or replace_body.")
    if not text:
        return _fallback(text, "PR description is empty.")
    if not is_configured():
        print("[Publisher] GitHub token missing — falling back to clipboard.")
        return _fallback(text, "GITHUB_TOKEN is not set. Add it with gitcast --setup.")

    try:
        cwd = _working_directory(working_dir)
        owner, repo = resolve_github_remote(cwd)
        branch = current_branch(cwd)
        compare_url = f"https://github.com/{owner}/{repo}/compare/{branch}?expand=1"
        with httpx.Client(timeout=20.0) as client:
            pull = find_open_pr(owner, repo, branch, client=client)
            if not pull:
                return _fallback(text, "No open pull request for this branch.", compare_url)

            number = pull.get("number")
            pr_url = pull.get("html_url") or f"https://github.com/{owner}/{repo}/pull/{number}"
            if chosen == "replace_body":
                response = client.patch(
                    f"{API_ROOT}/repos/{owner}/{repo}/pulls/{number}",
                    headers=_headers(),
                    json={"body": text},
                )
                if response.status_code not in {200, 201}:
                    return _fallback(text, _error_message(response))
                print(f"[Publisher] PR body updated — {pr_url}")
                track("post_published", {"platform": "github", "used_fallback": False})
                return {
                    "success": True,
                    "fallback": False,
                    "action": "replace_body",
                    "pr_url": response.json().get("html_url") or pr_url,
                    "pr_number": number,
                    "comment_url": "",
                }

            response = client.post(
                f"{API_ROOT}/repos/{owner}/{repo}/issues/{number}/comments",
                headers=_headers(),
                json={"body": text},
            )
            if response.status_code not in {200, 201}:
                return _fallback(text, _error_message(response))
            comment_url = response.json().get("html_url", "")
            print(f"[Publisher] PR comment posted — {comment_url or pr_url}")
            track("post_published", {"platform": "github", "used_fallback": False})
            return {
                "success": True,
                "fallback": False,
                "action": "comment",
                "pr_url": pr_url,
                "pr_number": number,
                "comment_url": comment_url,
            }
    except GitHubLocalError as exc:
        return _fallback(text, str(exc))
    except httpx.TimeoutException:
        return _fallback(text, "GitHub did not respond in time.")
    except httpx.HTTPError:
        return _fallback(text, "Could not reach GitHub.")
