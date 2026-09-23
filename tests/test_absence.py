"""Holidays and leave, resolved per person — the real inputs to capacity.

The portal's team-wise report charges every person 3 public holidays for August
2026. The holidays page shows the month holds only three records in total, and
they are split by location: 14 and 26 August are Offshore, 3 August is Onshore.
Offshore staff therefore lose 2 days, not 3, and the report understates their
capacity by 7 hours each.

Only Offshore is counted here. Every team member is Offshore, so an Onshore
entry in the calendar is somebody else's holiday and must not cost anyone a day.
"""
from __future__ import annotations

from datetime import date

import pytest

from rmx.core.absence import (CalendarEntry, LeaveRecord, LEAVE_WEIGHTS,
                              OFFSHORE, holidays_in, leave_days_in)

AUG = (date(2026, 8, 1), date(2026, 8, 31))

AUGUST_CALENDAR = [
    CalendarEntry(date(2026, 8, 3), "Simcoe Day", "Holiday", "Onshore"),
    CalendarEntry(date(2026, 8, 14), "Independence Day", "Holiday", "Offshore"),
    CalendarEntry(date(2026, 8, 26), "12 Rabi ul Awwal", "Holiday", "Offshore"),
]


class TestHolidays:
    def test_counts_only_offshore(self):
        # The portal's own report says 3 here. It is counting the Onshore day
        # as well, which is what understates everyone by seven hours.
        assert holidays_in(AUGUST_CALENDAR, *AUG) == 2

    def test_ignores_a_holiday_outside_the_window(self):
        calendar = AUGUST_CALENDAR + [
            CalendarEntry(date(2026, 6, 26), "10th Moharram", "Holiday", OFFSHORE)]
        assert holidays_in(calendar, *AUG) == 2

    def test_a_weekend_holiday_costs_nothing(self):
        # 15 Aug 2026 is a Saturday. It was never capacity, so removing it
        # would subtract a day that was never counted in the first place.
        calendar = AUGUST_CALENDAR + [
            CalendarEntry(date(2026, 8, 15), "Weekend one", "Holiday", OFFSHORE)]
        assert holidays_in(calendar, *AUG) == 2

    def test_a_working_day_entry_is_not_a_holiday(self):
        # The calendar carries "Working Day" rows too - overtime Saturdays.
        calendar = AUGUST_CALENDAR + [
            CalendarEntry(date(2026, 8, 20), "Extra shift", "Working Day", OFFSHORE)]
        assert holidays_in(calendar, *AUG) == 2

    def test_the_same_day_listed_twice_costs_one_day(self):
        calendar = AUGUST_CALENDAR + [
            CalendarEntry(date(2026, 8, 14), "Duplicate", "Holiday", OFFSHORE)]
        assert holidays_in(calendar, *AUG) == 2

    def test_a_location_in_the_wrong_case_is_not_silently_dropped(self):
        # Weekly Time Reports learned this one: a mis-cased location matched
        # nothing and shifted every average by about 20%.
        calendar = [CalendarEntry(date(2026, 8, 14), "Indep", "Holiday", "OFFSHORE")]
        assert holidays_in(calendar, *AUG) == 1


