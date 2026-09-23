"""Clicking the control that was meant, and nothing else.

This file exists because of one save. `scripts/update_report.py` asked for the
validation button with the pattern 'validate|check|test', matched as a
substring against every visible <button> in the document. These are the
thirteen buttons the run's own log printed, in DOM order:

    Incident, Time Ledger, Test Coverage, Administration, Open main menu,
    New Report, Search, Clear, 1, Validate SQL, SQL Query Help, Cancel, Update

'Test Coverage' is at index 2 and contains "test". 'Validate SQL' is at index
9. JavaScript's Array.find returns the first match, so a navigation item was
clicked, the SQL was never validated, and 26,349 characters of unchecked SQL
were then saved over the report the desktop app reads.

Every test below is one of the four things that had to change for that to
become impossible: the match is exact, the search is scoped, two matches
refuse instead of picking, and the save prompt is not offered unless the
portal plainly said the SQL is valid.
"""
from __future__ import annotations

from rmx.portal import forms
from rmx.portal.forms import (Control, TextBox, Verdict, choose_control,
                              choose_textarea, may_save, verdict_from)
from scripts import update_report
from scripts.update_report import (SAVE_LABEL, VALIDATE_LABEL,
                                   save_blocked_because, save_outcome)

# The real page, in the order it really rendered. Anything that behaves
# correctly on a tidy two-button fixture and wrongly on this list is useless.
THE_REAL_PAGE = [
    Control(0, "Incident"), Control(1, "Time Ledger"),
    Control(2, "Test Coverage"), Control(3, "Administration"),
    Control(4, "Open main menu"), Control(5, "New Report"),
    Control(6, "Search"), Control(7, "Clear"), Control(8, "1"),
    Control(9, "Validate SQL"), Control(10, "SQL Query Help"),
    Control(11, "Cancel"), Control(12, "Update"),
]


class TestTheExactLabelMatcher:
    def test_test_coverage_is_not_validate_sql(self):
        # THE regression, stated as plainly as it can be. 'Test Coverage' is a
        # top-level navigation item; it is on every page of the portal and it
        # precedes all page content.
        choice = choose_control(THE_REAL_PAGE, VALIDATE_LABEL)
        assert choice.label == "Validate SQL"
        assert choice.index == 9

    def test_the_old_pattern_would_have_matched_the_nav_item(self):
        # Kept as evidence rather than as history: it shows the fixture really
        # does reproduce the defect, so the test above is testing something.
        loose = choose_control(THE_REAL_PAGE, "validate|check|test", exact=False)
        assert not loose.ok
        assert "Test Coverage" in loose.error
        assert "Validate SQL" in loose.error

    def test_sql_query_help_is_not_validate_sql_either(self):
        # Both contain "SQL" and sit beside each other on the form.
        assert choose_control(THE_REAL_PAGE, VALIDATE_LABEL).index == 9

    def test_update_is_found_and_new_report_is_not(self):
        # Step 6 is the one part of the bad run that went right, because
        # '^(save|update)$' was anchored. That anchoring is now the default.
        choice = choose_control(THE_REAL_PAGE, SAVE_LABEL)
        assert choice.ok
        assert choice.index == 12

    def test_the_whitespace_angular_leaves_around_a_label_is_ignored(self):
        # Templates render "\n  Validate SQL\n". A raw == would miss the one
        # button we want and send the caller back to a loose fallback.
        padded = [Control(0, "\n  Validate SQL\n ")]
        assert choose_control(padded, VALIDATE_LABEL).ok

    def test_case_does_not_decide_it(self):
        assert choose_control([Control(0, "VALIDATE SQL")], VALIDATE_LABEL).ok

    def test_a_title_attribute_counts_as_a_label(self):
        # Row controls are named by title, not by text: View Data / Edit /
        # Delete carry no innerText at all.
        row = [Control(0, "", title="View Data"), Control(1, "", title="Edit")]
        assert choose_control(row, "Edit").index == 1


