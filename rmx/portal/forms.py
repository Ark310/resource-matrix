"""Find the ONE control a script means to touch, or touch nothing at all.

Written after a real save. `scripts/update_report.py` asked for the validation
button with the pattern 'validate|check|test', matched as a substring against
every visible <button> in the document. The portal's global navigation carries
'Test Coverage' at DOM index 2; the real 'Validate SQL' sits at index 9. The
first match won, so a navigation item was clicked, the SQL was never validated,
and 26,349 characters of unchecked SQL were then saved over the report the
desktop app reads. Nothing in the run could tell: the click reported
'Test Coverage', and the page-text scan reported 'Rows:' and 'Validate SQL'
back as though they were the portal's verdict.

Three rules follow from that, and every lookup here obeys them.

  * EXACT, whole-label comparison by default. 'Validate SQL' and 'Update' are
    exact strings the portal writes. Matching them loosely is what let a
    four-letter word inside a navigation item outrank the button.
  * SCOPED to the form being worked on. Incident, Time Ledger, Test Coverage,
    Administration and Open main menu are present on EVERY page and precede
    all page content, so a document-wide search can always be beaten by page
    chrome that has nothing to do with the task.
  * AMBIGUITY IS AN ERROR. Two matches means the script does not know which it
    wants; naming both and refusing is the only answer that cannot click the
    wrong one. Taking the first is precisely how this happened.

The choosing is plain Python over labels the page handed back, so it is
testable without a browser; the JS only surveys and clicks. The label is read
BEFORE the click for the same reason: 'Update' renames itself to 'Saving...'
the instant it is pressed, so a label read afterwards can never prove what was
pressed — which is why the log of the bad run could not answer that question.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

# What a validation verdict can be. UNCLEAR is a first-class answer, not a
# shrug: the run that caused all this treated "no recognisable message" as
# good enough to go on and save.
PASSED = "passed"
FAILED = "failed"
UNCLEAR = "unclear"


@dataclass(frozen=True)
class Control:
    """One clickable control, as the page reported it before anything moved."""

    index: int
    label: str = ""
    title: str = ""
    aria: str = ""
    disabled: bool = False

    def describe(self) -> str:
        """How this control is named in a refusal an operator has to act on."""
        shown = self.label or self.title or self.aria or "(no label)"
        extra = [f"title={self.title!r}"] if self.title and self.title != self.label else []
        if self.disabled:
            extra.append("disabled")
        return f"[{self.index}] {shown!r}" + (f" ({', '.join(extra)})" if extra else "")


@dataclass(frozen=True)
class TextBox:
    """One visible <textarea>, with everything that could identify it."""

    index: int
    label: str = ""
    control_name: str = ""
    name: str = ""
    element_id: str = ""
    placeholder: str = ""
    rows: int = 0
    value_length: int = 0

    def describe(self) -> str:
        named = (self.label or self.control_name or self.name
                 or self.element_id or self.placeholder or "(unlabelled)")
        return f"[{self.index}] {named!r}, rows={self.rows}, {self.value_length} chars"


@dataclass(frozen=True)
class Choice:
    """Which one to touch, or why nothing may be touched.

    `error` is a sentence, not a code, because it is shown to an operator who
    did not write the script and has to decide whether to retry or finish the
    edit by hand on a session that cost an authenticator code.
    """

    index: int | None = None
    label: str = ""
    error: str = ""
    candidates: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.index is not None and not self.error


@dataclass(frozen=True)
class Verdict:
    """What the portal said about the SQL, and whether that is a yes."""

    state: str
    text: str = ""
    lines: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return self.state == PASSED


def _norm(text: str | None) -> str:
    """Collapse the whitespace Angular templates leave around a label.

    'Validate SQL' arrives as '\\n  Validate SQL\\n' often enough that a raw
    == comparison would fail on the button we actually want and fall through
    to whatever loose match was written as a fallback.
    """
    return re.sub(r"\s+", " ", (text or "")).strip()


def choose_control(controls: Sequence[Control], wanted: str,
                   *, exact: bool = True) -> Choice:
    """The single control called `wanted`, or a refusal naming the candidates.

    `exact` compares the WHOLE label, case-insensitively, against the label,
    the title and the aria-label. Loose mode takes a regex and exists only for
    controls the portal has never given a stable label; it carries the same
    ambiguity refusal, so 'validate|check|test' against the real page would now
    stop with 'Test Coverage' and 'Validate SQL' both named instead of
    silently clicking the first.
    """
    if exact:
        target = _norm(wanted).casefold()
        if not target:
            return Choice(error="no label to look for was given")

        def hit(control: Control) -> bool:
            names = {_norm(control.label).casefold(),
                     _norm(control.title).casefold(),
                     _norm(control.aria).casefold()}
            return target in (names - {""})
    else:
        try:
            pattern = re.compile(wanted, re.IGNORECASE)
        except re.error as problem:
            return Choice(error=f"{wanted!r} is not a usable pattern: {problem}")

        def hit(control: Control) -> bool:
            return any(pattern.search(_norm(text))
                       for text in (control.label, control.title, control.aria))

    matches = [c for c in controls if hit(c)]
    offered = tuple(c.describe() for c in controls)

    if not matches:
        return Choice(
            error=f"nothing on this form is labelled {wanted!r}. What is here: "
                  f"{', '.join(offered) or 'no controls at all'}",
            candidates=offered)

    if len(matches) > 1:
        named = tuple(c.describe() for c in matches)
        return Choice(
            error=f"{len(matches)} controls match {wanted!r}, so which one was "
                  f"meant is a guess: {', '.join(named)}. Nothing was clicked.",
            candidates=named)

    only = matches[0]
    if only.disabled:
        return Choice(
            error=f"{wanted!r} is on the form but disabled, so clicking it "
                  f"would do nothing.",
            candidates=(only.describe(),))
    # aria LAST but never dropped. The browser re-reads this label at the
    # moment of the click and refuses if the control moved - but it guards
    # with `if (expected && ...)`, so an empty label turns that check off and
    # clicks by position alone. An icon-only button matched by its aria-label
    # used to come back with label '', which is exactly the row controls on
    # the reports page: View Data, Edit and Delete carry no text.
    return Choice(index=only.index,
                  label=_norm(only.label) or _norm(only.title)
                  or _norm(only.aria))


def choose_textarea(boxes: Sequence[TextBox], wanted: str = "sql") -> Choice:
    """The SQL box, identified by its label rather than by being the longest.

    The old rule sorted visible textareas by current value length and took the
    first. On the edit form that worked — the box held 23,902 characters and
    nothing else came close — but on an empty or freshly created form every
    value is '' and the winner becomes whichever textarea the DOM lists first,
    which on the new-report form is the description. The text then goes into
    the description field and the length check still reports success, because
    it only ever proved that the chosen box took the text.

    So: match the label. A tie is refused rather than broken by size, since
    picking wrong here writes 26,000 characters into the wrong field.
    """
    target = _norm(wanted).casefold()

    def labelled(box: TextBox) -> bool:
        return any(target in _norm(text).casefold()
                   for text in (box.label, box.control_name, box.name,
                                box.element_id, box.placeholder))

    named = [b for b in boxes if labelled(b)]
    offered = tuple(b.describe() for b in boxes)

    if len(named) == 1:
        return Choice(index=named[0].index, label=_norm(named[0].label))
    if len(named) > 1:
        candidates = tuple(b.describe() for b in named)
        return Choice(
            error=f"{len(named)} text boxes mention {wanted!r}: "
                  f"{', '.join(candidates)}. Nothing was typed into any of them.",
            candidates=candidates)

    # Nothing carries the label. One visible textarea is still unambiguous —
    # there is no other box the text could have been meant for.
    if len(boxes) == 1:
        return Choice(index=boxes[0].index, label=_norm(boxes[0].label))
    return Choice(
        error=f"no text box on this form is labelled {wanted!r} and there are "
              f"{len(boxes)} to choose from: {', '.join(offered) or 'none'}. "
              f"Guessing by size is what put SQL in a description field.",
        candidates=offered)


# Read failure FIRST. 'Invalid column name' contains 'valid', which is why the
# old page-wide /valid|invalid|.../ scan could not tell a pass from a failure
# and reported the 'Validate SQL' button's own label as though it were news.
FAILURE_WORDS = re.compile(
    r"\b(not valid|invalid|incorrect syntax|syntax error|error|failed|"
    r"could not|cannot|unknown|must be declared|does not exist|no such)\b",
    re.IGNORECASE)

# Only a plain statement that it is valid counts. \bvalid\b cannot match
# 'invalid' — there is no word boundary inside it — which is the whole reason
# these are separate patterns rather than one list of hopeful words.
SUCCESS_WORDS = re.compile(
    r"(\bvalid\b|\bvalidated\b|validation (succeeded|successful|passed)|"
    r"\bsuccess(ful)?\b|no (syntax )?errors?\b|query is ok\b)",
    re.IGNORECASE)


def verdict_from(lines: Sequence[str]) -> Verdict:
    """Turn what the form's alert area said into pass, fail or unclear.

    UNCLEAR is deliberately NOT a pass. The run this was written for read
    ['Rows:', 'Validate SQL', 'Turn this on for very large reports ...'] —
    page furniture, none of it a verdict — and carried on to save. An answer
    nobody can read is not permission to overwrite a working report.
    """
    cleaned = tuple(_norm(line) for line in lines if _norm(line))
    if not cleaned:
        return Verdict(UNCLEAR, "the form said nothing at all", ())

    failed = [line for line in cleaned if FAILURE_WORDS.search(line)]
    if failed:
        return Verdict(FAILED, failed[0], cleaned)

    passed = [line for line in cleaned if SUCCESS_WORDS.search(line)]
    if passed:
        return Verdict(PASSED, passed[0], cleaned)

    return Verdict(UNCLEAR, "; ".join(cleaned[:4]), cleaned)


def may_save(verdict: Verdict) -> bool:
    """The gate. Only a verdict that plainly says the SQL is valid opens it."""
    return verdict.passed


# ------------------------------------------------------------------ browser
#
# Everything below is the part that needs a page. It surveys, hands the labels
# to the functions above, and clicks only an index those functions chose.

# A scope is a dict: {"within": "document" | "selector" | "textareaForm" |
# "firstRow", plus "selector" or "index"}. Resolving it in JS keeps DOM nodes
# out of Python, which cannot hold them between calls.
_ROOT_JS = r"""
  const visibleAreas = () => Array.from(document.querySelectorAll('textarea'))
    .filter(a => a.offsetParent !== null);
  const rootOf = (scope) => {
    const within = (scope && scope.within) || 'document';
    if (within === 'document') return document;
    if (within === 'selector') return document.querySelector(scope.selector);
    if (within === 'firstRow') return document.querySelector('tbody tr');
    if (within === 'textareaForm') {
      const box = visibleAreas()[scope.index];
      if (!box) return null;
      // The form is the fence that keeps the five navigation buttons out.
      // Falling back to the parent element rather than the document is
      // deliberate: a narrow scope that finds nothing is a refusal, and a
      // refusal costs a retry; a document-wide fallback costs a wrong click.
      return box.closest('form') || box.closest('[role=dialog]')
          || box.closest('.modal') || box.closest('.modal-content')
          || box.parentElement || document;
    }
    return document;
  };
