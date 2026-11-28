import unittest
from unittest.mock import MagicMock, patch

from publisher.github import (
    GitHubLocalError,
    current_branch,
    find_open_pr,
    is_configured,
    parse_github_remote,
    publish_pr_description,
    resolve_github_remote,
)


def _response(status_code, payload=None, headers=None):
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = payload if payload is not None else {}
    response.headers = headers or {}
    return response


class TestGitHubRemote(unittest.TestCase):
    def test_https_ssh_and_ssh_url_parse_owner_and_repo(self):
        cases = [
            "https://github.com/drizzy765/gitcast.git",
            "git@github.com:drizzy765/gitcast.git",
            "ssh://git@github.com/drizzy765/gitcast.git",
        ]
        for url in cases:
            self.assertEqual(parse_github_remote(url), ("drizzy765", "gitcast"))

    def test_gitlab_remote_is_rejected(self):
        with self.assertRaises(GitHubLocalError):
            parse_github_remote("https://gitlab.com/drizzy765/gitcast.git")

    def test_missing_origin_and_detached_head(self):
        missing = MagicMock(returncode=1, stdout="", stderr="no origin")
        with patch("publisher.github._run_git", return_value=missing):
            with self.assertRaises(GitHubLocalError) as raised:
                resolve_github_remote("/tmp/project")
        self.assertIn("origin", str(raised.exception))

        detached = MagicMock(returncode=0, stdout="\n", stderr="")
        with patch("publisher.github._run_git", return_value=detached):
            with self.assertRaises(GitHubLocalError) as raised:
                current_branch("/tmp/project")
        self.assertIn("Detached HEAD", str(raised.exception))

    def test_missing_git_binary(self):
        with patch("publisher.github.subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaises(GitHubLocalError) as raised:
                resolve_github_remote("/tmp/project")
        self.assertIn("git", str(raised.exception).lower())


class TestGitHubConfigured(unittest.TestCase):
    def test_is_configured_follows_token(self):
        with patch("publisher.github.settings.GITHUB_TOKEN", "github_pat_example"):
            self.assertTrue(is_configured())
        with patch("publisher.github.settings.GITHUB_TOKEN", ""):
            self.assertFalse(is_configured())


class TestFindOpenPr(unittest.TestCase):
    def test_returns_first_pull_request(self):
        client = MagicMock()
        client.get.return_value = _response(200, [{"number": 12, "html_url": "https://github.com/o/r/pull/12"}])
        pull = find_open_pr("o", "r", "feature", client=client)
        self.assertEqual(pull["number"], 12)
        params = client.get.call_args.kwargs["params"]
        self.assertEqual(params["head"], "o:feature")
        self.assertEqual(params["state"], "open")

    def test_empty_list_returns_none(self):
        client = MagicMock()
        client.get.return_value = _response(200, [])
        self.assertIsNone(find_open_pr("o", "r", "feature", client=client))


class TestPublishPrDescription(unittest.TestCase):
    def _git(self, owner="drizzy765", repo="gitcast", branch="feature"):
        def run_git(cwd, args):
            if args[:2] == ["remote", "get-url"]:
                return MagicMock(returncode=0, stdout=f"https://github.com/{owner}/{repo}.git")
            if args[:2] == ["branch", "--show-current"]:
                return MagicMock(returncode=0, stdout=f"{branch}\n")
            raise AssertionError(args)
        return run_git

    @patch("publisher.github.track")
    @patch("publisher.github.copy_to_clipboard", return_value={"success": True, "method": "clipboard"})
    @patch("publisher.github.settings.GITHUB_TOKEN", "github_pat_test_token_value")
    @patch("publisher.github.httpx.Client")
    def test_comment_posts_to_issue_comments(self, mock_client_cls, _copy, _track):
        client = MagicMock()
        mock_client_cls.return_value.__enter__.return_value = client
        client.get.return_value = _response(200, [{"number": 12, "html_url": "https://github.com/drizzy765/gitcast/pull/12"}])
        client.post.return_value = _response(201, {"html_url": "https://github.com/drizzy765/gitcast/pull/12#issuecomment-1"})

        with patch("publisher.github._run_git", side_effect=self._git()):
            result = publish_pr_description("What changed", working_dir="/work", action="comment")

        self.assertTrue(result["success"])
        self.assertFalse(result["fallback"])
        self.assertEqual(result["pr_url"], "https://github.com/drizzy765/gitcast/pull/12")
        self.assertIn("issuecomment-1", result["comment_url"])
        posted = client.post.call_args
        self.assertIn("/issues/12/comments", posted.args[0])
        headers = posted.kwargs["headers"]
        self.assertTrue(headers["Authorization"].startswith("Bearer "))
        self.assertEqual(headers["Accept"], "application/vnd.github+json")
        self.assertEqual(headers["X-GitHub-Api-Version"], "2022-11-28")
        self.assertTrue(headers["User-Agent"].startswith("gitcast/"))
        client.patch.assert_not_called()

    @patch("publisher.github.track")
    @patch("publisher.github.copy_to_clipboard", return_value={"success": True, "method": "clipboard"})
    @patch("publisher.github.settings.GITHUB_TOKEN", "github_pat_test_token_value")
    @patch("publisher.github.httpx.Client")
    def test_replace_body_patches_pull_and_does_not_comment(self, mock_client_cls, _copy, _track):
        client = MagicMock()
        mock_client_cls.return_value.__enter__.return_value = client
        client.get.return_value = _response(200, [{"number": 12, "html_url": "https://github.com/drizzy765/gitcast/pull/12"}])
        client.patch.return_value = _response(200, {"html_url": "https://github.com/drizzy765/gitcast/pull/12"})
        with patch("publisher.github._run_git", side_effect=self._git()):
            result = publish_pr_description("What changed", working_dir="/work", action="replace_body")
        self.assertEqual(result["action"], "replace_body")
        self.assertIn("/pulls/12", client.patch.call_args.args[0])
        client.post.assert_not_called()

    @patch("publisher.github.track")
    @patch("publisher.github.copy_to_clipboard", return_value={"success": True, "method": "clipboard"})
    @patch("publisher.github.httpx.Client")
    def test_missing_token_copies_without_http(self, mock_client_cls, copy, _track):
        with patch("publisher.github.settings.GITHUB_TOKEN", ""):
            result = publish_pr_description("What changed", working_dir="/work")
        self.assertTrue(result["fallback"])
        self.assertIn("GITHUB_TOKEN", result["error"])
        mock_client_cls.assert_not_called()
        copy.assert_called_once()

    @patch("publisher.github.webbrowser.open")
    @patch("publisher.github.track")
    @patch("publisher.github.copy_to_clipboard", return_value={"success": True, "method": "clipboard"})
    @patch("publisher.github.settings.GITHUB_TOKEN", "github_pat_test_token_value")
    @patch("publisher.github.httpx.Client")
    def test_no_open_pr_copies_and_returns_compare_url(self, mock_client_cls, _copy, _track, _open):
        client = MagicMock()
        mock_client_cls.return_value.__enter__.return_value = client
        client.get.return_value = _response(200, [])
        with patch("publisher.github._run_git", side_effect=self._git(branch="topic")):
            result = publish_pr_description("What changed", working_dir="/work")
        self.assertTrue(result["fallback"])
        self.assertIn("/compare/topic", result["compare_url"])
        client.post.assert_not_called()

    @patch("publisher.github.time.sleep")
    @patch("publisher.github.track")
    @patch("publisher.github.copy_to_clipboard", return_value={"success": True, "method": "clipboard"})
    @patch("publisher.github.settings.GITHUB_TOKEN", "github_pat_test_token_value")
    def test_rate_limit_retries_get_once_then_falls_back(self, _copy, _track, sleep):
        client = MagicMock()
        limited = _response(429, {"message": "slow down"}, headers={"Retry-After": "2"})
        client.get.return_value = limited
        with patch("publisher.github.httpx.Client") as mock_client_cls:
            mock_client_cls.return_value.__enter__.return_value = client
            with patch("publisher.github._run_git", side_effect=self._git()):
                result = publish_pr_description("What changed", working_dir="/work")
        self.assertTrue(result["fallback"])
        self.assertEqual(client.get.call_count, 2)
        sleep.assert_called_once_with(2.0)
        client.post.assert_not_called()

    @patch("publisher.github.track")
    @patch("publisher.github.copy_to_clipboard", return_value={"success": True, "method": "clipboard"})
    @patch("publisher.github.settings.GITHUB_TOKEN", "github_pat_test_token_value")
    @patch("publisher.github.httpx.Client")
    def test_unauthorized_falls_back_with_readable_error(self, mock_client_cls, _copy, _track):
        client = MagicMock()
        mock_client_cls.return_value.__enter__.return_value = client
        client.get.return_value = _response(401, {"message": "Bad credentials"})
        with patch("publisher.github._run_git", side_effect=self._git()):
            result = publish_pr_description("What changed", working_dir="/work")
        self.assertTrue(result["fallback"])
        self.assertIn("token was rejected", result["error"])
        client.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
