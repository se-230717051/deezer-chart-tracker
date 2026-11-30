"""Checks that run OUTSIDE the pipeline: they read the run log and the database read-only.

    python src/monitor.py [--now 2026-11-20T09:30Z]

Prints PASS or ALARM per check and exits 1 if any check raises an ALARM.
Schedule it separately from the pipeline (ops/crontab.txt): a pipeline that did not run cannot report that.
"""
import argparse
import sys

import db

# ---------- thresholds (each with its reason) ----------
WINDOW = "-7 days"               # how far back gaps and completeness are checked
MAX_HOURS_SINCE_SUCCESS = 36     # the pipeline runs daily: 24 h + 12 h of slack for a late start
MAX_GAP_HOURS = 36               # same reason: a gap beyond this means at least one missed daily run
FRESH_MAX_AGE = "-1 day"         # every genre's newest snapshot must be from the day before now or later
LAST_PERIOD_GRACE = "-4 hours"   # today's snapshot is expected 4 hours after midnight UTC (the run is at ~04:00 UTC)

# ---------- SQL (values are passed as :name parameters) ----------
LAST_SUCCESS = """
SELECT MAX(run_time) AS last_success,
       ROUND((julianday(:now) - julianday(MAX(run_time))) * 24, 1) AS hours_ago
FROM (SELECT run_id, run_time FROM pipeline_run
      GROUP BY run_id
      HAVING MAX(exit_code) = 0 AND SUM(CASE WHEN step = 'src/validate.py' THEN 1 ELSE 0 END) = 1)
"""
GAPS = """
WITH runs AS (
    SELECT DISTINCT run_time FROM pipeline_run
    WHERE run_time >= strftime('%Y-%m-%dT%H:%MZ', :now, :window)
    UNION SELECT :now
)
SELECT previous_run, run_time, hours_since FROM (
    SELECT LAG(run_time) OVER (ORDER BY run_time) AS previous_run, run_time,
           ROUND((julianday(run_time) - julianday(LAG(run_time) OVER (ORDER BY run_time))) * 24, 1)
               AS hours_since
    FROM runs)
WHERE hours_since > :max_gap_hours
"""
COMPLETENESS = """
WITH RECURSIVE days(d) AS (
    SELECT date(:now, :window)
    UNION ALL SELECT date(d, '+1 day') FROM days WHERE d < date(:now, :grace)
)
SELECT d AS day, COUNT(DISTINCT c.genre_key) AS genres
FROM days LEFT JOIN chart_entry AS c ON c.snapshot_date = d
GROUP BY d
HAVING COUNT(DISTINCT c.genre_key) < :expected_genres
"""
FRESHNESS = """
SELECT g.name, MAX(c.snapshot_date) AS latest
FROM genre AS g LEFT JOIN chart_entry AS c ON c.genre_key = g.genre_key
GROUP BY g.genre_key
HAVING MAX(c.snapshot_date) IS NULL OR MAX(c.snapshot_date) < date(:now, :max_age)
"""
GENRE_COUNT = "SELECT COUNT(*) FROM genre"


def check_last_success(log, now):
    row = log.execute(LAST_SUCCESS, {"now": now}).fetchone()
    if row[0] is None:
        return "last success", True, "no fully successful run in the log"
    return ("last success", row[1] > MAX_HOURS_SINCE_SUCCESS,
            "%s, %.1f hours ago (limit %d)" % (row[0], row[1], MAX_HOURS_SINCE_SUCCESS))


def check_gaps(log, now):
    gaps = log.execute(GAPS, {"now": now, "window": WINDOW, "max_gap_hours": MAX_GAP_HOURS}).fetchall()
    if not gaps:
        return "gaps between runs", False, "none over %d hours in the last 7 days" % MAX_GAP_HOURS
    return ("gaps between runs", True,
            "%d gap(s) over %d h, e.g. %s -> %s = %.0f h" % (len(gaps), MAX_GAP_HOURS, gaps[0][0], gaps[0][1], gaps[0][2]))


def check_completeness(data, now):
    expected = data.execute(GENRE_COUNT).fetchone()[0]
    missing = data.execute(COMPLETENESS, {"now": now, "window": WINDOW, "grace": LAST_PERIOD_GRACE,
                                          "expected_genres": expected}).fetchall()
    if not missing:
        return "completeness (days x genres)", False, "every day of the last 7 has all %d genres" % expected
    return ("completeness (days x genres)", True,
            "%d day(s) incomplete: %s" % (len(missing), ", ".join("%s (%d/%d genres)" % (d, n, expected) for d, n in missing[:5])))


def check_freshness(data, now):
    stale = data.execute(FRESHNESS, {"now": now, "max_age": FRESH_MAX_AGE}).fetchall()
    if not stale:
        return "freshness from --now", False, "every genre has a snapshot from the last day"
    return ("freshness from --now", True,
            "%d genre(s) stale or empty, e.g. %s (latest %s)" % (len(stale), stale[0][0], stale[0][1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--now", help="the monitor's clock, e.g. 2026-11-20T09:30Z (default: now)")
    args = parser.parse_args()
    now = db.format_run_time(db.parse_run_time(args.now))

    results = []
    try:
        log = db.connect_ro(db.LOG_DB_PATH)
        results += [check_last_success(log, now), check_gaps(log, now)]
    except Exception as error:   # no log at all is the biggest alarm of all
        results += [("run log", True, "cannot read %s: %s" % (db.LOG_DB_PATH, error))]
    try:
        data = db.connect_ro(db.DB_PATH)
        results += [check_completeness(data, now), check_freshness(data, now)]
    except Exception as error:
        results += [("database", True, "cannot read %s: %s" % (db.DB_PATH, error))]

    print("monitor.py at %s" % now)
    alarms = 0
    for name, alarm, detail in results:
        alarms += alarm
        print("%-6s %-30s %s" % ("ALARM" if alarm else "PASS", name, detail))
    print("\nSTATUS:", "%d ALARM(S)" % alarms if alarms else "ALL CHECKS PASS")
    return 1 if alarms else 0


if __name__ == "__main__":
    sys.exit(main())
