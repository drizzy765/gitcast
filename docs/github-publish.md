# GitHub PR publish

Gitcast can post the PR description on the `[PR_DESC]` tab to the open pull request for your current branch. This runs on your machine. A public website is not required.

## Create a token

1. Open [fine-grained personal access tokens](https://github.com/settings/personal-access-tokens).
2. Limit the token to the repositories you will publish to.
3. Grant:
   - Metadata: Read-only
   - Pull requests: Read and write
4. Do not grant Contents, Administration, or Workflows for this feature.
5. Run `gitcast --setup` and set `GITHUB_TOKEN` in the env file it opens (usually `~/.gitcast/.env`).

`gitcast doctor` prints `GitHub PR publish: OK` when the token is set, and `TOKEN MISSING (optional)` when it is empty. Gitcast still generates posts without it.

Classic `ghp_` tokens are accepted. Prefer a fine-grained `github_pat_` token.

## What the two actions do

Gitcast reads `origin` and the current branch from the captured project.

- **Comment** is the primary button. It posts the markdown as a comment on the open pull request. It does not overwrite a description you already wrote.
- **Replace PR body** is a separate control. It replaces the pull request description with the generated markdown.

If there is no token, Gitcast copies the markdown. If a token is set and the branch has no open pull request, Gitcast copies the markdown and opens the GitHub compare page. API errors also copy the markdown and show a short message.

Local screenshot paths are not sent to GitHub. Use **Copy with images** when you want those references on the clipboard.

## Permissions the requests use

Authenticated calls go to `https://api.github.com` with your token:

- List open pull requests for the branch
- Create a comment
- Update the pull request body when you choose replace
