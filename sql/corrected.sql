/* ===================================================================
   Team wise report - copy (corrected, rolling year)
   Corrected copy. The original is untouched.

   The name above is the name this report has ON THE PORTAL and the name
   the app searches for. Changing one without the other leaves the app
   reading the old report while the corrected one sits beside it.

   FIX 1  Holidays are filtered to Offshore. The original
          charged everyone every holiday: August 2026 held 3 records,
          only 2 Offshore, so all 57 people lost a day they had.
   FIX 2  LateIn/EarlyOut weighs 0. The original's ELSE 1 charged it as
          a full day off - 45 records across 21 people in September,
          315 hours of capacity removed from people who were present.
   FIX 3  One leave row per user per day. The LEFT JOIN multiplied rows
          on duplicate or overlapping leave, inflating WorkingDaysInMonth
          AND UserHolidays together - which is why V: Total Working Days
          read 22 to 26 in a 22-weekday month.
   FIX 4  A rolling year, not the current month, so past and future
          periods can be answered from one export.
   FIX 5  The two detail columns are per MONTH, and each burned ticket
          carries the days it was worked on. They used to scan the whole
          year regardless of the row's month, so every one of a person's
          fifteen rows held the same year-long list: September's header
          read 116 burned hours and the breakdown behind it listed a
          year of tickets adding to 1,842. It also made the export 17MB.
   FIX 6  The Team Total [Employees] list is per month. Capacity now holds
          one row per person per month, so without that the list repeated
          every member fifteen times while the Headcount beside it, built
          with COUNT(DISTINCT), read correctly - two columns on one row
          openly contradicting each other.

   Worked example - Underwood Keller, September 2026:
     original: 20 working days, 140h capacity  (late twice = 2 days off)
     this:     22 working days, 154h capacity
   =================================================================== */

/*
Current Month Capacity Dashboard
- Current month automatically
- Capacity = 7 hours per working day
- Excludes weekends, public holidays and user holidays
- Half Day leave counts as 0.5 day
- Duration stored in HOURS
- Sprinted Hours   = burned on tickets currently in an active sprint
- Non-Sprinted Hrs = burned on tickets NOT in any active sprint
- Allocated Hours  = sum of bug_assigning.assigned_hours overlapping this month

VERIFICATION COLUMNS (suffix [V]) let you trace every calculation:
  Working Days          = WorkingDaysInMonth [V] - PublicHolidays [V] - UserHolidays [V]
  Monthly Capacity      = Working Days * 7
  Expected Burn Today   = WorkingDaysTillToday [V] - PublicHolidaysTillToday [V] - UserHolidaysTillToday [V] * 7
  Short/Extra           = Burned Till Today [V] - Expected Burn Till Today
  Utilization %         = Burned Till Today [V] / Expected Burn Till Today * 100
  Sprinted + Non-Sprinted should equal Actual Burned Hours
  Sprinted Tickets [V] + Non-Sprinted Tickets [V] should equal Total Tickets [V]
*/

SET DATEFIRST 1;
DECLARE @UserId     INT = 76;
DECLARE @IsTeamLead BIT = 1;

DECLARE @Today     DATE = CAST(GETDATE() AS DATE);
-- FIX 4: a full rolling year, not just the current month, so any past
-- or future period can be answered from one export.
DECLARE @StartDate DATE = DATEFROMPARTS(YEAR(@Today) - 1, MONTH(@Today), 1);
DECLARE @EndDate   DATE = EOMONTH(DATEADD(MONTH, 2, @Today));

