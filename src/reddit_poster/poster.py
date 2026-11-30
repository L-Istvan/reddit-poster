"""Browser-only posting; no scheduler, video handling, or HTTP server."""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from .storage import PosterError, submission_lock, write_json


def session_file(value=None):
    if value is not None or os.getenv("REDDIT_SESSION_PATH"):
        return Path(value or os.environ["REDDIT_SESSION_PATH"]).expanduser()
    config = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config.expanduser() / "reddit-poster/session.json"


def state_directory(value=None):
    if value is not None or os.getenv("REDDIT_STATE_DIR"):
        return Path(value or os.environ["REDDIT_STATE_DIR"]).expanduser()
    state = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
    return state.expanduser() / "reddit-poster"


def validate_inputs(title, text, subreddit):
    subreddit = subreddit if subreddit is not None else os.getenv("REDDIT_SUBREDDIT", "")
    if not isinstance(subreddit, str):
        raise ValueError("A subreddit neve szöveg legyen.")
    subreddit = subreddit.strip().removeprefix("r/")
    if not re.fullmatch(r"[A-Za-z0-9_]{2,21}", subreddit):
        raise ValueError("Adj meg egy subredditnevet a REDDIT_SUBREDDIT beállításban vagy paraméterként.")
    if not isinstance(title, str) or not title.strip() or "\n" in title or "\r" in title:
        raise ValueError("A cím nem lehet üres vagy többsoros.")
    if len(title) > 300:
        raise ValueError("A cím legfeljebb 300 karakter lehet.")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("A szövegtörzs nem lehet üres.")
    return subreddit


def receipt_path(title, text, subreddit, state_dir=None):
    identity = json.dumps([subreddit.lower(), title, text], ensure_ascii=False)
    key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return state_directory(state_dir) / "posts" / f"{key}.json"


def confirmed_url(url, subreddit):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in {
        "reddit.com", "www.reddit.com", "old.reddit.com",
    } or parsed.username or parsed.password or parsed.port not in (None, 443):
        return None
    match = re.fullmatch(r"/r/([^/]+)/comments/([a-z0-9]+)(?:/[^/]*)?/?", parsed.path, re.I)
    if match and match[1].lower() == subreddit.lower():
        return f"https://www.reddit.com/r/{subreddit}/comments/{match[2].lower()}/"
    return None


@contextmanager
def browser_page(session_path, headless, timeout_ms):
    if not session_path.is_file():
        raise PosterError("Hiányzik a Reddit-munkamenet. Előbb futtasd: reddit-poster login")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        try:
            context = browser.new_context(storage_state=str(session_path))
            page = context.new_page()
            page.set_default_timeout(timeout_ms)
            page.set_default_navigation_timeout(timeout_ms)
            yield page
        finally:
            browser.close()


def require_login(page, expected_url, response):
    status_code = response.status if response is not None else None
    if status_code == 403:
        raise PosterError("A Reddit megtagadta az oldal elérését (HTTP 403). Nem történt beküldés.")
    if page.locator("body.loggedin").count() != 1:
        expected = urlparse(expected_url)
        actual = urlparse(page.url)
        destination = (
            "a várt Reddit-oldal"
            if (actual.hostname, actual.path.rstrip("/")) == (expected.hostname, expected.path.rstrip("/"))
            else f"átirányítás másik oldalra ({actual.hostname or 'ismeretlen kiszolgáló'})"
        )
        status = f", HTTP {status_code}" if status_code is not None else ""
        raise PosterError(
            f"A bejelentkezés nem igazolható ({destination}{status}). "
            "Futtasd újra a login parancsot, vagy ellenőrizd az oldalt a --preview --headed kapcsolókkal."
        )


def prepare_form(page, subreddit, title, text):
    url = f"https://old.reddit.com/r/{subreddit}/submit?selftext=true"
    response = page.goto(url, wait_until="domcontentloaded")
    require_login(page, url, response)
    form = page.locator("form#newlink")
    form.wait_for(state="visible")
    form.locator('textarea[name="title"]').fill(title)
    form.locator('textarea[name="text"]').fill(text)
    # Never depend on a page redirect or a subreddit selector's implicit default.
    target = form.locator('input[name="sr"]')
    if target.count() != 1 or target.input_value().lower() != subreddit.lower():
        raise PosterError("Az űrlap célközössége nem egyezik a beállított subreddittel.")
    challenges = page.locator('iframe[src*="captcha"]:visible, .g-recaptcha:visible, .captcha:visible')
    if challenges.count():
        raise PosterError("CAPTCHA látható; a poszt nem lett beküldve. Kézi ellenőrzés szükséges.")
    return form


