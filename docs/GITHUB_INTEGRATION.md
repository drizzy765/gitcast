# GitCast GitHub API Integration Plan

This is an implementation plan only. It does not change the [drizzy765/gitcast](https://github.com/drizzy765/gitcast) repo and should not be pushed there until you implement it yourself.

**Goal:** add a small, real GitHub API feature so GitCast qualifies for the [GitHub Developer Program](https://docs.github.com/en/integrations/concepts/github-developer-program). Requirements: an integration in production or development that uses the GitHub API, plus a support email (`agorotimilehin05@gmail.com`).

**Repo snapshot used for this plan:** public repo `drizzy765/gitcast`, default branch `main`, PyPI package version `1.0.40` (from `setup.py`). Last push observed: 16 October 2026. Companion repo `drizzy765/gitcast-api` is the hosted generation backend (`GITCAST_API_URL`, default `https://gitcast-api.onrender.com`) and is **not** the place for this feature.

---

## 1. What GitCast does today

GitCast is a local Python 3.10+ developer tool: press a global hotkey (`Ctrl+Shift+P` or `Ctrl+Alt+S`) or run `gitcast "a thought"`, and it captures a screenshot plus the local `git diff`, generates several post formats, and lets you review them in a dashboard at `http://localhost:8000`.

The current flow, from the README and source:

1. `cli/gitcast.py:main()` starts the FastAPI server (`api/server.py:start_server`) and the system tray / hotkey listener.
2. `core/trigger.py:_run_trigger()` calls `core.capture.detect_working_directory()`, `core.project_reader.read_project_context(working_dir)`, and `core.capture.run_capture()`.
3. `core.capture.get_git_diff()` runs local git only (`git diff HEAD`, then staged, then `HEAD~1..HEAD`). It does **not** call the GitHub API.
4. `core.project_reader.read_project_context()` reads the local README, package manifests, and `git log`. It notices a `.github` folder as a "GitHub Actions CI" stack signal, but never talks to GitHub.
5. `ai.generator.generate_posts()` produces several formats from `storage/data/prompts.json`, including `pr_generator` ("PR Description") — a markdown PR body with What / Why / How / Testing / Notes for reviewer, written "for GitHub".
6. Publishing today is Twitter-only: `POST /api/publish` in `api/routes.py` (`publish()`) calls `publisher.twitter.publish_post()`, which uses tweepy. If keys are missing, it falls back to `publisher.clipboard.open_x_compose()`.
7. In `web/index.html`, `handlePrimaryAction()` posts to `/api/publish` only for the `deep_tech` and `quick_win` tabs. On the `pr_generator` tab, `updatePreview()` labels the button `[COPY_MARKDOWN ↗]` and the click just copies text (`copyContent()` / `copyPRWithImages()`). The PR description never leaves the clipboard.

**Existing GitHub-looking code that is not an API integration:**

- `GET /auth/github` in `api/auth_routes.py:github_login()` is a stub that raises `OAuth authentication is disabled in PyPI package`. The dashboard still has `window.location.href = '/auth/github'` for GitCast account login. Do **not** reuse this route for publishing.
- Repo metadata, README links, and `setup.py` project URLs point at GitHub. That is documentation, not an API integration.

There is no `PyGithub`, Octokit, `api.github.com`, or `GITHUB_TOKEN` usage in the current tree. `.env.example` has Twitter and AI keys only. `httpx` is already in `requirements.txt` and is used by the CLI and cloud client.

---

## 2. Chosen integration and why

**Feature: "Post this PR description to GitHub."**

When the user is on the `[PR_DESC]` tab and has a generated description, GitCast should:

1. Resolve the current project's GitHub `owner/repo` and branch from local git (the same `working_dir` already used by capture).
2. Look up an open pull request for that branch with the GitHub REST API.
3. On click, **comment** the generated markdown on that PR (safe default — it will not overwrite a description the user already wrote).
4. Offer a second, explicit action: **replace the PR body** with the generated description.
5. If no token is set, or no open PR exists, fall back to clipboard (same idea as Twitter) and, when possible, open the GitHub compare URL in the browser.

**Why this, and not the other options:**

| Option | Verdict |
|---|---|
| Read commits/issues/README via the API | Redundant. GitCast already reads the local diff, README, and `git log`. |
| Create a new issue from a capture | Unnatural. Captures are about a change in progress, not a bug report. |
| Publish a GitHub Release | Too heavy and easy to misuse (tags, changelogs, assets). |
| Package as a GitHub Action | Useful later, but GitCast is a local desktop/CLI tool. An Action would be a second product. |
| Auto-open a new PR | Tempting, but it requires the branch to already be pushed and can surprise the user. Leave this as a later optional step. |
| **Comment / update the open PR for this branch** | Fits the existing `pr_generator` format, mirrors `publisher/twitter.py`, and is a real, easy-to-explain GitHub API write. |

This is enough for the Developer Program: the tool calls the GitHub API in development (and in production once you ship a PyPI release). A public website is not required.

---

## 3. Architecture

Keep the Twitter publish path unchanged. Add a parallel GitHub publisher and two small API endpoints. Pass the captured project's `working_dir` into the GitHub path so GitCast never inspects its own install directory by accident (`detect_working_directory()` already exists for this reason).

```text
[PR_DESC tab in web/index.html]
        │
        │  GET  /api/github/status   → resolve repo + open PR (for the button label)
        │  POST /api/publish/github  → comment or update PR body
        ▼
api/routes.py  (new handlers, next to publish())
        │
        ▼
publisher/github.py  (new, same shape as publisher/twitter.py)
        │
        ├── resolve_github_remote(cwd)     local git: origin URL → owner/repo
        ├── current_branch(cwd)            local git: branch --show-current
        ├── find_open_pr(owner, repo, branch)   GET /repos/{owner}/{repo}/pulls
        ├── comment_on_pr(...)                  POST /repos/.../issues/{n}/comments
        └── update_pr_body(...)                 PATCH /repos/.../pulls/{n}
```

### Files to add

- `publisher/github.py` — token check, remote/branch helpers, REST calls, publish function.
- `tests/test_github_publisher.py` — unit tests with a mocked HTTP client.
- `docs/github-publish.md` — user-facing setup guide.

### Files to change

- `config/settings.py` — load `GITHUB_TOKEN` (and reload it in `reload_api_keys()`).
- `.env.example` and `cli/.env.example` — document `GITHUB_TOKEN=`.
- `api/routes.py` — `GitHubPublishRequest`, `GET /github/status`, `POST /publish/github`; extend `get_ai_keys_status()` or add a github flag; add a GitHub entry to `KEY_GUIDE` or a short sibling guide.
- `api/validators.py` — accept fine-grained (`github_pat_`) and classic (`ghp_`) token prefixes in `validate_api_key()`.
- `web/index.html` — on the `pr_generator` tab, change the primary button from `[COPY_MARKDOWN ↗]` to `[POST_TO_GITHUB ↗]`, call `/api/publish/github`, keep copy as the secondary control (`pr-copy-section` already exists).
- `cli/gitcast.py:_run_doctor()` — report whether a GitHub token is configured (today it only mentions Twitter).
- `README.md`, `docs/api-keys.md`, `docs/post-formats.md`, `docs/dashboard.md`, `docs/changelog.md`, `mint.json` — see section 8.
- `requirements.txt` — no new dependency if you use `httpx` (already listed as `httpx>=0.27.0`). Optional: `PyGithub` if you prefer an official SDK; it is not required.

Do not hook this into `gitcast-api`. That service generates text in the cloud and has no access to the user's local repo or GitHub token, which should stay on the machine in `~/.gitcast/.env`.

---

## 4. Auth

Use a **fine-grained personal access token** stored only in an environment variable. Never commit it. `.gitignore` already ignores `.env`.

1. User creates a fine-grained PAT at [GitHub token settings](https://github.com/settings/personal-access-tokens).
2. Resource access: only the repositories they will publish PR descriptions to.
3. Repository permissions:
   - **Metadata:** Read-only (required).
   - **Pull requests:** Read and write (list PRs, comment, update body).
   - Do **not** request Contents, Administration, or Workflows for this feature.
4. Store it as `GITHUB_TOKEN` in the same env file `gitcast --setup` already opens (`config.settings.get_active_env_path()`, typically `~/.gitcast/.env`).
5. Load it like the Twitter keys in `config/settings.py`. Reload it inside `reload_api_keys()` so a dashboard save takes effect without restarting, the same way BYOK keys already work via `_reload_key_runtime()`.

Classic PATs (`ghp_...`) can be accepted as a fallback, but do not recommend the broad `repo` scope. Prefer fine-grained tokens (`github_pat_...`).

Send the token only as `Authorization: Bearer <token>` to `https://api.github.com`. Also send `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, and a descriptive `User-Agent` such as `gitcast/1.0.40`. Never log the raw token. Existing `storage.key_manager.mask_key()` can be reused for previews.

**Optional later:** a GitHub App with user-to-server tokens would avoid long-lived PATs and is a better production story. It is more OAuth surface area than you need for the Developer Program. Ship the PAT path first.

**Do not** wire this to `/auth/github`. That route is disabled cloud-login OAuth, not repo access.

---

## 5. Step-by-step implementation

Do these in order. Each step is small enough to implement and explain without relying on generated code you cannot defend.

### Step 1 — Load the token

In `config/settings.py`, next to the Twitter constants:

```python
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
```

Reload it in `reload_api_keys()`, and add `"github_token": bool(GITHUB_TOKEN)` to `validate_api_keys()`. Keep `missing_api_keys()` Twitter-only so `/health`'s `publishing_ready` still means "ready to post to X", or introduce a separate `github_publishing_ready` flag. Do not silently change the meaning of the existing health field (tests in `tests/test_routes_integration.py` assert `publishing_ready` exists).

Add to `.env.example`:

```bash
# GitHub fine-grained PAT — used to comment on or update the open PR
# for the current branch. Never commit this value.
# Permissions: Pull requests (read/write), Metadata (read).
GITHUB_TOKEN=
```

### Step 2 — Resolve owner, repo, and branch from local git

Add helpers in `publisher/github.py` (or a thin git helper used only by that module). Use the captured `working_dir`.

```python
import re
import subprocess
from pathlib import Path

def _run_git(args: list[str], cwd: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=5,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git command failed")
    return result.stdout.strip()


def current_branch(cwd: str) -> str:
    return _run_git(["branch", "--show-current"], cwd)


def resolve_github_remote(cwd: str, remote: str = "origin") -> tuple[str, str]:
    """Parse owner/repo from a git remote URL. Supports HTTPS and SSH."""
    url = _run_git(["remote", "get-url", remote], cwd)
    url = url.removesuffix(".git")
    patterns = [
        r"github\.com[:/](?P<owner>[^/]+)/(?P<repo>[^/]+)$",
        r"github\.com[:/](?P<owner>[^/]+)/(?P<repo>[^/]+)/$",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group("owner"), match.group("repo")
    raise RuntimeError(f"origin is not a GitHub remote: {url}")
```

Handle at least:

- `https://github.com/drizzy765/gitcast.git`
- `git@github.com:drizzy765/gitcast.git`
- `ssh://git@github.com/drizzy765/gitcast.git`

If `origin` is missing or is not GitHub (GitLab, etc.), return a clear error and fall back to clipboard. Do not guess.

### Step 3 — Talk to the GitHub REST API with httpx

Prefer **plain REST via httpx**. It is already a dependency, stays easy to explain, and matches `cli/gitcast.py` and `core/cloud_client.py`. PyGithub is optional later if the client grows.

```python
import os
import httpx
from config.settings import GITHUB_TOKEN

API = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "gitcast/1.0.40"


def is_configured() -> bool:
    return bool((GITHUB_TOKEN or os.getenv("GITHUB_TOKEN") or "").strip())


def _headers() -> dict:
    token = (GITHUB_TOKEN or os.getenv("GITHUB_TOKEN") or "").strip()
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": USER_AGENT,
    }


def find_open_pr(owner: str, repo: str, branch: str, head_owner: str | None = None) -> dict | None:
    """Return the first open PR for owner:branch, or None."""
    head = f"{head_owner or owner}:{branch}"
    with httpx.Client(timeout=15.0) as client:
        response = client.get(
            f"{API}/repos/{owner}/{repo}/pulls",
            headers=_headers(),
            params={"state": "open", "head": head, "per_page": 1},
        )
        _raise_for_github(response)
        items = response.json()
        return items[0] if items else None


def comment_on_pr(owner: str, repo: str, number: int, body: str) -> dict:
    with httpx.Client(timeout=15.0) as client:
        response = client.post(
            f"{API}/repos/{owner}/{repo}/issues/{number}/comments",
            headers=_headers(),
            json={"body": body},
        )
        _raise_for_github(response)
        return response.json()


def update_pr_body(owner: str, repo: str, number: int, body: str) -> dict:
    with httpx.Client(timeout=15.0) as client:
        response = client.patch(
            f"{API}/repos/{owner}/{repo}/pulls/{number}",
            headers=_headers(),
            json={"body": body},
        )
        _raise_for_github(response)
        return response.json()
```

Use the Issues comments endpoint for PR comments (`POST /repos/{owner}/{repo}/issues/{issue_number}/comments`). That is the official way to comment on a pull request's conversation.

### Step 4 — One publish function, Twitter-style

```python
import webbrowser
from publisher.clipboard import copy_to_clipboard
from api.analytics import track

def publish_pr_description(
    post_text: str,
    working_dir: str,
    action: str = "comment",  # "comment" | "replace_body"
) -> dict:
    if not post_text.strip():
        return {"success": False, "error": "PR description is empty"}

    if not is_configured():
        copy_to_clipboard(post_text)
        track("post_published", {"platform": "github", "used_fallback": True, "reason": "no_token"})
        return {
            "success": True,
            "fallback": True,
            "method": "clipboard",
            "error": "GITHUB_TOKEN is not set. Ran gitcast --setup and added a fine-grained PAT.",
        }

    try:
        owner, repo = resolve_github_remote(working_dir)
        branch = current_branch(working_dir)
        pr = find_open_pr(owner, repo, branch)
        if not pr:
            copy_to_clipboard(post_text)
            compare_url = f"https://github.com/{owner}/{repo}/compare/{branch}?expand=1"
            webbrowser.open(compare_url)
            track("post_published", {"platform": "github", "used_fallback": True, "reason": "no_open_pr"})
            return {
                "success": True,
                "fallback": True,
                "method": "clipboard",
                "compare_url": compare_url,
                "owner": owner,
                "repo": repo,
                "branch": branch,
                "error": f"No open PR for {owner}/{repo} branch '{branch}'. Markdown copied; compare page opened.",
            }

        number = pr["number"]
        if action == "replace_body":
            data = update_pr_body(owner, repo, number, post_text)
        else:
            data = comment_on_pr(owner, repo, number, post_text)

        html_url = data.get("html_url") or pr.get("html_url")
        track("post_published", {"platform": "github", "used_fallback": False, "action": action})
        return {
            "success": True,
            "fallback": False,
            "action": action,
            "pr_number": number,
            "pr_url": pr.get("html_url"),
            "comment_url": html_url,
            "owner": owner,
            "repo": repo,
            "branch": branch,
        }
    except Exception as exc:
        copy_to_clipboard(post_text)
        track("post_published", {"platform": "github", "used_fallback": True, "reason": "error"})
        return {"success": True, "fallback": True, "method": "clipboard", "error": str(exc)}
```

Default `action="comment"` on purpose. Replacing the PR body should require an explicit choice in the UI.

### Step 5 — Wire the API routes

In `api/routes.py`, leave `POST /publish` as Twitter-only. Add:

```python
class GitHubPublishRequest(BaseModel):
    post_text: str
    format_key: Optional[str] = "pr_generator"
    working_dir: Optional[str] = ""
    action: Optional[str] = "comment"  # "comment" | "replace_body"


class GitHubStatusRequest(BaseModel):
    working_dir: Optional[str] = ""
```

```python
@router.get("/github/status")
def github_status(working_dir: Optional[str] = None, user_id: str = Depends(get_current_user)):
    from publisher.github import is_configured, resolve_github_remote, current_branch, find_open_pr
    from core.capture import detect_working_directory

    cwd = working_dir or detect_working_directory()
    if not is_configured():
        return {"configured": False, "cwd": cwd}
    try:
        owner, repo = resolve_github_remote(cwd)
        branch = current_branch(cwd)
        pr = find_open_pr(owner, repo, branch)
        return {
            "configured": True,
            "cwd": cwd,
            "owner": owner,
            "repo": repo,
            "branch": branch,
            "pr_number": pr["number"] if pr else None,
            "pr_url": pr.get("html_url") if pr else None,
            "pr_title": pr.get("title") if pr else None,
        }
    except Exception as exc:
        return {"configured": True, "cwd": cwd, "error": str(exc)}


@router.post("/publish/github")
@limiter.limit("10/minute")
async def publish_github(request: Request, body: GitHubPublishRequest, user_id: str = Depends(get_current_user)):
    from publisher.github import publish_pr_description
    from core.capture import detect_working_directory

    action = body.action if body.action in {"comment", "replace_body"} else "comment"
    cwd = body.working_dir or detect_working_directory()
    post_text = sanitize_text(body.post_text)
    result = await asyncio.to_thread(publish_pr_description, post_text, cwd, action)
    if result.get("success") or result.get("fallback"):
        await safe_save_post({
            "post_text": post_text,
            "format_key": sanitize_text(body.format_key or "pr_generator"),
            "platform": "github",
            "pr_url": result.get("pr_url", ""),
            "comment_url": result.get("comment_url", ""),
            "fallback": bool(result.get("fallback")),
            "user_id": user_id,
        })
    return result
```

Confirm the `/api` prefix mounting in `api/server.py` so the dashboard calls `/api/github/status` and `/api/publish/github` (existing routes already use that prefix).

Optionally extend `POST /keys/update` to accept `provider: "github"` and write `GITHUB_TOKEN` with `set_key()`, after teaching `validate_api_key()` to accept `github_pat_` / `ghp_` prefixes. Until then, `gitcast --setup` (which already opens the env file) is enough.

### Step 6 — Dashboard changes in `web/index.html`

In `updatePreview()`, when `state.tab === 'pr_generator'`:

- If GitHub is configured and an open PR was found, set the primary button to `[POST_TO_PR #N ↗]`.
- If a token is set but no PR is open, use `[COPY_AND_OPEN_COMPARE ↗]`.
- If no token, keep a clear `[SET_GITHUB_TOKEN ↗]` or fall back to `[COPY_MARKDOWN ↗]` with a short hint.

In `handlePrimaryAction()`, add a `pr_generator` branch that POSTs to `/api/publish/github` with `{ post_text, format_key: 'pr_generator', working_dir, action: 'comment' }`. Show a toast with the PR or comment URL on success, or the fallback message on clipboard fallback.

Keep `copyContent()` and `copyPRWithImages()` as secondary actions. Do not send local screenshot paths like `![Screenshot](/storage/...)` to GitHub — those URLs only work on localhost. If you later want images on the PR, upload them through the GitHub API or skip them in v1.

Store `working_dir` on the frontend from the current draft / last capture payload (`GenerateRequest` already has `working_dir`). If it is missing, the server should use `detect_working_directory()`.

A small "Replace PR body instead" control is enough for `action: "replace_body"`. Do not make replace the default.

### Step 7 — CLI doctor and setup

In `cli/gitcast.py:_run_doctor()`, after the Twitter line:

```python
from config.settings import GITHUB_TOKEN
print(f"GitHub PR publish: {'OK' if GITHUB_TOKEN else 'TOKEN MISSING (optional)'}")
if not GITHUB_TOKEN:
    print("  Add GITHUB_TOKEN to your env via gitcast --setup to post PR descriptions to GitHub.")
```

`gitcast --setup` already copies `.env.example` and opens the env file, so once `GITHUB_TOKEN=` is in the example, no new CLI command is required.

---

## 6. Rate limits and error handling

Authenticated REST requests are typically 5,000 per hour per user. This feature makes one or two calls per click (`GET /pulls`, then `POST` comment or `PATCH` pull), so rate limits should not be an issue in normal use. Still handle them cleanly.

Implement `_raise_for_github(response)` to turn status codes into short, user-facing errors:

| Status | Meaning | What to tell the user |
|---|---|---|
| 401 | Bad or expired token | "GitHub token was rejected. Create a new fine-grained PAT and update GITHUB_TOKEN." |
| 403 | Missing permission or abuse detection | "Token needs Pull requests: Read and write on this repository." |
| 404 | Repo or PR not found, or token cannot see a private repo | "Repository or PR not found. Check the remote and token repo access." |
| 422 | Validation (empty body, etc.) | Surface GitHub's `message` field. |
| 429 | Rate limited | Sleep / retry once using `Retry-After` or `x-ratelimit-reset`; then fall back to clipboard. |

Also handle local failures: git not found, not a repo, no `origin`, non-GitHub remote, empty branch name (detached HEAD), network timeouts (`httpx.TimeoutException`). In every one of these cases, copy the markdown and return `fallback: True` with a clear `error` string. Never raise an uncaught 500 if clipboard fallback can still help the user.

Do not retry `POST` comment or `PATCH` body blindly — those are not idempotent. Retry only the `GET /pulls` lookup, and only on 429 or transient 5xx.

---

## 7. Testing plan

Follow the existing style in `tests/`: `unittest` plus `unittest.mock` and `fastapi.testclient.TestClient`.

Add `tests/test_github_publisher.py`:

1. **Remote parsing** — HTTPS, SSH, and `ssh://` URLs all yield `("drizzy765", "gitcast")`. A GitLab remote raises a clear error. A trailing `.git` is stripped.
2. **`is_configured()`** — True when `GITHUB_TOKEN` is set, False when empty.
3. **`find_open_pr`** — mock `httpx.Client.get` to return one PR; then an empty list (`None`).
4. **`publish_pr_description` comment path** — mock git helpers and HTTP; assert `POST .../issues/12/comments` is called and the result includes `pr_url`.
5. **No token** — clipboard fallback, no HTTP calls.
6. **No open PR** — clipboard fallback, `compare_url` present, no comment POST.
7. **401 / 429** — fallback with a readable error; 429 honors `Retry-After` on the GET only.

Add route tests to `tests/test_routes_integration.py` (or a new test module):

- `POST /api/publish/github` with a mocked `publish_pr_description` returns the publisher dict.
- `GET /api/github/status` without a token returns `{ "configured": false }`.
- Existing `GET /health` still passes; do not break `publishing_ready`.

Run locally with:

```bash
python -m unittest tests.test_github_publisher tests.test_routes_integration
```

Manual check (after you set a token, on a throwaway branch with an open PR on a repo you own):

1. `gitcast` from that repo, generate a `[PR_DESC]`.
2. Confirm the button shows the PR number from `/api/github/status`.
3. Click comment — the comment appears on the PR.
4. Unset the token and confirm clipboard fallback.
5. On a branch with no PR, confirm the compare page opens and markdown is copied.

Do not run the live API tests against someone else's repository.

---

## 8. README and docs updates

After the code works, document it so the integration is visible for Developer Program registration.

**README.md**

- In Features, add one bullet: GitCast can post the generated PR description to the open pull request for your current branch (comment by default, or replace the PR body).
- In the architecture / publish line, change `1-Click X/Twitter API Publish OR Copy to Clipboard` so it also mentions GitHub PR publish.
- Add a short **Works with GitHub** note and, if you want the official mark, follow [GitHub's logo guidelines](https://github.com/logos).
- Add a Support line:
  - Support: `agorotimilehin05@gmail.com`
  - Issues: https://github.com/drizzy765/gitcast/issues

**`docs/github-publish.md`** (new)

- How to create a fine-grained PAT, which permissions to grant, where to put `GITHUB_TOKEN`, and what the two actions do.
- Note that a website is not required and that this runs locally.

**`docs/api-keys.md`** — add a GitHub PAT section.

**`docs/post-formats.md`** and **`docs/dashboard.md`** — the PR tab can now publish, not only copy.

**`docs/changelog.md`** — record the feature when you ship it.

**`mint.json`** — add `docs/github-publish` under the Features group.

**`cli/gitcast.py` doctor** — as in Step 7.

**Support email:** use `agorotimilehin05@gmail.com` everywhere public. Note: `setup.py` currently has `author_email="agorotimilehi05@gmail.com"` (the `n` in `timilehin` is missing). Fix that typo when you touch packaging, so PyPI and the Developer Program list the same address.

---

## 9. Later options (out of scope for v1)

Only after the comment/update path is shipped and you can explain it:

- Create a draft PR when the branch is already pushed and no PR exists (`POST /repos/{owner}/{repo}/pulls` with `draft: true`). Ask first.
- A GitHub Action that posts a sprint summary onto a release or PR — a separate, still-simple integration.
- A GitHub App instead of a PAT.
- Enrich `read_project_context()` with open issues via the API. Useful, but not required to qualify.

---

## 10. Checklist for registering at https://github.com/developer/register

Do this only after the feature exists in the repo (a development branch is enough; it does not have to be on PyPI yet).

1. [ ] `publisher/github.py` calls `api.github.com` (list PR, comment, and/or update body) and is in the `drizzy765/gitcast` repo.
2. [ ] `GITHUB_TOKEN` is documented in `.env.example` and `docs/github-publish.md`, and is not committed.
3. [ ] You have run the feature once on a real PR of your own (development use counts).
4. [ ] README has a **Works with GitHub** note and the support email `agorotimilehin05@gmail.com`.
5. [ ] You can describe the integration in one sentence: "GitCast posts an AI-generated PR description to the open pull request for your current branch using the GitHub REST API."
6. [ ] Sign in as [drizzy765](https://github.com/drizzy765).
7. [ ] Open [https://github.com/developer/register](https://github.com/developer/register).
8. [ ] Accept the [Registered Developer Agreement](https://docs.github.com/en/site-policy/github-terms/github-registered-developer-agreement).
9. [ ] Enter support email: `agorotimilehin05@gmail.com`.
10. [ ] Point the integration at https://github.com/drizzy765/gitcast (the program allows an integration in development; no marketing site is required).

Program rules, as of the current docs: membership is open to individual developers and companies who have an integration in production or development using the GitHub API, and an email address where GitHub users can contact you for support. See the [GitHub Developer Program docs](https://docs.github.com/en/integrations/concepts/github-developer-program).

---

## Notes / things this plan could not fully verify

- The live README on `main` matches the copy previously audited in `/workspace/audit/readme/drizzy765_gitcast.md` (same size and feature set). If you have uncommitted local changes on your machine, re-check file names before coding.
- `/auth/github` may work differently in a private or older cloud build; in the public PyPI-oriented tree it is explicitly disabled.
- I did not run GitCast, hit the live GitHub API, or modify the repo. The clone used for reading was a throwaway copy under `/tmp`.
