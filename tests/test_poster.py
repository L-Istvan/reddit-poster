from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from reddit_poster import PosterError, post_text, preview_text
from reddit_poster.cli import main
from reddit_poster.poster import confirmed_url, receipt_path, validate_inputs
from reddit_poster.storage import submission_lock, write_json


class PostingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.options = {"subreddit": "test", "state_dir": self.root}
        self.page = MagicMock()
        self.page.url = "https://old.reddit.com/r/test/comments/abc123/my_title/"
        self.page.locator.return_value.locator.return_value.first.inner_text.return_value = "Title"
        self.button = MagicMock()
        self.button.count.return_value = 1
        self.button.is_enabled.return_value = True
        form = MagicMock()
        form.locator.return_value = self.button

        @contextmanager
        def browser(*args, **kwargs):
            yield self.page

        self.browser = patch("reddit_poster.poster.browser_page", side_effect=browser).start()
        self.form = patch("reddit_poster.poster.prepare_form", return_value=form).start()
        self.addCleanup(patch.stopall)

    def test_success_and_restart_reuse_permalink_without_browser(self):
        expected = "https://www.reddit.com/r/test/comments/abc123/"
        self.assertEqual(post_text("Title", "Body", **self.options), expected)
        self.assertEqual(post_text("Title", "Body", **self.options), expected)
        self.browser.assert_called_once()
        self.button.click.assert_called_once()
        receipt = receipt_path("Title", "Body", "test", self.root)
        self.assertEqual(json.loads(receipt.read_text())["status"], "complete")
        self.assertEqual(receipt.stat().st_mode & 0o777, 0o600)

    def test_receipt_exists_before_submit_and_timeout_blocks_retry(self):
        receipt = receipt_path("Title", "Body", "test", self.root)

        def click(**kwargs):
            self.assertEqual(json.loads(receipt.read_text())["status"], "submitting")

        self.button.click.side_effect = click
        self.page.wait_for_url.side_effect = TimeoutError("uncertain response")
        with self.assertRaisesRegex(PosterError, "bizonytalan"):
            post_text("Title", "Body", **self.options)
        with self.assertRaisesRegex(PosterError, "nem posztolok újra"):
            post_text("Title", "Body", **self.options)
        self.button.click.assert_called_once()

    def test_preflight_failure_does_not_mark_as_submitted(self):
        self.form.side_effect = PosterError("login required")
        with self.assertRaisesRegex(PosterError, "login required"):
            post_text("Title", "Body", **self.options)
        self.assertFalse(receipt_path("Title", "Body", "test", self.root).exists())
        self.button.click.assert_not_called()

    def test_wrong_community_or_missing_post_does_not_report_success(self):
        for url, missing in (("https://old.reddit.com/r/other/comments/abc123/title/", False),
                             (self.page.url, True)):
            with self.subTest(url=url, missing=missing), tempfile.TemporaryDirectory() as directory:
                self.page.url = url
                self.page.locator.return_value.wait_for.side_effect = TimeoutError() if missing else None
                with self.assertRaisesRegex(PosterError, "bizonytalan"):
                    post_text("Title", "Body", subreddit="test", state_dir=directory)
                state = json.loads(receipt_path("Title", "Body", "test", directory).read_text())
                self.assertEqual(state["status"], "submitting")

    def test_corrupt_or_incomplete_receipts_never_start_browser(self):
        receipt = receipt_path("Title", "Body", "test", self.root)
        for data in ([], {"status": "complete", "url": "https://example.com/"}, {"status": "submitting"}):
            with self.subTest(data=data):
                write_json(receipt, data)
                with self.assertRaises(PosterError):
                    post_text("Title", "Body", **self.options)
        self.browser.assert_not_called()

    def test_preview_never_submits(self):
        result = preview_text("Title", "Body", subreddit="test", headless=True)
        self.assertEqual(result["status"], "preview")
        self.button.click.assert_not_called()
        self.assertFalse((self.root / "posts").exists())

    def test_invalid_input_fails_before_browser(self):
        for title, text, subreddit in (("", "text", "test"), ("Title\nnext", "text", "test"),
                                       ("x" * 301, "text", "test"), ("Title", " ", "test"),
                                       ("Title", "text", "../../evil")):
            with self.subTest(title=title, subreddit=subreddit), self.assertRaises(ValueError):
                post_text(title, text, subreddit=subreddit, state_dir=self.root)
        self.browser.assert_not_called()

    def test_identity_is_stable_and_content_sensitive(self):
        original = receipt_path("Title", "Body", "test", self.root)
        self.assertEqual(original, receipt_path("Title", "Body", "TEST", self.root))
        self.assertNotEqual(original, receipt_path("Title", "Other", "test", self.root))

    def test_parallel_process_lock_blocks_second_submission(self):
        lock = self.root / "post.lock"
        with submission_lock(lock), self.assertRaisesRegex(PosterError, "másik folyamatban"):
            with submission_lock(lock):
                self.fail("Second worker acquired lock")
        with submission_lock(lock):
            pass

    def test_cli_loads_explicit_env_and_reads_markdown(self):
        text = self.root / "body.md"
        text.write_text("Magyar felirat\n\nhttps://videa.hu/...", encoding="utf-8")
        env = self.root / ".env"
        env.write_text("REDDIT_SUBREDDIT=test\n")
        with patch.dict(os.environ, {}, clear=True), patch("reddit_poster.cli.post_text", return_value=self.page.url) as post, patch("sys.stdout"):
            self.assertEqual(main(["--env-file", str(env), "post", "--title", "Title", "--text-file", str(text)]), 0)
            self.assertEqual(os.environ["REDDIT_SUBREDDIT"], "test")
            self.assertEqual(post.call_args.args[:2], ("Title", text.read_text()))

    def test_cli_failure_has_nonzero_exit_code(self):
        with patch("reddit_poster.cli.post_text", side_effect=PosterError("uncertain")), patch("sys.stderr"):
            self.assertEqual(main(["post", "--title", "Title", "--text", "Body"]), 1)


class URLTests(unittest.TestCase):
    def test_accepts_only_expected_reddit_post_urls(self):
        for url in ("https://evil.example/r/test/comments/abc123/", "https://reddit.com.evil/r/test/comments/abc123/",
                    "https://old.reddit.com/r/other/comments/abc123/", "https://reddit.com/r/test/submit",
                    "https://user@reddit.com/r/test/comments/abc123/", "http://reddit.com/r/test/comments/abc123/"):
            with self.subTest(url=url):
                self.assertIsNone(confirmed_url(url, "test"))
        self.assertEqual(confirmed_url("https://old.reddit.com/r/TEST/comments/abc123/title/", "test"),
                         "https://www.reddit.com/r/test/comments/abc123/")


if __name__ == "__main__":
    unittest.main()
