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
DECLARE @StartDate DATE = DATEFROMPARTS(YEAR(@Today), MONTH(@Today), 1);
DECLARE @EndDate   DATE = EOMONTH(@Today);

;WITH Calendar AS
(
    SELECT @StartDate AS WorkDate
    UNION ALL
    SELECT DATEADD(DAY, 1, WorkDate)
    FROM   Calendar
    WHERE  WorkDate < @EndDate
),
WorkingDays AS
(
    SELECT WorkDate
    FROM   Calendar
    WHERE  DATEPART(WEEKDAY, WorkDate) BETWEEN 1 AND 5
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

        COUNT(*)                                                      AS WorkingDaysInMonth,

        SUM(CASE WHEN h.ID IS NOT NULL THEN 1 ELSE 0 END)            AS PublicHolidays,

        SUM(CASE
                WHEN uh.ID IS NULL          THEN 0
                WHEN uht.NAME = 'Half Day'  THEN 0.5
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
                WHEN uht.NAME = 'Half Day'  THEN 0.5
                ELSE 1
            END)                                                      AS UserHolidaysTillToday

    FROM Employees e
    CROSS JOIN WorkingDays w

    LEFT JOIN HOLIDAYS h
        ON  h.IS_DELETED        = 0
        AND CAST(h.DATE AS DATE) = w.WorkDate

    LEFT JOIN user_holidays uh
        ON  uh.IS_DELETED = 0
        AND uh.USER_ID    = e.us_id
        AND w.WorkDate BETWEEN CAST(uh.FROM_DATE AS DATE)
                           AND CAST(uh.TO_DATE   AS DATE)

    LEFT JOIN user_holidays_type uht
        ON  uht.ID         = uh.USER_HOLIDAYS_TYPE_ID
        AND uht.IS_DELETED = 0

    GROUP BY e.us_id, e.EmployeeName, e.Username, e.Department, e.Team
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

    GROUP BY t.USER_ID
),

-- Allocated hours: bug_assigning entries overlapping the current month
AllocatedHours AS
(
    SELECT
        ba.assign_to               AS USER_ID,
        SUM(ba.assigned_hours)     AS AllocatedHoursMonth,
        COUNT(DISTINCT sb.bg_id)   AS AllocatedTicketCount,
        COUNT(DISTINCT ba.id)      AS AllocatedEntryCount,   -- number of allocation rows (one ticket can have multiple)
        MIN(ba.start_date)         AS EarliestAllocationStart,
        MAX(ba.end_date)           AS LatestAllocationEnd
    FROM   bug_assigning ba
    INNER JOIN sprint_bugs sb
        ON  sb.id                    = ba.sprint_bugs_id
        AND sb.bg_state             IN (1)
        AND ISNULL(sb.is_deleted, 0) = 0
    WHERE  ISNULL(ba.is_deleted, 0) = 0
      -- Allocation window overlaps the current month
      AND  ba.start_date <= @EndDate
      AND  ba.end_date   >= @StartDate
    GROUP BY ba.assign_to
),

TicketSummary AS
(
    SELECT
        e.us_id AS USER_ID,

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
                FROM
                (
                    SELECT
                        b.bg_id,
                        b.bg_short_desc,
                        CAST(SUM(t2.DURATION) AS DECIMAL(10,2)) AS BurnedHours,
                        MAX(CASE WHEN ast.bg_id IS NOT NULL THEN 1 ELSE 0 END) AS IsSprinted
                    FROM task t2
                    INNER JOIN bugs b ON b.bg_id = t2.PORTAL_ID
                    LEFT JOIN ActiveSprintTickets ast ON ast.bg_id = t2.PORTAL_ID
                    WHERE t2.USER_ID    = e.us_id
                      AND t2.IS_DELETED = 0
                      AND t2.TASK_DATE >= @StartDate
                      AND t2.TASK_DATE <  DATEADD(DAY, 1, @EndDate)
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
                  AND ba2.start_date <= @EndDate
                  AND ba2.end_date   >= @StartDate
                FOR XML PATH(''), TYPE
            ).value('.', 'nvarchar(max)')
        , 1, 3, '')                   AS AllocationDetails

    FROM Employees e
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
    @StartDate                                                                         AS [Period Start],
    @EndDate                                                                           AS [Period End],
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
LEFT JOIN AllocatedHours ah ON ah.USER_ID = c.us_id
LEFT JOIN TicketSummary  tk ON tk.USER_ID = c.us_id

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
        SELECT ', ' + c2.EmployeeName
        FROM Capacity c2
        WHERE ISNULL(c2.Team, 'Unassigned') = ISNULL(c.Team, 'Unassigned')
        ORDER BY c2.EmployeeName
        FOR XML PATH(''), TYPE
    ).value('.', 'nvarchar(max)'), 1, 2, '')                                           AS [Employees],

    -- ── Period reference ───────────────────────────────────────────
    @StartDate                                                                         AS [Period Start],
    @EndDate                                                                           AS [Period End],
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
LEFT JOIN AllocatedHours ah ON ah.USER_ID = c.us_id
LEFT JOIN TicketSummary  tk ON tk.USER_ID = c.us_id

GROUP BY ISNULL(c.Team, 'Unassigned')

) AS AllRows

-- Employees sort first within each team; Team Total row appears last
ORDER BY [Team],
         CASE [Row Type] WHEN 'Team Total' THEN 1 ELSE 0 END,
         [Employee Name]

OPTION (MAXRECURSION 366);