"""

SURVEY_CONTROLS = r"""(scope) => {
""" + _ROOT_JS + r"""
  const root = rootOf(scope);
  if (!root) return {error: 'the form this scope names is not on the page'};
  const controls = Array.from(root.querySelectorAll('button, [role=button]'))
    .filter(b => b.offsetParent !== null)
    .map((b, i) => ({
      index: i,
      label: (b.innerText || '').trim(),
      title: b.getAttribute('title') || '',
      aria: b.getAttribute('aria-label') || '',
      disabled: !!b.disabled || b.getAttribute('aria-disabled') === 'true',
    }));
  return {controls: controls,
          scope: (root === document ? 'document' : (root.tagName || '').toLowerCase())};
}"""

CLICK_CONTROL = r"""(request) => {
""" + _ROOT_JS + r"""
  const root = rootOf(request.scope);
  if (!root) return {error: 'the form this scope names is not on the page'};
  const controls = Array.from(root.querySelectorAll('button, [role=button]'))
    .filter(b => b.offsetParent !== null);
  const button = controls[request.index];
  if (!button) return {error: 'the control moved before it could be clicked'};
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  // Read the label BEFORE clicking. 'Update' becomes 'Saving...' on click, so
  // a label read afterwards describes the app's new state, not the target.
  const label = norm(button.innerText) || norm(button.getAttribute('title'))
             || norm(button.getAttribute('aria-label'));
  const expected = norm(request.label);
  if (expected && label.toLowerCase() !== expected.toLowerCase()) {
    return {error: 'the control at that position is now ' + JSON.stringify(label)
                   + ', not ' + JSON.stringify(expected) + '; nothing was clicked'};
  }
  button.click();
  return {clicked: label, index: request.index};
}"""

SURVEY_TEXTAREAS = r"""(scope) => {
""" + _ROOT_JS + r"""
  const labelFor = (box) => {
    if (box.id) {
      const tag = document.querySelector('label[for="' + box.id + '"]');
      if (tag) return (tag.innerText || '').trim();
    }
    // Walk out to the form group and take its label. The portal renders the
    // caption as a sibling, not as label[for], on most of these forms.
    let node = box.parentElement;
    for (let depth = 0; node && depth < 3; depth++, node = node.parentElement) {
      const tag = node.querySelector('label, .form-label, legend');
      if (tag) return (tag.innerText || '').trim();
    }
    return '';
  };
  const areas = visibleAreas();
  return {boxes: areas.map((box, i) => ({
    index: i,
    label: labelFor(box).slice(0, 80),
    control_name: box.getAttribute('formcontrolname') || '',
    name: box.getAttribute('name') || '',
    element_id: box.id || '',
    placeholder: box.getAttribute('placeholder') || '',
    rows: Number(box.getAttribute('rows') || 0),
    value_length: (box.value || '').length,
  }))};
}"""

FILL_TEXTAREA = r"""(request) => {
""" + _ROOT_JS + r"""
  const areas = visibleAreas();
  const box = areas[request.index];
  if (!box) return {error: 'the text box moved before it could be filled'};
  const before = (box.value || '').length;
  const set = Object.getOwnPropertyDescriptor(
    window.HTMLTextAreaElement.prototype, 'value').set;
  set.call(box, request.text);
  // Angular binds on input; assigning .value alone leaves the model holding
  // the OLD sql while the box shows the new one.
  box.dispatchEvent(new Event('input', {bubbles: true}));
  box.dispatchEvent(new Event('change', {bubbles: true}));
  return {
    before: before,
    after: (box.value || '').length,
    index: request.index,
    // Echoed back so the caller can prove the text went into the box it
    // chose, rather than into whichever box happened to answer.
    control_name: box.getAttribute('formcontrolname') || '',
    element_id: box.id || '',
    rows: Number(box.getAttribute('rows') || 0),
  };
}"""

# Read the FORM's own result area, not document.body.innerText. The body scan
# returned the 'Validate SQL' button label and the large-report tooltip as
# though they were the portal's answer, which is why nobody could see that
# validation had never run.
READ_VERDICT = r"""(scope) => {
""" + _ROOT_JS + r"""
  const root = rootOf(scope) || document;
  const wanted = '[role=alert], .alert, .invalid-feedback, .valid-feedback,'
    + ' .validation-message, .validation-result, .text-danger, .text-success,'
    + ' .text-red-500, .text-red-600, .text-green-500, .text-green-600,'
    + ' [class*="validation"], [data-testid*="validation"]';
  const seen = [];
  const take = (el) => {
    // Buttons and tooltips are furniture: 'Validate SQL' matched /valid/ and
    // the pagination hint matched /row/, and both were reported as verdicts.
    if (el.closest('button, [role=button], [role=tooltip], .tooltip, nav')) return;
    (el.innerText || '').split(String.fromCharCode(10))
      .map(s => s.trim()).filter(Boolean)
      .forEach(line => { if (!seen.includes(line)) seen.push(line); });
  };
  Array.from(root.querySelectorAll(wanted)).forEach(take);
  // A toast renders outside the form, so it is looked for by role across the
  // document — but only by role, never as free page text.
  if (root !== document) {
    Array.from(document.querySelectorAll('[role=alert], [role=status]')).forEach(take);
  }
  return seen.slice(0, 12);
}"""


def survey_controls(page, scope: dict) -> tuple[list[Control], str]:
    """Every visible control inside `scope`, and the problem if there is one."""
    answer = page.evaluate(SURVEY_CONTROLS, scope) or {}
    if answer.get("error"):
        return [], str(answer["error"])
    return [Control(**c) for c in answer.get("controls", [])], ""


def click_control(page, scope: dict, wanted: str, *, exact: bool = True) -> Choice:
    """Click the one control called `wanted` inside `scope`, or refuse.

    Returns the Choice, whose `label` is what the page showed BEFORE the click.
    A caller that needs to prove what it pressed reads that, never the page
    afterwards — step 6 of the bad run logged 'Saving...' and so could not
    answer the only question that mattered.
    """
    controls, problem = survey_controls(page, scope)
    if problem:
        return Choice(error=problem)

    choice = choose_control(controls, wanted, exact=exact)
    if not choice.ok:
        return choice

    # The scope travels as its own key. It carries an `index` of its own for
    # textareaForm — the box whose form is the fence — and folding the two
    # indices into one dict would have the click resolve its scope from the
    # button's position.
    result = page.evaluate(CLICK_CONTROL, {"scope": dict(scope),
                                           "index": choice.index,
                                           "label": choice.label}) or {}
    if result.get("error"):
        return Choice(error=str(result["error"]), candidates=choice.candidates)
    return Choice(index=choice.index, label=str(result.get("clicked", choice.label)))


def survey_textareas(page) -> list[TextBox]:
    """Every visible textarea on the page, with whatever names it carries."""
    answer = page.evaluate(SURVEY_TEXTAREAS, {"within": "document"}) or {}
    return [TextBox(**b) for b in answer.get("boxes", [])]


def read_verdict(page, scope: dict) -> Verdict:
    """What the form's own alert area says, classified."""
    return verdict_from(page.evaluate(READ_VERDICT, scope) or [])