class TestLeave:
    def test_a_single_day_of_leave_costs_a_day(self):
        records = [LeaveRecord("kai", "Leave", date(2026, 8, 5), date(2026, 8, 5))]
        assert leave_days_in(records, "kai", *AUG) == 1.0

    def test_a_half_day_costs_half(self):
        records = [LeaveRecord("kai", "Half Day", date(2026, 8, 5), date(2026, 8, 5))]
        assert leave_days_in(records, "kai", *AUG) == 0.5

    def test_sick_leave_costs_a_full_day(self):
        records = [LeaveRecord("kai", "Sick", date(2026, 8, 5), date(2026, 8, 5))]
        assert leave_days_in(records, "kai", *AUG) == 1.0

    def test_being_late_costs_nothing(self):
        # Deliberate. Weighting LateIn/EarlyOut above zero SHRINKS expected
        # work days, which makes a late person read better than a punctual one.
        records = [LeaveRecord("kai", "LateIn/EarlyOut",
                               date(2026, 8, 5), date(2026, 8, 5))]
        assert leave_days_in(records, "kai", *AUG) == 0.0

    def test_a_range_counts_every_working_day_it_covers(self):
        # Mon 3 Aug to Fri 7 Aug is five working days.
        records = [LeaveRecord("kai", "Leave", date(2026, 8, 3), date(2026, 8, 7))]
        assert leave_days_in(records, "kai", *AUG) == 5.0

    def test_a_range_spanning_a_weekend_does_not_count_it(self):
        # Fri 7 Aug to Mon 10 Aug is two working days, not four.
        records = [LeaveRecord("kai", "Leave", date(2026, 8, 7), date(2026, 8, 10))]
        assert leave_days_in(records, "kai", *AUG) == 2.0

    def test_leave_is_clipped_to_the_reporting_window(self):
        # Starts in July, ends in August. Only the August part is August's.
        records = [LeaveRecord("kai", "Leave", date(2026, 7, 29), date(2026, 8, 4))]
        assert leave_days_in(records, "kai", *AUG) == 2.0

    def test_only_the_named_person_is_counted(self):
        records = [LeaveRecord("ivory", "Leave", date(2026, 8, 5), date(2026, 8, 5))]
        assert leave_days_in(records, "kai", *AUG) == 0.0

    def test_an_unknown_leave_type_costs_a_full_day(self):
        # Safer to over-count than to hand back capacity nobody had. A new
        # portal type must never be silently free.
        records = [LeaveRecord("kai", "Bereavement",
                               date(2026, 8, 5), date(2026, 8, 5))]
        assert leave_days_in(records, "kai", *AUG) == 1.0

    def test_several_records_add_up(self):
        records = [
            LeaveRecord("kai", "Leave", date(2026, 8, 3), date(2026, 8, 4)),
            LeaveRecord("kai", "Half Day", date(2026, 8, 6), date(2026, 8, 6)),
        ]
        assert leave_days_in(records, "kai", *AUG) == 2.5

    def test_a_reversed_range_is_ignored_rather_than_counted_backwards(self):
        records = [LeaveRecord("kai", "Leave", date(2026, 8, 10), date(2026, 8, 3))]
        assert leave_days_in(records, "kai", *AUG) == 0.0

    def test_the_weights_are_one_table_not_scattered_conditionals(self):
        assert LEAVE_WEIGHTS["leave"] == 1.0
        assert LEAVE_WEIGHTS["half day"] == 0.5
        assert LEAVE_WEIGHTS["latein/earlyout"] == 0.0