;WITH Calendar AS
(
    -- walked one day at a time, so MAXRECURSION was a hard ceiling on
    -- how many days the report could cover - fine for one month, not
    -- for a rolling year. This has no such limit.
    SELECT TOP (DATEDIFF(DAY, @StartDate, @EndDate) + 1)
           DATEADD(DAY,
                   ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) - 1,
                   @StartDate) AS WorkDate
    FROM   sys.all_objects a
    CROSS JOIN sys.all_objects b
),
WorkingDays AS
(
    SELECT WorkDate
    FROM   Calendar
    WHERE  DATEPART(WEEKDAY, WorkDate) BETWEEN 1 AND 5
),
Months AS
(
    -- One row per month the report covers. Everything downstream groups by
    -- this, which is what lets a past or future month be asked for.
    SELECT DISTINCT DATEFROMPARTS(YEAR(WorkDate), MONTH(WorkDate), 1) AS MonthStart
    FROM   WorkingDays
),
Employees AS
(
    SELECT
        u.us_id,
        u.us_firstname + ' ' + u.us_lastname AS EmployeeName,
        u.us_username                         AS Username,
        d.department_name                     AS Department,
        u.us_team                             AS Team
    FROM users u
    LEFT JOIN department d ON d.department_name = u.us_department
    WHERE u.us_org        = 1
      AND u.us_active     = 1
      AND u.us_department <> 'Management'
),
Capacity AS
(
    SELECT
        e.us_id,
        e.EmployeeName,
        e.Username,
        e.Department,
        e.Team,

        DATEFROMPARTS(YEAR(w.WorkDate), MONTH(w.WorkDate), 1)         AS MonthStart,
        COUNT(*)                                                      AS WorkingDaysInMonth,

        SUM(CASE WHEN h.ID IS NOT NULL THEN 1 ELSE 0 END)            AS PublicHolidays,

        SUM(CASE
                WHEN uh.ID IS NULL          THEN 0
                WHEN uht.NAME = 'Half Day'          THEN 0.5
                -- FIX 2: late is not absent. It means less of the day was
                -- delivered, not that the day did not exist.
                WHEN uht.NAME = 'LateIn/EarlyOut'   THEN 0
                ELSE 1
            END)                                                      AS UserHolidays,

        SUM(CASE WHEN w.WorkDate <= @Today THEN 1 ELSE 0 END)        AS WorkingDaysTillToday,

        SUM(CASE
                WHEN w.WorkDate <= @Today AND h.ID IS NOT NULL THEN 1
                ELSE 0
            END)                                                      AS PublicHolidaysTillToday,

        SUM(CASE
                WHEN w.WorkDate > @Today    THEN 0
                WHEN uh.ID IS NULL          THEN 0
                WHEN uht.NAME = 'Half Day'          THEN 0.5
                -- FIX 2: late is not absent. It means less of the day was
                -- delivered, not that the day did not exist.
                WHEN uht.NAME = 'LateIn/EarlyOut'   THEN 0
                ELSE 1
            END)                                                      AS UserHolidaysTillToday

    FROM Employees e
    CROSS JOIN WorkingDays w

    LEFT JOIN HOLIDAYS h
        ON  h.IS_DELETED        = 0
        AND CAST(h.DATE AS DATE) = w.WorkDate
        -- FIX 1: Offshore holidays only. Everyone here is Offshore, so an
        -- Onshore entry belongs to somebody else and must not cost a day.
        -- August 2026 held 3 holiday records, only 2 of them Offshore.
        AND h.LOCATION           = 'Offshore'

    -- FIX 3: ONE row per user per day. The plain LEFT JOIN multiplied rows
    -- when a day carried duplicate or overlapping leave records, which
    -- inflated COUNT(*) AS WorkingDaysInMonth and the absence together.
    OUTER APPLY (
        SELECT TOP 1 uh2.ID, uh2.USER_HOLIDAYS_TYPE_ID
        FROM   user_holidays uh2
        JOIN   user_holidays_type t2 ON t2.ID = uh2.USER_HOLIDAYS_TYPE_ID
                                    AND t2.IS_DELETED = 0
        WHERE  uh2.IS_DELETED = 0
          AND  uh2.USER_ID    = e.us_id
          AND  w.WorkDate BETWEEN CAST(uh2.FROM_DATE AS DATE)
                              AND CAST(uh2.TO_DATE   AS DATE)
        -- heaviest absence wins the day: a full day beats a half day,
        -- and a half day beats merely being late.
        ORDER BY CASE t2.NAME WHEN 'LateIn/EarlyOut' THEN 0
                              WHEN 'Half Day'        THEN 1
                              ELSE 2 END DESC
    ) uh

    LEFT JOIN user_holidays_type uht
        ON  uht.ID         = uh.USER_HOLIDAYS_TYPE_ID
        AND uht.IS_DELETED = 0

    GROUP BY e.us_id, e.EmployeeName, e.Username, e.Department, e.Team,
             DATEFROMPARTS(YEAR(w.WorkDate), MONTH(w.WorkDate), 1)
),

-- Active sprint membership lookup (used for sprinted/non-sprinted split)
ActiveSprintTickets AS
(
    SELECT DISTINCT bg_id
    FROM   sprint_bugs
    WHERE  bg_state            IN (1)
      AND  ISNULL(is_deleted, 0) = 0
),

