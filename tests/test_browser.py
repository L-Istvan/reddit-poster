"""Real Chromium, synthetic HTML, no Reddit requests or publications."""

from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs

from reddit_poster import PosterError, post_text, preview_text
from reddit_poster.poster import browser_page, receipt_path


FORM = '''<!doctype html><html><body class="loggedin">
<form id="newlink" action="/r/test/comments/abc123/title/" method="POST">
<textarea name="title"></textarea><textarea name="text"></textarea>
<input name="sr" value="test"><button type="submit" name="submit">submit</button>
</form></body></html>'''


@unittest.skipUnless(os.getenv("REDDIT_POSTER_BROWSER_TESTS") == "1", "Opt-in Chromium tests")
class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.session = self.root / "session.json"
        self.session.write_text(json.dumps({"cookies": [], "origins": []}))
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.page = stack.enter_context(browser_page(self.session, headless=True, timeout_ms=2_000))
        self.requests = []
        self.form = FORM
        self.form_status = 200
        self.post_page = '<html><body><div class="thing link self" data-fullname="t3_abc123"><a class="title">Title</a></div></body></html>'

        def respond(route):
            request = route.request
            self.requests.append(request)
            if "/submit" in request.url:
                route.fulfill(status=self.form_status, content_type="text/html", body=self.form)
            else:
                route.fulfill(status=200, content_type="text/html", body=self.post_page)

        self.page.context.route("**/*", respond)
        from unittest.mock import patch

        @contextmanager
        def local_page(*args, **kwargs):
            yield self.page

        self.patch = patch("reddit_poster.poster.browser_page", side_effect=local_page)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.options = {"subreddit": "test", "state_dir": self.root, "timeout_ms": 2_000}

    def test_actual_browser_form_submission_and_offline_receipt_reuse(self):
        self.form = FORM.replace('<button', '<button type="submit" disabled>Other</button><button', 1)
        url = post_text("Title", "Magyar\n\nhttps://videa.hu/test", **self.options)
        self.assertEqual(url, "https://www.reddit.com/r/test/comments/abc123/")
        submissions = [request for request in self.requests if request.method == "POST"]
        self.assertEqual(len(submissions), 1)
        self.assertEqual(parse_qs(submissions[0].post_data)["text"][0].replace("\r\n", "\n"),
                         "Magyar\n\nhttps://videa.hu/test")
        count = len(self.requests)
        self.assertEqual(post_text("Title", "Magyar\n\nhttps://videa.hu/test", **self.options), url)
        self.assertEqual(len(self.requests), count)

    def test_actual_preview_fills_without_submitting(self):
        self.form = FORM.replace('name="submit"', 'name="submit" disabled')
        preview_text("Title", "Body", subreddit="test", headless=True)
        self.assertEqual(self.page.locator('[name="title"]').input_value(), "Title")
        self.assertEqual(self.page.locator('[name="text"]').input_value(), "Body")
        self.assertFalse(any(request.method == "POST" for request in self.requests))

    def test_disabled_submit_button_blocks_post(self):
        self.form = FORM.replace('name="submit"', 'name="submit" disabled')
        with self.assertRaisesRegex(PosterError, "le van tiltva"):
            post_text("Title", "Body", **self.options)
        self.assertFalse(receipt_path("Title", "Body", "test", self.root).exists())
        self.assertFalse(any(request.method == "POST" for request in self.requests))

    def test_expired_login_does_not_submit(self):
        self.form = FORM.replace('class="loggedin"', '')
        with self.assertRaisesRegex(PosterError, "bejelentkezés.*várt Reddit-oldal, HTTP 200"):
            post_text("Title", "Body", **self.options)
        self.assertFalse(receipt_path("Title", "Body", "test", self.root).exists())
        self.assertFalse(any(request.method == "POST" for request in self.requests))

    def test_forbidden_form_reports_access_denial(self):
        self.form_status = 403
        with self.assertRaisesRegex(PosterError, "megtagadta.*HTTP 403"):
            post_text("Title", "Body", **self.options)
        self.assertFalse(receipt_path("Title", "Body", "test", self.root).exists())
        self.assertFalse(any(request.method == "POST" for request in self.requests))

    def test_missing_post_confirmation_blocks_retry(self):
        self.post_page = "<html><body>Access denied</body></html>"
        with self.assertRaisesRegex(PosterError, "bizonytalan"):
            post_text("Title", "Body", **self.options)
        with self.assertRaisesRegex(PosterError, "nem posztolok újra"):
            post_text("Title", "Body", **self.options)
        self.assertEqual(sum(request.method == "POST" for request in self.requests), 1)

    def test_wrong_subreddit_field_does_not_submit(self):
        self.form = FORM.replace('value="test"', 'value="other"')
        with self.assertRaisesRegex(PosterError, "célközössége"):
            post_text("Title", "Body", **self.options)
        self.assertFalse(any(request.method == "POST" for request in self.requests))

    def test_visible_captcha_does_not_submit(self):
        self.form = FORM.replace('</form>', '<div class="g-recaptcha">Human check</div></form>')
        with self.assertRaisesRegex(PosterError, "CAPTCHA"):
            post_text("Title", "Body", **self.options)
        self.assertFalse(any(request.method == "POST" for request in self.requests))
