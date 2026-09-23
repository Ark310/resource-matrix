"""Check the portal objects a script intends to call, before it calls them.

This exists because of one line. `scripts/update_report.py` called
`browser.url(REPORTS_PATH)`; PortalBrowser has no `url`. Python only found out
at the moment the line ran — which was AFTER Chrome had opened, after the
operator had read a 6-digit code off their phone and typed it, and after the
portal had accepted it. The AttributeError cost a real authenticator code to
discover a typo that is visible without a browser at all.

So the names are checked first, against the classes themselves, in the second
before anything opens. A missing method is a mistake in our code, not a portal
problem, and our code can be inspected for free.

Names only. This deliberately does not call anything — calling is what needs a
session. `getattr` and `inspect.signature` answer "does this exist, and does it
take the arguments we are about to pass", which is the whole class of failure
that line 147 belonged to.
"""
from __future__ import annotations

import inspect
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Needs:
    """What one object must provide for the run to stand a chance."""

    label: str
    target: object
    # Plain attributes the script reads, such as PortalBrowser.base. Read, not
    # called: `browser.base` is a string built in __init__, and treating it as
    # a method is exactly the mistake this module was written for.
    attributes: Sequence[str] = ()
    # Names that must exist AND be callable, each mapped to the parameters the
    # script passes by keyword. An empty tuple means "callable, arguments not
    # checked".
    methods: Mapping[str, Sequence[str]] = field(default_factory=dict)


def _signature_of(target: object, name: str):
    """The signature of `name` on `target`, or None when it cannot be read.

    Playwright's page objects are generated, and some builds carry callables
    that inspect cannot describe. An unreadable signature is not evidence of a
    fault, so it is not reported as one — a false alarm here would stop a run
    that would have worked.
    """
    try:
        return inspect.signature(getattr(target, name))
    except (TypeError, ValueError):
        return None


def _accepts(signature, wanted: Sequence[str]) -> list[str]:
    parameters = signature.parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
        return []
    # `self` shows up when the check runs against a class rather than an
    # instance; both are legitimate things to hand this module.
    known = {name for name in parameters if name != "self"}
    return [name for name in wanted if name not in known]


def problems_with(needs: Sequence[Needs]) -> list[str]:
    """Everything missing, phrased for someone who did not write the script.

    Returns an empty list when the run may proceed. Every entry is a sentence
    an operator can act on or forward, because the alternative wording — an
    AttributeError traceback — is what they saw last time.
    """
    problems: list[str] = []
    for need in needs:
        for attribute in need.attributes:
            if not hasattr(need.target, attribute):
                problems.append(
                    f"{need.label} has no attribute {attribute!r}. The script "
                    f"would fail at the moment it read it.")

        for name, wanted in need.methods.items():
            found = getattr(need.target, name, None)
            if found is None:
                problems.append(
                    f"{need.label} has no method {name!r}. The script would "
                    f"fail at the moment it called it.")
                continue
            if not callable(found):
                problems.append(
                    f"{need.label}.{name} is not callable, so calling it "
                    f"would fail.")
                continue
            signature = _signature_of(need.target, name)
            if signature is None or not wanted:
                continue
            unknown = _accepts(signature, wanted)
            if unknown:
                problems.append(
                    f"{need.label}.{name} does not accept "
                    f"{', '.join(repr(u) for u in unknown)}; its signature is "
                    f"{name}{signature}.")
    return problems