class TestAmbiguityIsARefusal:
    def test_two_matches_name_both_instead_of_taking_the_first(self):
        # Clicking the first of several is exactly how a nav item got clicked.
        # The error has to carry both, because the operator is the one who
        # decides what to do about it on a session that cost a code.
        twice = [Control(3, "Update"), Control(9, "Validate SQL"),
                 Control(12, "Update")]
        choice = choose_control(twice, SAVE_LABEL)
        assert not choice.ok
        assert choice.index is None
        assert "[3]" in choice.error and "[12]" in choice.error
        assert len(choice.candidates) == 2

    def test_nothing_matching_lists_what_is_actually_there(self):
        # A refusal saying only "not found" sends somebody back to the log.
        choice = choose_control(THE_REAL_PAGE, "Validate")
        assert not choice.ok
        assert "Validate SQL" in choice.error

    def test_a_disabled_control_is_refused_rather_than_clicked(self):
        # Clicking it does nothing, and "nothing happened" then reads as a
        # portal problem instead of a form that is not ready.
        choice = choose_control([Control(0, "Update", disabled=True)], SAVE_LABEL)
        assert not choice.ok
        assert "disabled" in choice.error


class TestChoosingTheSqlBox:
    """The SQL box used to be whichever visible textarea held the most text.

    On the edit form that worked - it held 23,902 characters and nothing else
    came close. On an empty or freshly created form every value is '' and the
    winner is whichever the DOM lists first, which is the description field.
    The length check afterwards would still have said success, because it only
    ever proved that the box it chose took the text.
    """

    def test_the_labelled_box_wins_over_the_longer_one(self):
        boxes = [TextBox(0, label="Description", value_length=4000),
                 TextBox(1, label="SQL Query", value_length=0)]
        assert choose_textarea(boxes).index == 1

    def test_a_blank_form_is_still_resolved_by_label(self):
        # The case the old rule could not answer at all: nothing to sort by.
        boxes = [TextBox(0, label="Description"),
                 TextBox(1, control_name="sqlQuery")]
        assert choose_textarea(boxes).index == 1

    def test_two_labelled_boxes_are_refused_not_ranked(self):
        boxes = [TextBox(0, label="SQL Query"), TextBox(1, label="SQL Preview")]
        choice = choose_textarea(boxes)
        assert not choice.ok
        assert "SQL Query" in choice.error and "SQL Preview" in choice.error

    def test_an_unlabelled_pair_is_refused_rather_than_guessed(self):
        boxes = [TextBox(0, value_length=4000), TextBox(1, value_length=10)]
        assert not choose_textarea(boxes).ok

    def test_a_single_unlabelled_box_is_unambiguous(self):
        # There is no other box the text could have been meant for, and
        # refusing here would stop a form that is perfectly clear.
        assert choose_textarea([TextBox(0, value_length=100)]).index == 0


class TestReadingTheVerdict:
    """The old check scanned the whole page for /valid|invalid|error|saved|
    success|exists|column|row/ and reported the first eight lines. On the bad
    run it returned ['Rows:', 'Validate SQL', 'Turn this on for very large
    reports ...'] - a pagination label, a button and a tooltip - and that was
    the entirety of what the operator was shown before being asked to save.
    """

    def test_invalid_is_not_read_as_valid(self):
        # /valid/ matches 'Invalid column name'. That one substring is why the
        # old scan could not tell a pass from a failure.
        assert verdict_from(["Invalid column name 'MonthStart'"]).state == "failed"

    def test_a_plain_pass_is_a_pass(self):
        assert may_save(verdict_from(["The SQL is valid."]))

    def test_the_bad_runs_own_output_is_not_a_pass(self):
        # Verbatim from scratch_update_out.txt.
        said = ["Rows:", "Validate SQL",
                "Turn this on for very large reports (thousands of rows)."]
        assert not may_save(verdict_from(said))

    def test_silence_is_not_a_pass(self):
        assert not may_save(verdict_from([]))

    def test_a_failure_wins_over_a_success_on_the_same_page(self):
        # A stale "Saved" toast beside a fresh "Invalid column" must not read
        # as a pass; the cost of that mistake is a broken report.
        said = ["Report saved", "Invalid column name 'MonthStart'"]
        assert verdict_from(said).state == "failed"


