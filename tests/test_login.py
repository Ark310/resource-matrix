"""Signing in, including two-factor.

The portal asks for a 6-digit authenticator code after the password, and says
plainly that it "expires in 30 seconds". So the code is fetched at the moment
it is needed, never gathered up front — a code collected before the browser has
even started is stale before it is submitted.

The page is faked here so the flow itself can be tested: the order of steps,
what counts as success, and what happens when a code is refused. None of that
should need a browser to verify.
"""
from __future__ import annotations

import pytest

from rmx.portal.login import (LoginFailed, _ask, needs_two_factor,
                              reason_for, sign_in)


class FakePage:
    """Just enough page to drive the login flow."""

    def __init__(self, urls, content=""):
        # urls: the sequence of locations the page reports as the flow advances
        self._urls = list(urls)
        self.url = self._urls.pop(0)
        self.filled: dict[str, str] = {}
        self.clicked: list[str] = []
        self.closed = False
        self._content = content

    def _advance(self):
        if self._urls:
            self.url = self._urls.pop(0)

    def goto(self, url, **kw):
        pass

    def fill(self, selector, value, **kw):
        self.filled[selector] = value

    def click(self, selector, **kw):
        self.clicked.append(selector)
        self._advance()

    def wait_for_timeout(self, ms):
        pass

    def content(self):
        return self._content

    def close(self):
        self.closed = True

    def query_selector(self, selector):
        return None


class FakeBrowser:
    base = "https://portal.contoso.example"
    timeout_ms = 1000

    def __init__(self, page):
        self._page = page

    def new_page(self):
        return self._page


class TestNeedsTwoFactor:
    def test_recognises_the_verify_page(self):
        assert needs_two_factor("https://portal.contoso.example/2fa/verify")

    def test_the_dashboard_is_not_a_two_factor_page(self):
        assert not needs_two_factor("https://portal.contoso.example/dashboard/dynamic")

    def test_the_login_page_is_not_a_two_factor_page(self):
        assert not needs_two_factor("https://portal.contoso.example/login")


class TestSignIn:
    def test_fills_the_username_and_password(self):
        page = FakePage(["/login", "/dashboard/dynamic"])
        sign_in(FakeBrowser(page), "kai", "secret")
        assert page.filled["#username"] == "kai"
        assert page.filled["#password"] == "secret"

    def test_succeeds_without_two_factor_when_none_is_asked_for(self):
        page = FakePage(["/login", "/dashboard/dynamic"])
        assert sign_in(FakeBrowser(page), "kai", "secret") is page

    def test_asks_for_a_code_only_when_the_portal_does(self):
        asked = []
        page = FakePage(["/login", "/dashboard/dynamic"])
        sign_in(FakeBrowser(page), "kai", "secret",
                code_provider=lambda attempt: asked.append(attempt) or "123456")
        assert asked == []

    def test_submits_the_code_when_two_factor_is_required(self):
        page = FakePage(["/login", "/2fa/verify", "/dashboard/dynamic"])
        sign_in(FakeBrowser(page), "kai", "secret",
                code_provider=lambda attempt: "123456")
        assert page.filled["input[placeholder='000000']"] == "123456"

    def test_the_code_is_requested_at_the_moment_it_is_needed(self):
        # Not before the browser starts. The portal expires it in 30 seconds.
        order = []
        page = FakePage(["/login", "/2fa/verify", "/dashboard/dynamic"])

        def provider(attempt):
            order.append("asked")
            return "123456"

        original_click = page.click

        def watched(selector, **kw):
            order.append(f"click {selector}")
            original_click(selector, **kw)

        page.click = watched
        sign_in(FakeBrowser(page), "kai", "secret", code_provider=provider)
        # Password submitted first, THEN the code is asked for.
        assert order[0].startswith("click")
        assert "asked" in order
        assert order.index("asked") > 0

    def test_a_refused_code_is_retried_with_a_fresh_one(self):
        # A 30 second window means a code can expire while being typed.
        attempts = []
        page = FakePage(["/login", "/2fa/verify", "/2fa/verify",
                         "/dashboard/dynamic"])

        def provider(attempt):
            attempts.append(attempt)
            return f"00000{attempt}"

        sign_in(FakeBrowser(page), "kai", "secret", code_provider=provider)
        assert attempts == [1, 2]

    def test_giving_up_on_the_code_fails_cleanly(self):
        page = FakePage(["/login", "/2fa/verify"])
        with pytest.raises(LoginFailed):
            sign_in(FakeBrowser(page), "kai", "secret",
                    code_provider=lambda attempt: None)

    def test_two_factor_with_no_provider_fails_with_a_clear_message(self):
        page = FakePage(["/login", "/2fa/verify"])
        with pytest.raises(LoginFailed) as raised:
            sign_in(FakeBrowser(page), "kai", "secret")
        assert "two-factor" in str(raised.value).lower()

    def test_a_wrong_password_leaves_us_on_login_and_fails(self):
        page = FakePage(["/login", "/login"])
        with pytest.raises(LoginFailed):
            sign_in(FakeBrowser(page), "kai", "wrong")

    def test_the_password_never_appears_in_the_failure(self):
        # A failed sign-in that prints the credential is worse than the failure.
        page = FakePage(["/login", "/login"])
        with pytest.raises(LoginFailed) as raised:
            sign_in(FakeBrowser(page), "kai", "hunter2-very-secret")
        assert "hunter2" not in str(raised.value)


class TestWhyACodeWasRefused:
    """A wrong code and an expired one look identical: both leave the page on
    /2fa/verify. The prompt used to guess, and told an operator who had simply
    been slow that they had mistyped — so they typed the same digits harder.
    """

    def test_the_portals_own_words_win(self):
        # Never paraphrase the portal when it has said something itself; the
        # day it starts distinguishing these cases we get that for free.
        assert reason_for("Your code has expired", 2_000) == "Your code has expired"

    def test_a_slow_submission_is_reported_as_expiry(self):
        reason = reason_for("", 28_000)
        assert "expired" in reason
        assert "28" in reason      # the measured gap, not a guess

    def test_a_fast_refusal_is_not_blamed_on_the_clock(self):
        # Submitted in two seconds and still refused: that is a wrong code,
        # and telling them to "enter the newest one" wastes another code.
        assert reason_for("", 2_000) == "refused"


class TestProviderShapes:
    """Providers exist in two shapes and both must keep working.

    The GUI and the scripts now take (attempt, reason) so they can say why the
    last code failed. Older one-argument providers — and the ones in this file
    — must not break, because a TypeError here is raised mid-sign-in, with a
    code already spent.
    """

    def test_a_one_argument_provider_is_called_with_the_attempt(self):
        seen = []
        assert _ask(lambda attempt: seen.append(attempt) or "111111", 2, "refused") \
            == "111111"
        assert seen == [2]

    def test_a_two_argument_provider_is_given_the_reason(self):
        seen = {}

        def provider(attempt, reason):
            seen["attempt"], seen["reason"] = attempt, reason
            return "222222"

        assert _ask(provider, 3, "probably expired") == "222222"
        assert seen == {"attempt": 3, "reason": "probably expired"}

    def test_a_provider_that_raises_is_not_called_twice(self):
        # Deciding the shape by catching TypeError would mistake a TypeError
        # raised INSIDE the provider for the wrong arity, and prompt the
        # operator a second time for one attempt.
        calls = []

        def provider(attempt):
            calls.append(attempt)
            raise TypeError("the dialog blew up")

        with pytest.raises(TypeError):
            _ask(provider, 1, "")
        assert calls == [1]
