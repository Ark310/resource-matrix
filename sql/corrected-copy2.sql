/* ===================================================================
   Resource Matrix monthly v2 (fast)

   SAME OUTPUT as copy 1 (sql/corrected.sql in the project):
   every column, column name, formula and sort order is unchanged. Only
   HOW it is computed changed, because the copy-1 query runs 26-32s against
   a portal limit of ~30s and fails whenever the server is busy.

   Why copy 1 is slow: SQL Server does not store a CTE, it re-runs it at
   every reference. Copy 1 referenced
     Capacity        3x  (Part A, Part B, the per-team Employees list)
                         - every person x every working day for 15 months,
                           with a leave lookup per day
     TaskSummary     2x
     AllocatedHours  2x
     TicketSummary   2x  (Part B joined it and used none of its columns)
   Here each is computed ONCE into a temp table, and Part B no longer joins
   TicketSummary.

   Copy 1 stays on the portal untouched as the fallback.

   NEVER write copy 1's report name in this SQL, not even in a comment: the
   portal's report search matches SQL text, so it made the app's search for
   copy 1 return two reports and refuse to download (23 Sep 2026).
   FIX 1-6 of copy 1 are all carried over unchanged (see sql/corrected.sql).
   =================================================================== */

SET NOCOUNT ON;
SET DATEFIRST 1;
DECLARE @UserId     INT = 76;
DECLARE @IsTeamLead BIT = 1;

DECLARE @Today     DATE = CAST(GETDATE() AS DATE);
DECLARE @StartDate DATE = DATEFROMPARTS(YEAR(@Today) - 1, MONTH(@Today), 1);
DECLARE @EndDate   DATE = EOMONTH(DATEADD(MONTH, 2, @Today));

IF OBJECT_ID('tempdb..#Capacity')       IS NOT NULL DROP TABLE #Capacity;
IF OBJECT_ID('tempdb..#TaskSummary')    IS NOT NULL DROP TABLE #TaskSummary;
IF OBJECT_ID('tempdb..#AllocatedHours') IS NOT NULL DROP TABLE #AllocatedHours;
IF OBJECT_ID('tempdb..#TicketSummary')  IS NOT NULL DROP TABLE #TicketSummary;

-- ------------------------------------------------------------ Capacity, once
;WITH Calendar AS
(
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
)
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
            WHEN uht.NAME = 'LateIn/EarlyOut'   THEN 0
            ELSE 1
        END)                                                      AS UserHolidaysTillToday
INTO #Capacity
FROM Employees e
CROSS JOIN WorkingDays w

LEFT JOIN HOLIDAYS h
    ON  h.IS_DELETED        = 0
    AND CAST(h.DATE AS DATE) = w.WorkDate
    AND h.LOCATION           = 'Offshore'

OUTER APPLY (
    SELECT TOP 1 uh2.ID, uh2.USER_HOLIDAYS_TYPE_ID
    FROM   user_holidays uh2
    JOIN   user_holidays_type t2 ON t2.ID = uh2.USER_HOLIDAYS_TYPE_ID
                                AND t2.IS_DELETED = 0
    WHERE  uh2.IS_DELETED = 0
      AND  uh2.USER_ID    = e.us_id
      AND  w.WorkDate BETWEEN CAST(uh2.FROM_DATE AS DATE)
                          AND CAST(uh2.TO_DATE   AS DATE)
    ORDER BY CASE t2.NAME WHEN 'LateIn/EarlyOut' THEN 0
                          WHEN 'Half Day'        THEN 1
                          ELSE 2 END DESC
) uh

LEFT JOIN user_holidays_type uht
    ON  uht.ID         = uh.USER_HOLIDAYS_TYPE_ID
    AND uht.IS_DELETED = 0

GROUP BY e.us_id, e.EmployeeName, e.Username, e.Department, e.Team,
         DATEFROMPARTS(YEAR(w.WorkDate), MONTH(w.WorkDate), 1);

-- --------------------------------------------------------- TaskSummary, once
;WITH ActiveSprintTickets AS
(
    SELECT DISTINCT bg_id
    FROM   sprint_bugs
    WHERE  bg_state            IN (1)
      AND  ISNULL(is_deleted, 0) = 0
)
SELECT
    t.USER_ID,
    DATEFROMPARTS(YEAR(t.TASK_DATE), MONTH(t.TASK_DATE), 1) AS MonthStart,
    SUM(t.DURATION)                                                   AS BurnedHoursMonth,
    SUM(CASE WHEN t.TASK_DATE <= @Today THEN t.DURATION ELSE 0 END)   AS BurnedHoursTillToday,
    COUNT(DISTINCT t.PORTAL_ID)                                        AS TotalTickets,
    SUM(CASE WHEN ast.bg_id IS NOT NULL THEN t.DURATION ELSE 0 END)   AS SprintedHoursMonth,
    SUM(CASE WHEN ast.bg_id IS NULL     THEN t.DURATION ELSE 0 END)   AS NonSprintedHoursMonth,
    COUNT(DISTINCT CASE WHEN ast.bg_id IS NOT NULL THEN t.PORTAL_ID END) AS SprintedTicketCount,
    COUNT(DISTINCT CASE WHEN ast.bg_id IS NULL     THEN t.PORTAL_ID END) AS NonSprintedTicketCount