TaskSummary AS
(
    SELECT
        t.USER_ID,
        DATEFROMPARTS(YEAR(t.TASK_DATE), MONTH(t.TASK_DATE), 1) AS MonthStart,
        SUM(t.DURATION)                                                   AS BurnedHoursMonth,
        SUM(CASE WHEN t.TASK_DATE <= @Today THEN t.DURATION ELSE 0 END)   AS BurnedHoursTillToday,
        COUNT(DISTINCT t.PORTAL_ID)                                        AS TotalTickets,

        -- Hours burned on tickets that are in an active sprint
        SUM(CASE WHEN ast.bg_id IS NOT NULL THEN t.DURATION ELSE 0 END)   AS SprintedHoursMonth,

        -- Hours burned on tickets that are NOT in any active sprint
        SUM(CASE WHEN ast.bg_id IS NULL     THEN t.DURATION ELSE 0 END)   AS NonSprintedHoursMonth,

        -- Ticket counts for verification
        COUNT(DISTINCT CASE WHEN ast.bg_id IS NOT NULL THEN t.PORTAL_ID END) AS SprintedTicketCount,
        COUNT(DISTINCT CASE WHEN ast.bg_id IS NULL     THEN t.PORTAL_ID END) AS NonSprintedTicketCount

    FROM task t
    LEFT JOIN ActiveSprintTickets ast
        ON  ast.bg_id = t.PORTAL_ID

    WHERE t.IS_DELETED = 0
      AND t.TASK_DATE >= @StartDate
      AND t.TASK_DATE <  DATEADD(DAY, 1, @EndDate)

    GROUP BY t.USER_ID,
             DATEFROMPARTS(YEAR(t.TASK_DATE), MONTH(t.TASK_DATE), 1)
),

-- Allocated hours: bug_assigning entries overlapping the current month
AllocatedHours AS
(
    SELECT
        ba.assign_to               AS USER_ID,
        m.MonthStart,
        SUM(ba.assigned_hours)     AS AllocatedHoursMonth,
        COUNT(DISTINCT sb.bg_id)   AS AllocatedTicketCount,
        COUNT(DISTINCT ba.id)      AS AllocatedEntryCount,   -- number of allocation rows (one ticket can have multiple)
        MIN(ba.start_date)         AS EarliestAllocationStart,
        MAX(ba.end_date)           AS LatestAllocationEnd
    FROM   bug_assigning ba
    CROSS JOIN Months m
    INNER JOIN sprint_bugs sb
        ON  sb.id                    = ba.sprint_bugs_id
        AND sb.bg_state             IN (1)
        AND ISNULL(sb.is_deleted, 0) = 0
    WHERE  ISNULL(ba.is_deleted, 0) = 0
      -- Allocation window overlaps THAT month, the same overlapping rule
      -- the original applied to its single month.
      AND  ba.start_date <= EOMONTH(m.MonthStart)
      AND  ba.end_date   >= m.MonthStart
    GROUP BY ba.assign_to, m.MonthStart
),