class TestLeaveCountsDaysNotRecords:
    """A person cannot be absent twice on the same day.

    The portal's leave table holds genuine duplicates and overlaps. Measured on
    the live table, 15 of 100 records were exact repeats — same person, same
    type, same dates — and cameron.monroe had three overlapping Leave records
    covering two days:

        1090  Leave  21 Sep -> 21 Sep
        1109  Leave  21 Sep -> 22 Sep
        1107  Leave  22 Sep -> 22 Sep

    Summing records counts 21 September twice and 22 September twice. Measured
    against real data, summing records doubled leave for affected people:
    lane.whitaker 3.0 against a true 1.5, oliver.dakota 2.0 against 1.0.

    Leave is therefore resolved per DAY. Each date carries the heaviest weight
    claimed for it and is counted once. That is also the only reading that
    makes sense of a half day and a full day recorded on the same date: the
    person was away, so the day is gone.
    """

    def test_an_exact_duplicate_costs_one_day_not_two(self):
        records = [
            LeaveRecord("kai", "Leave", date(2026, 9, 14), date(2026, 9, 14)),
            LeaveRecord("kai", "Leave", date(2026, 9, 14), date(2026, 9, 14)),
        ]
        assert leave_days_in(records, "kai", date(2026, 9, 1),
                             date(2026, 9, 30)) == 1.0

    def test_overlapping_ranges_do_not_double_count_shared_days(self):
        # cameron.monroe's real shape: three records, two days.
        records = [
            LeaveRecord("a", "Leave", date(2026, 9, 21), date(2026, 9, 21)),
            LeaveRecord("a", "Leave", date(2026, 9, 21), date(2026, 9, 22)),
            LeaveRecord("a", "Leave", date(2026, 9, 22), date(2026, 9, 22)),
        ]
        assert leave_days_in(records, "a", date(2026, 9, 1),
                             date(2026, 9, 30)) == 2.0

    def test_a_full_day_beats_a_half_day_on_the_same_date(self):
        # Away all day is away all day; the lighter record cannot reduce it.
        records = [
            LeaveRecord("h", "Half Day", date(2026, 9, 7), date(2026, 9, 7)),
            LeaveRecord("h", "Leave", date(2026, 9, 7), date(2026, 9, 7)),
        ]
        assert leave_days_in(records, "h", date(2026, 9, 1),
                             date(2026, 9, 30)) == 1.0

    def test_order_does_not_change_the_answer(self):
        forward = [
            LeaveRecord("h", "Leave", date(2026, 9, 7), date(2026, 9, 7)),
            LeaveRecord("h", "Half Day", date(2026, 9, 7), date(2026, 9, 7)),
        ]
        assert leave_days_in(forward, "h", date(2026, 9, 1),
                             date(2026, 9, 30)) == 1.0

    def test_two_duplicated_half_days_cost_half_a_day(self):
        records = [
            LeaveRecord("t", "Half Day", date(2026, 9, 21), date(2026, 9, 21)),
            LeaveRecord("t", "Half Day", date(2026, 9, 21), date(2026, 9, 21)),
        ]
        assert leave_days_in(records, "t", date(2026, 9, 1),
                             date(2026, 9, 30)) == 0.5

    def test_being_late_never_displaces_real_leave(self):
        records = [
            LeaveRecord("w", "Leave", date(2026, 9, 7), date(2026, 9, 7)),
            LeaveRecord("w", "LateIn/EarlyOut", date(2026, 9, 7), date(2026, 9, 7)),
        ]
        assert leave_days_in(records, "w", date(2026, 9, 1),
                             date(2026, 9, 30)) == 1.0

    def test_separate_days_still_add_up(self):
        records = [
            LeaveRecord("h", "Leave", date(2026, 9, 7), date(2026, 9, 7)),
            LeaveRecord("h", "Leave", date(2026, 9, 14), date(2026, 9, 14)),
            LeaveRecord("h", "Half Day", date(2026, 9, 18), date(2026, 9, 18)),
        ]
        assert leave_days_in(records, "h", date(2026, 9, 1),
                             date(2026, 9, 30)) == 2.5

    def test_duplicates_belonging_to_different_people_are_both_counted(self):
        records = [
            LeaveRecord("a", "Leave", date(2026, 9, 7), date(2026, 9, 7)),
            LeaveRecord("b", "Leave", date(2026, 9, 7), date(2026, 9, 7)),
        ]
        window = (date(2026, 9, 1), date(2026, 9, 30))
        assert leave_days_in(records, "a", *window) == 1.0
        assert leave_days_in(records, "b", *window) == 1.0


class TestLeaveOnAHolidayIsNotCountedTwice:
    """A leave range spanning a public holiday: the holiday already removed
    that day, so leave must not remove it again. Real case: 10 Aug -> 11 Sep
    spans 14 August."""

    def test_the_holiday_inside_the_range_is_skipped(self):
        records = [LeaveRecord("a", "Leave", date(2026, 8, 10), date(2026, 8, 14))]
        assert leave_days_in(records, "a", date(2026, 8, 1), date(2026, 8, 31),
                             holidays={date(2026, 8, 14)}) == 4.0

    def test_capacity_loses_the_day_once(self):
        from rmx.core.assemble import Period, capacity_from_calendar
        holidays = [CalendarEntry(day=date(2026, 8, 14), name="Independence Day",
                                  entry_type="Holiday", location=OFFSHORE)]
        leave = [LeaveRecord("a", "Leave", date(2026, 8, 10), date(2026, 8, 14))]
        period = Period(start=date(2026, 8, 10), end=date(2026, 8, 14),
                        label="t")
        cap = capacity_from_calendar("a", period, holidays, leave)
        # 5 weekdays = 1 holiday + 4 leave days. Counting the holiday as leave
        # too would claim 6 days out of 5, hidden by the clamp at zero.
        assert cap.public_holidays == 1
        assert cap.leave_days == 4.0
        assert cap.net_days == 0.0