INTO #TaskSummary
FROM task t
LEFT JOIN ActiveSprintTickets ast
    ON  ast.bg_id = t.PORTAL_ID
WHERE t.IS_DELETED = 0
  AND t.TASK_DATE >= @StartDate
  AND t.TASK_DATE <  DATEADD(DAY, 1, @EndDate)
GROUP BY t.USER_ID,
         DATEFROMPARTS(YEAR(t.TASK_DATE), MONTH(t.TASK_DATE), 1);

-- ------------------------------------------------------ AllocatedHours, once
;WITH Months AS
(
    SELECT DISTINCT MonthStart FROM #Capacity
)
SELECT
    ba.assign_to               AS USER_ID,
    m.MonthStart,
    SUM(ba.assigned_hours)     AS AllocatedHoursMonth,
    COUNT(DISTINCT sb.bg_id)   AS AllocatedTicketCount,
    COUNT(DISTINCT ba.id)      AS AllocatedEntryCount,
    MIN(ba.start_date)         AS EarliestAllocationStart,
    MAX(ba.end_date)           AS LatestAllocationEnd
INTO #AllocatedHours
FROM   bug_assigning ba
CROSS JOIN Months m
INNER JOIN sprint_bugs sb
    ON  sb.id                    = ba.sprint_bugs_id
    AND sb.bg_state             IN (1)
    AND ISNULL(sb.is_deleted, 0) = 0
WHERE  ISNULL(ba.is_deleted, 0) = 0
  AND  ba.start_date <= EOMONTH(m.MonthStart)
  AND  ba.end_date   >= m.MonthStart
GROUP BY ba.assign_to, m.MonthStart;

-- ------------------------------------- TicketSummary (detail lists), once
-- Built only for the person-months that exist in #Capacity, which is every
-- row Part A can join to - the same set copy 1's Employees x Months produced.
;WITH ActiveSprintTickets AS
(
    SELECT DISTINCT bg_id
    FROM   sprint_bugs
    WHERE  bg_state            IN (1)
      AND  ISNULL(is_deleted, 0) = 0
)
SELECT
    c.us_id      AS USER_ID,
    c.MonthStart AS MonthStart,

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
                WHERE t2.USER_ID    = c.us_id
                  AND t2.IS_DELETED = 0
                  AND t2.TASK_DATE >= c.MonthStart
                  AND t2.TASK_DATE <  DATEADD(DAY, 1, EOMONTH(c.MonthStart))
                GROUP BY b.bg_id, b.bg_short_desc
            ) x
            ORDER BY x.IsSprinted DESC, x.bg_id
            FOR XML PATH(''), TYPE
        ).value('.', 'nvarchar(max)')
    , 1, 3, '')                   AS TicketDetails,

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
            WHERE ba2.assign_to = c.us_id
              AND ISNULL(ba2.is_deleted, 0) = 0
              AND ba2.start_date <= EOMONTH(c.MonthStart)
              AND ba2.end_date   >= c.MonthStart
            FOR XML PATH(''), TYPE
        ).value('.', 'nvarchar(max)')
    , 1, 3, '')                   AS AllocationDetails
INTO #TicketSummary
FROM #Capacity c;

