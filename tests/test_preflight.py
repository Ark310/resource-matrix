"""The name check that runs before Chrome opens.

This file exists because of one line and one lost authenticator code.
`scripts/update_report.py` called `browser.url(REPORTS_PATH)`. PortalBrowser
has no `url` — it has `base`, a plain string. Python only raises AttributeError
when the line runs, and that line ran after Chrome had started, after the
operator had read a 6-digit code off their phone, and after the portal had
accepted it. A typo that is visible from the class definition alone cost a real
two-factor round trip to discover.

So the names are checked first, against the real classes, with no browser
involved. These tests hold that check honest in both directions: it must
complain about a name that is missing, and it must stay silent about the live
portal code, or the operator learns to ignore it.
"""
from __future__ import annotations

from rmx.portal.browser import PortalBrowser
from rmx.portal.preflight import Needs, problems_with


class Fake:
    """Stands in for a portal object that has drifted from its caller."""

    base = "https://example.invalid"
    not_a_method = "a string, not something you can call"

    def new_page(self):
        return None

    def goto(self, url, wait_until=None):
        return None


class TestAMissingName:
    def test_a_missing_method_is_reported(self):
        problems = problems_with([
            Needs(label="Fake", target=Fake, methods={"url": ()})])
        assert len(problems) == 1
        assert "url" in problems[0]

    def test_a_missing_attribute_is_reported(self):
        problems = problems_with([
            Needs(label="Fake", target=Fake, attributes=("timeout_ms",))])
        assert len(problems) == 1
        assert "timeout_ms" in problems[0]

    def test_the_label_names_the_object_the_operator_would_have_to_report(self):
        # The message is read by someone who did not write the script, so it
        # has to say WHICH object is wrong, not just which word is missing.
        problems = problems_with([
            Needs(label="PortalBrowser", target=Fake, methods={"url": ()})])
        assert "PortalBrowser" in problems[0]

    def test_something_that_exists_but_cannot_be_called_is_reported(self):
        # An attribute that is read as if it were a method is the exact shape
        # of the crash: browser.base is a string and was called as base().
        problems = problems_with([
            Needs(label="Fake", target=Fake, methods={"not_a_method": ()})])
        assert len(problems) == 1
        assert "not callable" in problems[0]

    def test_a_keyword_the_method_does_not_take_is_reported(self):
        # A renamed argument fails just as late as a renamed method, and costs
        # the same code to find out.
        problems = problems_with([
            Needs(label="Fake", target=Fake,
                  methods={"goto": ("url", "until_loaded")})])
        assert len(problems) == 1
        assert "until_loaded" in problems[0]

    def test_every_problem_is_reported_not_just_the_first(self):
        # Fixing one name, re-running, and paying another code to find the
        # next one is the failure mode this whole check exists to end.
        problems = problems_with([
            Needs(label="Fake", target=Fake,
                  attributes=("missing_one",), methods={"missing_two": ()})])
        assert len(problems) == 2


class TestWhenNothingIsWrong:
    def test_a_matching_object_produces_no_complaint(self):
        assert problems_with([
            Needs(label="Fake", target=Fake, attributes=("base",),
                  methods={"new_page": (), "goto": ("url", "wait_until")})]) == []

    def test_an_unreadable_signature_is_not_treated_as_a_fault(self):
        # Playwright's objects are generated and some callables cannot be
        # described by inspect. A false alarm here would block a run that
        # would have worked, which is worse than the check not helping.
        assert problems_with([
            Needs(label="object", target=object,
                  methods={"__init_subclass__": ("cls",)})]) == []

    def test_a_method_taking_kwargs_accepts_anything(self):
        class Flexible:
            def goto(self, url, **kw):
                return None

        assert problems_with([
            Needs(label="Flexible", target=Flexible,
                  methods={"goto": ("url", "wait_until")})]) == []


class TestTheRealPortalCode:
    def test_portal_browser_has_base_and_no_url(self):
        # The regression itself. base is a string built in __init__; every
        # caller concatenates it — rmx/portal/login.py and scrape.py both use
        # f"{browser.base}{path}". If a url() helper is ever added, this test
        # fails and the second way of building a URL gets argued about first.
        assert isinstance(PortalBrowser().base, str)
        assert not hasattr(PortalBrowser, "url")

    def test_the_update_script_asks_for_nothing_that_is_missing(self):
        # Runs the real pre-flight against the real classes. A red result here
        # is the same fault the operator hit, caught in a test run that costs
        # nothing instead of after two-factor.
        from scripts.update_report import portal_requirements

        assert problems_with(portal_requirements()) == []