TicketSummary AS
(
    -- FIX 5 - one row per person PER MONTH.
    --
    -- This used to key on the person alone, with both lists scanning the whole
    -- rolling year. Every one of a person's fifteen monthly rows therefore
    -- carried the SAME year-long ticket list, byte for byte, while the burned
    -- TOTAL beside it was correctly monthly. Clicking September's 116 burned
    -- hours opened a list of a year's tickets summing to roughly 1,000 - the
    -- headline right, the breakdown behind it wrong, which is the worst way
    -- round. It also made the export 17MB.
    --
    -- The burn date is now printed against each ticket as well, so the list
    -- can be narrowed further by a date filter inside the app.
    SELECT
        e.us_id      AS USER_ID,
        m.MonthStart AS MonthStart,

        -- Burned tickets list (for spot-checking)
        STUFF
        (
            (
                SELECT
                    ' | '
                    + CAST(x.bg_id AS VARCHAR(20))
                    + ' - '
                    + x.bg_short_desc
                    + ' ('
                    + CAST(x.BurnedHours AS VARCHAR(20))
                    + 'h)'
                    + CASE WHEN x.IsSprinted = 1 THEN ' [SP]' ELSE ' [NS]' END
                    + ' ' + CONVERT(VARCHAR(10), x.FirstBurn, 120)
                    + ' to ' + CONVERT(VARCHAR(10), x.LastBurn, 120)
                FROM
                (
                    SELECT
                        b.bg_id,
                        b.bg_short_desc,
                        CAST(SUM(t2.DURATION) AS DECIMAL(10,2)) AS BurnedHours,
                        MAX(CASE WHEN ast.bg_id IS NOT NULL THEN 1 ELSE 0 END) AS IsSprinted,
                        MIN(t2.TASK_DATE) AS FirstBurn,
                        MAX(t2.TASK_DATE) AS LastBurn
                    FROM task t2
                    INNER JOIN bugs b ON b.bg_id = t2.PORTAL_ID
                    LEFT JOIN ActiveSprintTickets ast ON ast.bg_id = t2.PORTAL_ID
                    WHERE t2.USER_ID    = e.us_id
                      AND t2.IS_DELETED = 0
                      AND t2.TASK_DATE >= m.MonthStart
                      AND t2.TASK_DATE <  DATEADD(DAY, 1, EOMONTH(m.MonthStart))
                    GROUP BY b.bg_id, b.bg_short_desc
                ) x
                ORDER BY x.IsSprinted DESC, x.bg_id
                FOR XML PATH(''), TYPE
            ).value('.', 'nvarchar(max)')
        , 1, 3, '')                   AS TicketDetails,

        -- Allocated tickets list (for spot-checking)
        STUFF
        (
            (
                SELECT DISTINCT ' | ' + CAST(sb2.bg_id AS VARCHAR(20))
                               + ' (' + CAST(CAST(ba2.assigned_hours AS DECIMAL(10,2)) AS VARCHAR(20)) + 'h'
                               + ' ' + CONVERT(VARCHAR(10), ba2.start_date, 120)
                               + ' to ' + CONVERT(VARCHAR(10), ba2.end_date, 120) + ')'
                FROM bug_assigning ba2
                INNER JOIN sprint_bugs sb2
                    ON sb2.id = ba2.sprint_bugs_id
                    AND sb2.bg_state IN (1)
                    AND ISNULL(sb2.is_deleted, 0) = 0
                WHERE ba2.assign_to = e.us_id
                  AND ISNULL(ba2.is_deleted, 0) = 0
                  AND ba2.start_date <= EOMONTH(m.MonthStart)
                  AND ba2.end_date   >= m.MonthStart
                FOR XML PATH(''), TYPE
            ).value('.', 'nvarchar(max)')
        , 1, 3, '')                   AS AllocationDetails

    FROM Employees e
    CROSS JOIN Months m
)