class TestTheSaveGate:
    """Validation must GATE the save, not merely precede it.

    The operator was asked to type SAVE while the console showed page
    furniture, and typing it wrote unvalidated SQL over a report that was
    known to work. The prompt must not be offered at all unless the real
    button was found and the portal answered.
    """

    def test_a_validation_button_that_was_not_found_blocks_the_save(self):
        from rmx.portal.forms import Choice

        blocked = save_blocked_because(
            Choice(error="2 controls match 'Validate SQL'"),
            verdict_from(["The SQL is valid."]))
        assert blocked
        assert "NOT validated" in blocked

    def test_clicking_the_wrong_control_blocks_the_save(self):
        # Belt and braces over the matcher above: even if a click somehow
        # lands on 'Test Coverage', the label it reports is compared before
        # anything is saved.
        from rmx.portal.forms import Choice

        blocked = save_blocked_because(Choice(index=2, label="Test Coverage"),
                                       verdict_from(["The SQL is valid."]))
        assert "Test Coverage" in blocked

    def test_a_rejected_sql_blocks_the_save(self):
        from rmx.portal.forms import Choice

        blocked = save_blocked_because(
            Choice(index=9, label=VALIDATE_LABEL),
            verdict_from(["Invalid column name 'MonthStart'"]))
        assert "MonthStart" in blocked

    def test_an_unreadable_verdict_blocks_the_save(self):
        # The exact shape of the bad run: the click happened, nothing legible
        # came back, and it saved anyway.
        from rmx.portal.forms import Choice

        blocked = save_blocked_because(Choice(index=9, label=VALIDATE_LABEL),
                                       verdict_from(["Rows:"]))
        assert blocked
        assert "unvalidated" in blocked

    def test_a_clean_validation_opens_the_gate(self):
        # A gate that never opens is a script nobody runs, and the next fix
        # gets pasted into a live form by hand instead.
        from rmx.portal.forms import Choice

        assert save_blocked_because(
            Choice(index=9, label=VALIDATE_LABEL),
            verdict_from(["The SQL is valid."])) == ""


class FakeFormPage:
    """A page that answers the survey and renames Update on click.

    The rename is the point. 'Update' becomes 'Saving...' the moment it is
    pressed, so the run's own log said {'clicked': 'Saving...'} and could not
    prove which button had been hit. This fake reproduces that, so the test
    below is testing the fix and not the fixture.
    """

    def __init__(self, controls, scoped=None):
        self.controls = list(controls)
        # What the survey returns when the caller scopes to the edit form:
        # the five navigation buttons are simply not in it.
        self.scoped = list(scoped) if scoped is not None else None
        self.scopes_asked: list[dict] = []
        self.clicked_index = None

    def _visible(self, scope):
        self.scopes_asked.append(scope)
        if self.scoped is not None and scope.get("within") == "textareaForm":
            return self.scoped
        return self.controls

    def evaluate(self, script, argument=None):
        if script is forms.SURVEY_CONTROLS:
            return {"controls": [
                {"index": i, "label": c.label, "title": c.title,
                 "aria": c.aria, "disabled": c.disabled}
                for i, c in enumerate(self._visible(argument))]}
        if script is forms.CLICK_CONTROL:
            here = self._visible(argument["scope"])
            button = here[argument["index"]]
            if button.label.casefold() != argument["label"].casefold():
                return {"error": f"the control at that position is now "
                                 f"{button.label!r}"}
            self.clicked_index = argument["index"]
            label = button.label
            # ...and now the app enters its saving state, exactly as Angular
            # does. Anything read after this point is the new state.
            here[argument["index"]] = Control(argument["index"], "Saving...")
            return {"clicked": label}
        raise AssertionError("the run reached a step it should not have")