def login(*, session_path=None, timeout_ms=30_000):
    """Open a visible browser and save a manually verified login. Does not post."""
    destination = session_file(session_path)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        try:
            options = {"storage_state": str(destination)} if destination.is_file() else {}
            # Let the manual login page follow the actual window dimensions.
            context = browser.new_context(no_viewport=True, **options)
            page = context.new_page()
            page.set_default_timeout(timeout_ms)
            page.set_default_navigation_timeout(timeout_ms)
            page.goto("https://www.reddit.com/login/", wait_until="domcontentloaded")
            input("Jelentkezz be a böngészőben, majd itt nyomj Entert: ")
            url = "https://old.reddit.com/"
            response = page.goto(url, wait_until="domcontentloaded")
            require_login(page, url, response)
            write_json(destination, context.storage_state())
        finally:
            browser.close()
    return destination


def preview_text(title, text, *, subreddit=None, session_path=None,
                 headless=False, timeout_ms=30_000):
    """Fill the real form without clicking submit or writing a submission receipt."""
    subreddit = validate_inputs(title, text, subreddit)
    with browser_page(session_file(session_path), headless, timeout_ms) as page:
        prepare_form(page, subreddit, title, text)
        if not headless:
            input("Az űrlap kitöltve. Ne küldd be kézzel; Enterre bezárul: ")
    return {"status": "preview", "subreddit": subreddit}


def post_text(title, text, *, subreddit=None, session_path=None,
              state_dir=None, headless=True, timeout_ms=30_000):
    """Submit once and return a confirmed permalink, or raise PosterError.

    Identical subreddit/title/text calls reuse a completed receipt. An unresolved
    submission blocks retries, including after process termination.
    """
    subreddit = validate_inputs(title, text, subreddit)
    receipt = receipt_path(title, text, subreddit, state_dir)
    with submission_lock(receipt.with_suffix(".lock")):
        if receipt.exists():
            try:
                state = json.loads(receipt.read_text(encoding="utf-8"))
                url = confirmed_url(state.get("url", ""), subreddit)
                if state.get("status") == "complete" and url:
                    return url
            except (ValueError, TypeError, AttributeError) as error:
                raise PosterError(f"Sérült állapotfájl; kézi ellenőrzés szükséges: {receipt}") from error
            raise PosterError(f"Korábbi beküldés nem tisztázott; nem posztolok újra. Ellenőrizd: {receipt}")

        with browser_page(session_file(session_path), headless, timeout_ms) as page:
            form = prepare_form(page, subreddit, title, text)
            button = form.locator('button[type="submit"][name="submit"]:visible')
            if button.count() != 1:
                raise PosterError("A Reddit beküldésgombja nem azonosítható. Nézd meg az űrlapot a --preview --headed kapcsolókkal.")
            if not button.is_enabled():
                raise PosterError("A Reddit beküldésgombja le van tiltva. Nézd meg az űrlapot a --preview --headed kapcsolókkal.")
            state = {
                "status": "submitting", "subreddit": subreddit,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            # Persist BEFORE clicking: a crash after submit must never trigger a retry.
            write_json(receipt, state)
            try:
                button.click(no_wait_after=True)
                page.wait_for_url(lambda url: confirmed_url(str(url), subreddit) is not None,
                                  wait_until="domcontentloaded", timeout=timeout_ms)
                url = confirmed_url(page.url, subreddit)
                if not url:
                    raise PosterError("Nem érkezett ellenőrizhető Reddit-posztlink.")
                post_id = urlparse(url).path.split("/")[4]
                post = page.locator(f'div.thing.link.self[data-fullname="t3_{post_id}"]')
                post.wait_for(state="visible", timeout=timeout_ms)
                if post.locator('a.title').first.inner_text().strip() != title.strip():
                    raise PosterError("A visszaigazolt poszt címe nem egyezik a beküldött címmel.")
                state.update(status="complete", url=url,
                             updated_at=datetime.now(timezone.utc).isoformat())
                write_json(receipt, state)
            except BaseException:
                # Keep the persisted 'submitting' receipt on SIGINT, timeout, or write
                # failure. It intentionally needs reconciliation rather than retries.
                raise PosterError(
                    f"A beküldés eredménye bizonytalan. Ne ismételd meg kézzel sem ellenőrzés nélkül. Állapot: {receipt}"
                ) from None
    return url