SELECT * FROM (

-- ═══════════════════════════════════════════════════════════════════
-- PART A: Individual employee rows (all detail columns)
-- ═══════════════════════════════════════════════════════════════════
SELECT

    -- ── Row type marker ────────────────────────────────────────────
    'Employee'                                                                         AS [Row Type],

    -- ── Identity ───────────────────────────────────────────────────
    ISNULL(c.Team, 'Unassigned')                                                       AS [Team],
    c.EmployeeName                                                                     AS [Employee Name],
    c.Username                                                                         AS [Username],
    c.Department                                                                       AS [Department],
    1                                                                                  AS [Headcount],
    c.EmployeeName                                                                     AS [Employees],

    -- ── Period reference ───────────────────────────────────────────
    c.MonthStart                                                                         AS [Period Start],
    EOMONTH(c.MonthStart)                                                                           AS [Period End],
    @Today                                                                             AS [As Of Today],

    -- ── Main summary columns ───────────────────────────────────────
    (c.WorkingDaysInMonth  - c.PublicHolidays - c.UserHolidays)                        AS [Working Days],
    (c.WorkingDaysInMonth  - c.PublicHolidays - c.UserHolidays) * 7                    AS [Monthly Capacity (Hours)],
    ISNULL(ah.AllocatedHoursMonth, 0)                                                  AS [Allocated Hours],
    (c.WorkingDaysTillToday - c.PublicHolidaysTillToday - c.UserHolidaysTillToday) * 7 AS [Expected Burn Till Today],
    ISNULL(ts.BurnedHoursMonth, 0)                                                     AS [Actual Burned Hours],
    ISNULL(ts.SprintedHoursMonth, 0)                                                   AS [Sprinted Hours],
    ISNULL(ts.NonSprintedHoursMonth, 0)                                                AS [Non-Sprinted Hours],
    ISNULL(ts.BurnedHoursTillToday, 0)
    - (c.WorkingDaysTillToday - c.PublicHolidaysTillToday - c.UserHolidaysTillToday) * 7
                                                                                       AS [Short/Extra Hours till Today],
    CASE
        WHEN (c.WorkingDaysTillToday - c.PublicHolidaysTillToday - c.UserHolidaysTillToday) * 7 = 0
        THEN 0
        ELSE ROUND(
            ISNULL(ts.BurnedHoursTillToday, 0) * 100.0
            / ((c.WorkingDaysTillToday - c.PublicHolidaysTillToday - c.UserHolidaysTillToday) * 7),
            2)
    END                                                                                AS [Current Utilization Percent],

    -- ── Verification: day counts ───────────────────────────────────
    c.WorkingDaysInMonth                                                               AS [V: Total Working Days],
    c.PublicHolidays                                                                   AS [V: Public Holidays],
    c.UserHolidays                                                                     AS [V: User Holidays],
    c.WorkingDaysTillToday                                                             AS [V: Working Days Till Today],
    c.PublicHolidaysTillToday                                                          AS [V: Public Holidays Till Today],
    c.UserHolidaysTillToday                                                            AS [V: User Holidays Till Today],

    -- ── Verification: burn breakdown ──────────────────────────────
    ISNULL(ts.BurnedHoursTillToday, 0)                                                 AS [V: Burned Hours Till Today],
    ISNULL(ts.TotalTickets, 0)                                                         AS [V: Total Tickets],
    ISNULL(ts.SprintedTicketCount, 0)                                                  AS [V: Sprinted Tickets],
    ISNULL(ts.NonSprintedTicketCount, 0)                                               AS [V: Non-Sprinted Tickets],

    -- ── Verification: allocation breakdown ────────────────────────
    ISNULL(ah.AllocatedTicketCount, 0)                                                 AS [V: Allocated Tickets],
    ISNULL(ah.AllocatedEntryCount, 0)                                                  AS [V: Allocation Rows],
    ah.EarliestAllocationStart                                                         AS [V: First Allocation Date],
    ah.LatestAllocationEnd                                                             AS [V: Last Allocation Date],

    -- ── Verification: ticket & allocation detail lists ─────────────
    tk.TicketDetails                                                                   AS [V: Burned Tickets Detail ],--([SP]=sprinted [NS]=non-sprinted)
    tk.AllocationDetails                                                               AS [V: Allocation Detail]

FROM Capacity c
LEFT JOIN TaskSummary    ts ON ts.USER_ID = c.us_id
                                    AND ts.MonthStart = c.MonthStart
LEFT JOIN AllocatedHours ah ON ah.USER_ID = c.us_id
                                    AND ah.MonthStart = c.MonthStart
LEFT JOIN TicketSummary  tk ON tk.USER_ID = c.us_id
                                    AND tk.MonthStart = c.MonthStart

UNION ALL

-- ═══════════════════════════════════════════════════════════════════
-- PART B: Team total rows (aggregated, NULLs for employee columns)
-- ═══════════════════════════════════════════════════════════════════
SELECT

    -- ── Row type marker ────────────────────────────────────────────
    'Team Total'                                                                       AS [Row Type],

    -- ── Identity ───────────────────────────────────────────────────
    ISNULL(c.Team, 'Unassigned')                                                       AS [Team],
    NULL                                                                               AS [Employee Name],
    NULL                                                                               AS [Username],
    NULL                                                                               AS [Department],
    COUNT(DISTINCT c.us_id)                                                            AS [Headcount],
    STUFF((
        -- FIX 6 - Capacity now holds one row per person PER MONTH, so
        -- without the month this listed every member fifteen times while
        -- the Headcount column beside it (COUNT DISTINCT) read correctly.
        SELECT ', ' + c2.EmployeeName
        FROM Capacity c2
        WHERE ISNULL(c2.Team, 'Unassigned') = ISNULL(c.Team, 'Unassigned')
          AND c2.MonthStart = c.MonthStart
        ORDER BY c2.EmployeeName
        FOR XML PATH(''), TYPE
    ).value('.', 'nvarchar(max)'), 1, 2, '')                                           AS [Employees],

    -- ── Period reference ───────────────────────────────────────────
    c.MonthStart                                                                         AS [Period Start],
    EOMONTH(c.MonthStart)                                                                           AS [Period End],
    @Today                                                                             AS [As Of Today],

    -- ── Main summary columns (summed across team) ──────────────────
    SUM(c.WorkingDaysInMonth  - c.PublicHolidays - c.UserHolidays)                    AS [Working Days],
    SUM(c.WorkingDaysInMonth  - c.PublicHolidays - c.UserHolidays) * 7                AS [Monthly Capacity (Hours)],
    SUM(ISNULL(ah.AllocatedHoursMonth, 0))                                             AS [Allocated Hours],
    SUM(c.WorkingDaysTillToday - c.PublicHolidaysTillToday - c.UserHolidaysTillToday) * 7
                                                                                       AS [Expected Burn Till Today],
    SUM(ISNULL(ts.BurnedHoursMonth, 0))                                                AS [Actual Burned Hours],
    SUM(ISNULL(ts.SprintedHoursMonth, 0))                                              AS [Sprinted Hours],
    SUM(ISNULL(ts.NonSprintedHoursMonth, 0))                                           AS [Non-Sprinted Hours],
    SUM(ISNULL(ts.BurnedHoursTillToday, 0))
    - SUM(c.WorkingDaysTillToday - c.PublicHolidaysTillToday - c.UserHolidaysTillToday) * 7
                                                                                       AS [Short/Extra Hours till Today],
    CASE
        WHEN SUM(c.WorkingDaysTillToday - c.PublicHolidaysTillToday - c.UserHolidaysTillToday) * 7 = 0
        THEN 0
        ELSE ROUND(
            SUM(ISNULL(ts.BurnedHoursTillToday, 0)) * 100.0
            / (SUM(c.WorkingDaysTillToday - c.PublicHolidaysTillToday - c.UserHolidaysTillToday) * 7),
            2)
    END                                                                                AS [Current Utilization Percent],

    -- ── Verification: day counts (summed) ─────────────────────────
    SUM(c.WorkingDaysInMonth)                                                          AS [V: Total Working Days],
    SUM(c.PublicHolidays)                                                              AS [V: Public Holidays],
    SUM(c.UserHolidays)                                                                AS [V: User Holidays],
    SUM(c.WorkingDaysTillToday)                                                        AS [V: Working Days Till Today],
    SUM(c.PublicHolidaysTillToday)                                                     AS [V: Public Holidays Till Today],
    SUM(c.UserHolidaysTillToday)                                                       AS [V: User Holidays Till Today],

    -- ── Verification: burn breakdown (summed) ─────────────────────
    SUM(ISNULL(ts.BurnedHoursTillToday, 0))                                            AS [V: Burned Hours Till Today],
    SUM(ISNULL(ts.TotalTickets, 0))                                                    AS [V: Total Tickets],
    SUM(ISNULL(ts.SprintedTicketCount, 0))                                             AS [V: Sprinted Tickets],
    SUM(ISNULL(ts.NonSprintedTicketCount, 0))                                          AS [V: Non-Sprinted Tickets],

    -- ── Verification: allocation breakdown (summed) ───────────────
    SUM(ISNULL(ah.AllocatedTicketCount, 0))                                            AS [V: Allocated Tickets],
    SUM(ISNULL(ah.AllocatedEntryCount, 0))                                             AS [V: Allocation Rows],
    NULL                                                                               AS [V: First Allocation Date],
    NULL                                                                               AS [V: Last Allocation Date],

    -- Detail lists are per-employee; NULL on team total rows
    NULL                                                                               AS [V: Burned Tickets Detail ],--([SP]=sprinted [NS]=non-sprinted)
    NULL                                                                               AS [V: Allocation Detail]

FROM Capacity c
LEFT JOIN TaskSummary    ts ON ts.USER_ID = c.us_id
                                    AND ts.MonthStart = c.MonthStart
LEFT JOIN AllocatedHours ah ON ah.USER_ID = c.us_id
                                    AND ah.MonthStart = c.MonthStart
LEFT JOIN TicketSummary  tk ON tk.USER_ID = c.us_id
                                    AND tk.MonthStart = c.MonthStart

GROUP BY ISNULL(c.Team, 'Unassigned'), c.MonthStart

) AS AllRows

-- Employees sort first within each team; Team Total row appears last
ORDER BY [Team],
         CASE [Row Type] WHEN 'Team Total' THEN 1 ELSE 0 END,
         [Employee Name]

;