class TestClickingThroughAPage:
    def test_the_real_page_yields_validate_sql_and_not_test_coverage(self):
        page = FakeFormPage(THE_REAL_PAGE)
        choice = forms.click_control(page, {"within": "document"},
                                     VALIDATE_LABEL)
        assert choice.ok
        assert page.clicked_index == 9
        assert choice.label == "Validate SQL"

    def test_the_label_comes_back_from_before_the_click(self):
        # 'Saving...' is what the bad run logged for step 6. Reading the label
        # first is the only way a click can ever prove what it pressed.
        page = FakeFormPage(THE_REAL_PAGE)
        choice = forms.click_control(page, {"within": "document"}, SAVE_LABEL)
        assert choice.label == "Update"

    def test_the_search_is_scoped_to_the_form_not_the_document(self):
        # Scoping is the second defence. Even if a label collision appeared,
        # Incident / Time Ledger / Test Coverage / Administration / Open main
        # menu are outside the form and cannot compete for it.
        edit_form = [Control(0, "Validate SQL"), Control(1, "SQL Query Help"),
                     Control(2, "Cancel"), Control(3, "Update")]
        page = FakeFormPage(THE_REAL_PAGE, scoped=edit_form)
        choice = forms.click_control(page, {"within": "textareaForm",
                                            "index": 0}, VALIDATE_LABEL)
        assert choice.ok
        assert page.clicked_index == 0
        assert page.scopes_asked[0]["within"] == "textareaForm"

    def test_nothing_is_clicked_when_the_match_is_ambiguous(self):
        page = FakeFormPage([Control(0, "Update"), Control(1, "Update")])
        choice = forms.click_control(page, {"within": "document"}, SAVE_LABEL)
        assert not choice.ok
        assert page.clicked_index is None


class FakeEditPage:
    """The reports page and the edit form, enough to run the whole sequence.

    The button list is the real one: nine page-chrome buttons before the four
    on the form, so a document-wide lookup meets 'Test Coverage' at index 2
    and a scoped one does not see it at all.
    """

    NAV = ["Incident", "Time Ledger", "Test Coverage", "Administration",
           "Open main menu", "New Report", "Search", "Clear", "1"]
    FORM = ["Validate SQL", "SQL Query Help", "Cancel", "Update"]

    def __init__(self, validation, after_save=(), form_closes=True):
        self._validation = list(validation)
        self._after_save = list(after_save)
        self._form_closes = form_closes
        self.saved = False
        self.clicked: list[str] = []

    def goto(self, url, wait_until=None):
        pass

    def wait_for_timeout(self, ms):
        pass

    def is_closed(self):
        return False

    def _labels(self, scope):
        return (self.FORM if scope.get("within") == "textareaForm"
                else self.NAV + self.FORM)

    def evaluate(self, script, argument=None):
        if script is update_report.FIND_ROW:
            return {"searched": argument}
        if script is update_report.DESCRIBE_ROW:
            return {"rowCount": 1, "buttons": [],
                    "firstRowText": f"{update_report.NAME} | View Data Edit"}
        if script is update_report.CLICK_EDIT:
            return {"clicked": "Edit"}
        if script is forms.SURVEY_TEXTAREAS:
            if self.saved and self._form_closes:
                return {"boxes": []}
            return {"boxes": [{"index": 0, "label": "Description"},
                              {"index": 1, "label": "SQL Query", "rows": 20}]}
        if script is forms.FILL_TEXTAREA:
            return {"before": 100, "after": len(argument["text"]),
                    "index": argument["index"]}
        if script is forms.SURVEY_CONTROLS:
            return {"controls": [{"index": i, "label": label, "title": "",
                                  "aria": "", "disabled": False}
                                 for i, label in enumerate(self._labels(argument))]}
        if script is forms.CLICK_CONTROL:
            label = self._labels(argument["scope"])[argument["index"]]
            assert label.casefold() == argument["label"].casefold()
            self.clicked.append(label)
            if label == "Update":
                self.saved = True
            return {"clicked": label}
        if script is forms.READ_VERDICT:
            return self._after_save if self.saved else self._validation
        raise AssertionError("the run reached a step it should not have")


class FakeEditBrowser:
    base = "https://portal.contoso.example"


def _always_save(monkeypatch):
    """Make the SAVE prompt answer SAVE, so only the gate can stop the run."""
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(QInputDialog, "getText",
                        staticmethod(lambda *a, **k: ("SAVE", True)))