-- ------------------------------------------------------------ the result
SELECT * FROM (

-- PART A: Individual employee rows
SELECT
    'Employee'                                                                         AS [Row Type],
    ISNULL(c.Team, 'Unassigned')                                                       AS [Team],
    c.EmployeeName                                                                     AS [Employee Name],
    c.Username                                                                         AS [Username],
    c.Department                                                                       AS [Department],
    1                                                                                  AS [Headcount],
    c.EmployeeName                                                                     AS [Employees],
    c.MonthStart                                                                       AS [Period Start],
    EOMONTH(c.MonthStart)                                                              AS [Period End],
    @Today                                                                             AS [As Of Today],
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
    c.WorkingDaysInMonth                                                               AS [V: Total Working Days],
    c.PublicHolidays                                                                   AS [V: Public Holidays],
    c.UserHolidays                                                                     AS [V: User Holidays],
    c.WorkingDaysTillToday                                                             AS [V: Working Days Till Today],
    c.PublicHolidaysTillToday                                                          AS [V: Public Holidays Till Today],
    c.UserHolidaysTillToday                                                            AS [V: User Holidays Till Today],
    ISNULL(ts.BurnedHoursTillToday, 0)                                                 AS [V: Burned Hours Till Today],
    ISNULL(ts.TotalTickets, 0)                                                         AS [V: Total Tickets],
    ISNULL(ts.SprintedTicketCount, 0)                                                  AS [V: Sprinted Tickets],
    ISNULL(ts.NonSprintedTicketCount, 0)                                               AS [V: Non-Sprinted Tickets],
    ISNULL(ah.AllocatedTicketCount, 0)                                                 AS [V: Allocated Tickets],
    ISNULL(ah.AllocatedEntryCount, 0)                                                  AS [V: Allocation Rows],
    ah.EarliestAllocationStart                                                         AS [V: First Allocation Date],
    ah.LatestAllocationEnd                                                             AS [V: Last Allocation Date],
    tk.TicketDetails                                                                   AS [V: Burned Tickets Detail ],
    tk.AllocationDetails                                                               AS [V: Allocation Detail]
FROM #Capacity c
LEFT JOIN #TaskSummary    ts ON ts.USER_ID = c.us_id AND ts.MonthStart = c.MonthStart
LEFT JOIN #AllocatedHours ah ON ah.USER_ID = c.us_id AND ah.MonthStart = c.MonthStart
LEFT JOIN #TicketSummary  tk ON tk.USER_ID = c.us_id AND tk.MonthStart = c.MonthStart

UNION ALL

-- PART B: Team total rows. No #TicketSummary join: copy 1 joined it here
-- and used none of its columns.
SELECT
    'Team Total'                                                                       AS [Row Type],
    ISNULL(c.Team, 'Unassigned')                                                       AS [Team],
    NULL                                                                               AS [Employee Name],
    NULL                                                                               AS [Username],
    NULL                                                                               AS [Department],
    COUNT(DISTINCT c.us_id)                                                            AS [Headcount],
    STUFF((
        SELECT ', ' + c2.EmployeeName
        FROM #Capacity c2
        WHERE ISNULL(c2.Team, 'Unassigned') = ISNULL(c.Team, 'Unassigned')
          AND c2.MonthStart = c.MonthStart
        ORDER BY c2.EmployeeName
        FOR XML PATH(''), TYPE
    ).value('.', 'nvarchar(max)'), 1, 2, '')                                           AS [Employees],
    c.MonthStart                                                                       AS [Period Start],
    EOMONTH(c.MonthStart)                                                              AS [Period End],
    @Today                                                                             AS [As Of Today],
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
    SUM(c.WorkingDaysInMonth)                                                          AS [V: Total Working Days],
    SUM(c.PublicHolidays)                                                              AS [V: Public Holidays],
    SUM(c.UserHolidays)                                                                AS [V: User Holidays],
    SUM(c.WorkingDaysTillToday)                                                        AS [V: Working Days Till Today],
    SUM(c.PublicHolidaysTillToday)                                                     AS [V: Public Holidays Till Today],
    SUM(c.UserHolidaysTillToday)                                                       AS [V: User Holidays Till Today],
    SUM(ISNULL(ts.BurnedHoursTillToday, 0))                                            AS [V: Burned Hours Till Today],
    SUM(ISNULL(ts.TotalTickets, 0))                                                    AS [V: Total Tickets],
    SUM(ISNULL(ts.SprintedTicketCount, 0))                                             AS [V: Sprinted Tickets],
    SUM(ISNULL(ts.NonSprintedTicketCount, 0))                                          AS [V: Non-Sprinted Tickets],
    SUM(ISNULL(ah.AllocatedTicketCount, 0))                                            AS [V: Allocated Tickets],
    SUM(ISNULL(ah.AllocatedEntryCount, 0))                                             AS [V: Allocation Rows],
    NULL                                                                               AS [V: First Allocation Date],
    NULL                                                                               AS [V: Last Allocation Date],
    NULL                                                                               AS [V: Burned Tickets Detail ],
    NULL                                                                               AS [V: Allocation Detail]
FROM #Capacity c
LEFT JOIN #TaskSummary    ts ON ts.USER_ID = c.us_id AND ts.MonthStart = c.MonthStart
LEFT JOIN #AllocatedHours ah ON ah.USER_ID = c.us_id AND ah.MonthStart = c.MonthStart
GROUP BY ISNULL(c.Team, 'Unassigned'), c.MonthStart

) AS AllRows
ORDER BY [Team],
         CASE [Row Type] WHEN 'Team Total' THEN 1 ELSE 0 END,
         [Employee Name];

DROP TABLE #Capacity;
DROP TABLE #TaskSummary;
DROP TABLE #AllocatedHours;
DROP TABLE #TicketSummary;
