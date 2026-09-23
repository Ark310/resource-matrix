"""Playwright lifecycle: one browser, one context, a page per caller.

One context means the login cookie is shared, so every scraper can open its own
page without re-authenticating.

Chrome is driven through `channel="chrome"` rather than a bundled browser, so
the exe does not have to ship one. That is a real dependency: a machine with no
Google Chrome installed fails here, which is why `open()` cleans up after itself
rather than leaking a driver subprocess when it cannot start.
"""
from __future__ import annotations

from types import TracebackType

DEFAULT_BASE = "https://portal.contoso.example"


class PortalBrowser:
    def __init__(self, base: str = DEFAULT_BASE, headless: bool = True,
                 timeout_ms: int = 30_000, slow_mo_ms: int = 0,
                 keep_open_on_error: bool = False) -> None:
        self.base = base.rstrip("/")
        self.headless = headless
        self.timeout_ms = timeout_ms
        # Deliberate lag between actions for the visible runs an operator
        # watches. A headless-speed pass through a form-bearing page is over
        # before anyone can see where it went, let alone stop it.
        self.slow_mo_ms = slow_mo_ms
        # A signed-in context costs one authenticator code, and the code is
        # dead 30 seconds after it is read off the phone. Closing on the way
        # out of a failed `with` throws that away: an operator who hit a typo
        # in our code after two-factor had already succeeded lost the session
        # and had to reach for their phone again. With this set the context
        # survives an exception and the caller decides when to spend it.
        # Defaults off so every existing caller keeps today's behaviour.
        self.keep_open_on_error = keep_open_on_error
        self._pw = None
        self._browser = None
        self.context = None

    def open(self) -> "PortalBrowser":
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(
                headless=self.headless, channel="chrome",
                slow_mo=self.slow_mo_ms,
                args=[] if self.headless else ["--start-maximized"])
            # accept_downloads matters: the report scraper captures an
            # Export CSV download on this context. TLS verification is NOT
            # disabled - real credentials cross this connection.
            self.context = self._browser.new_context(
                accept_downloads=True, no_viewport=not self.headless)
            self.context.set_default_timeout(self.timeout_ms)
        except Exception:
            # When __enter__ raises, Python never calls __exit__, so close()
            # would never run and the driver subprocess would leak.
            self.close()
            raise
        return self

    def is_open(self) -> bool:
        """True while the signed-in context is still alive.

        Callers that hold a browser across a failure need to know whether the
        session is still worth retrying on, without reading a private.
        """
        return self.context is not None

    def new_page(self):
        if self.context is None:
            raise RuntimeError("PortalBrowser.open() must be called first")
        page = self.context.new_page()
        page.set_default_timeout(self.timeout_ms)
        return page

    def close(self) -> None:
        for shut in (self.context, self._browser):
            try:
                if shut is not None:
                    shut.close()
            except Exception:
                pass
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:
            pass
        self.context = self._browser = self._pw = None

    def __enter__(self) -> "PortalBrowser":
        return self.open()

    def __exit__(self, exc_type: type[BaseException] | None,
                 exc: BaseException | None,
                 tb: TracebackType | None) -> None:
        # The three arguments used to be ignored, so a failure anywhere inside
        # the `with` shut Chrome down and burned the authenticator code that
        # had opened it. Now a caller that asked to keep the session gets it
        # back, still signed in, to retry or finish by hand.
        if exc is None or not self.keep_open_on_error:
            self.close()