class TestTheWholeEditSequence:
    """End to end, with the operator typing SAVE every time.

    That is the honest setup: the operator DID type SAVE on the bad run. The
    prompt is not the protection and never was — it only ever asked whether
    to write whatever was on the form. What has to stop an unvalidated save is
    the run refusing to offer the prompt at all.
    """

    def test_the_bad_runs_own_page_output_now_stops_before_the_prompt(self,
                                                                     monkeypatch):
        # Verbatim from scratch_update_out.txt. Last time this reached the
        # SAVE prompt and 26,349 characters went to the portal unchecked.
        _always_save(monkeypatch)
        page = FakeEditPage(["Rows:", "Validate SQL",
                             "Turn this on for very large reports"])
        reason = update_report.run_steps(FakeEditBrowser(), page, "select 1")
        assert reason is not None
        assert page.clicked == ["Validate SQL"]
        assert not page.saved

    def test_a_rejected_sql_never_reaches_update(self, monkeypatch):
        _always_save(monkeypatch)
        page = FakeEditPage(["Invalid column name 'MonthStart'"])
        reason = update_report.run_steps(FakeEditBrowser(), page, "select 1")
        assert "MonthStart" in reason
        assert not page.saved

    def test_the_nav_item_is_never_the_thing_that_gets_clicked(self, monkeypatch):
        # 'Test Coverage' is at index 2 of this page, ahead of everything.
        _always_save(monkeypatch)
        page = FakeEditPage(["The SQL is valid."])
        update_report.run_steps(FakeEditBrowser(), page, "select 1")
        assert "Test Coverage" not in page.clicked

    def test_a_validated_sql_is_saved(self, monkeypatch):
        # The gate has to open, or the script is never used and the next fix
        # gets pasted into a live form by hand.
        _always_save(monkeypatch)
        page = FakeEditPage(["The SQL is valid."])
        assert update_report.run_steps(FakeEditBrowser(), page, "select 1") is None
        assert page.clicked == ["Validate SQL", "Update"]

    def test_a_save_that_cannot_be_confirmed_is_not_announced_as_done(self,
                                                                     monkeypatch):
        # The old code printed "The corrected SQL was written to the report"
        # whatever came back, because it read nothing after the click.
        _always_save(monkeypatch)
        page = FakeEditPage(["The SQL is valid."], after_save=["Rows:"],
                            form_closes=False)
        reason = update_report.run_steps(FakeEditBrowser(), page, "select 1")
        assert reason is not None
        assert "could not be confirmed" in reason


class TestSayingWhetherTheSaveLanded:
    """The run announced "The corrected SQL was written to the report" without
    reading anything after the click. It happened to be true; nothing in the
    code knew that, and the same line would have printed after a rejection.
    """

    def test_a_closed_edit_form_counts_as_confirmation(self):
        assert save_outcome(verdict_from([]), form_closed=True) == ""

    def test_a_form_still_open_and_silent_is_not_confirmation(self):
        assert save_outcome(verdict_from([]), form_closed=False)

    def test_a_refusal_is_reported_even_if_the_form_closed(self):
        outcome = save_outcome(verdict_from(["Error saving report"]),
                               form_closed=True)
        assert "refused" in outcome

    def test_the_portal_saying_it_saved_is_confirmation(self):
        assert save_outcome(Verdict("passed", "Report saved successfully"),
                            form_closed=False) == ""

class TestAnIconOnlyControlKeepsItsIdentity:
    """A control named ONLY by aria-label must still be re-checked on click.

    choose_control returned `label or title` and dropped aria entirely, so an
    icon-only button matched by its aria-label came back with label ''. That
    empty string is passed to the browser as the expected label, where the
    guard reads `if (expected && ...)` - falsy, so the position re-check is
    skipped and whatever now sits at that index is clicked blind.

    That is the same failure as clicking 'Test Coverage' instead of
    'Validate SQL', only quieter: the safety check is present, reports
    success, and verifies nothing. The portal's row controls ('View Data',
    'Edit', 'Delete') are icon buttons, so this is the live case, not a
    hypothetical one.
    """

    ICON_ONLY = [Control(index=0, label="", title="", aria="Update")]

    def test_it_is_still_found(self):
        assert choose_control(self.ICON_ONLY, "Update").ok

    def test_the_label_is_not_empty(self):
        # An empty label disables the re-check in the browser.
        assert choose_control(self.ICON_ONLY, "Update").label != ""

    def test_the_label_is_the_aria_label(self):
        assert choose_control(self.ICON_ONLY, "Update").label == "Update"

    def test_a_real_label_still_wins_over_aria(self):
        control = Control(index=0, label="Update", title="", aria="Save the report")
        assert choose_control([control], "Update").label == "Update"

    def test_a_title_still_wins_over_aria(self):
        control = Control(index=0, label="", title="Edit", aria="Edit this report")
        assert choose_control([control], "Edit").label == "Edit"
