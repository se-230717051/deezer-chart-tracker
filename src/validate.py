"""Data-quality expectations as code. Run: python src/validate.py [--run-time 2026-11-20T08:10Z]

Every check prints PASS, WARN, INFO or STOP. The exit code is 1 if any STOP check fails.
WARN = look at it. INFO = a known limitation that is always true (written down in docs/pipeline.md),
so it is shown but is not a warning: a WARN that fires on every run stops being read.
"""
import argparse
import statistics
import sys

import clean
import clean_config as cfg
import db

# ---------- constants (each with its reason) ----------
FRESH_MODIFIER = "-1 day"   # the newest chart snapshot may be at most 1 day older than the run date:
                            # charts update daily, so one missed run is tolerated here (monitor.py reports gaps)
VOLUME_FACTOR = 10          # rows added by a run: zero, or 10x / a tenth of the usual, is a WARN

# ---------- SQL (values come in through ? placeholders) ----------
IMPOSSIBLE_VALUES = [
    ("duration outside 1..max",
     "SELECT COUNT(*) FROM track_clean WHERE duration <= 0 OR duration > ?", (cfg.MAX_DURATION_S,)),
    ("negative fan count", "SELECT COUNT(*) FROM artist_fans_clean WHERE nb_fan < 0", ()),
    ("recording length outside 1..max",
     "SELECT COUNT(*) FROM recording_clean WHERE length_ms <= 0 OR length_ms > ?",
     (cfg.MAX_LENGTH_MS,)),
    ("padded or non-breaking text (artist)",
     "SELECT COUNT(*) FROM artist_clean WHERE name <> trim(name) OR instr(name, char(160)) > 0", ()),
    ("padded or non-breaking text (album)",
     "SELECT COUNT(*) FROM album_clean WHERE title <> trim(title) OR instr(title, char(160)) > 0", ()),
    ("padded or non-breaking text (track)",
     "SELECT COUNT(*) FROM track_clean WHERE title <> trim(title) OR instr(title, char(160)) > 0", ()),
]
FUTURE_RELEASE = "SELECT COUNT(*) FROM recording_clean WHERE first_release_date > ?"
COUNT_ARTISTS = "SELECT COUNT(*) FROM artist"
COUNT_ARTISTS_WITH_FANS = "SELECT COUNT(DISTINCT artist_key) FROM artist_fans"
COUNT_RECORDINGS = "SELECT COUNT(*) FROM recording_clean"
MISSING_RELEASE_DATE = ("SELECT COUNT(*) FROM recording_clean "
                        "WHERE first_release_date_flag = 'missing_not_reported'")
MISSING_LENGTH = ("SELECT COUNT(*) FROM recording_clean "
                  "WHERE length_ms_flag = 'missing_not_reported'")
LATEST_DAY = "SELECT MAX(snapshot_date) FROM chart_entry"
FRESH_ENOUGH = "SELECT ? >= date(?, ?)"
GENRES_TOTAL = "SELECT COUNT(*) FROM genre"
GENRES_WITH_LATEST = "SELECT COUNT(DISTINCT genre_key) FROM chart_entry WHERE snapshot_date = ?"
ROWS_PER_DAY = "SELECT snapshot_date, COUNT(*) FROM chart_entry GROUP BY snapshot_date"
BAD_CHART_VALUES = ("SELECT COUNT(*) FROM chart_entry WHERE position < 1 OR position > ? "
                    "OR rank <= 0")
SAME_SONG_GROUPS = ("SELECT COUNT(*) FROM (SELECT 1 FROM track_named WHERE title_key IS NOT NULL "
                    "GROUP BY resolved_artist_key, title_key HAVING COUNT(*) > 1)")


def scalar(con, sql, params=()):
    return con.execute(sql, params).fetchone()[0]


def run_checks(con, run_time=None):
    """Returns a list of (level, name, passed, detail). Time-based checks use run_time, never now()."""
    run_iso = db.format_run_time(db.parse_run_time(run_time))
    run_day = run_iso[:10]
    results = []

    # --- STOP checks ---
    unequal = [t for t, (clean_sql, raw_sql) in clean.ROW_COUNTS.items()
               if scalar(con, clean_sql) != scalar(con, raw_sql)]
    results.append(("STOP", "cleaned tables have the same row count as raw", not unequal,
                    "all %d equal" % len(clean.ROW_COUNTS) if not unequal
                    else "different: " + ", ".join(unequal)))

    checks = IMPOSSIBLE_VALUES + [("release date after the run date", FUTURE_RELEASE, (run_day,))]
    bad = {name: scalar(con, sql, params) for name, sql, params in checks}
    bad = {name: n for name, n in bad.items() if n}
    results.append(("STOP", "no impossible value in a cleaned column", not bad,
                    "0 found" if not bad else ", ".join("%s: %d" % item for item in bad.items())))

    broken = con.execute("PRAGMA foreign_key_check").fetchall()
    results.append(("STOP", "foreign_key_check is empty", not broken,
                    "OK" if not broken else "%d broken references" % len(broken)))

    # --- WARN checks ---
    latest = scalar(con, LATEST_DAY)
    fresh = latest is not None and bool(scalar(con, FRESH_ENOUGH, (latest, run_iso, FRESH_MODIFIER)))
    results.append(("WARN", "newest chart snapshot is not older than 1 day before the run", fresh,
                    "newest snapshot %s, run time %s" % (latest, run_iso)))

    per_day = dict(con.execute(ROWS_PER_DAY).fetchall())
    today = per_day.get(run_day, 0)
    others = [n for day, n in per_day.items() if day != run_day]
    if not others:
        results.append(("WARN", "rows added today are close to a typical day", True,
                        "no earlier day to compare with yet"))
    else:
        typical = statistics.median(others)
        odd = today == 0 or today > VOLUME_FACTOR * typical or today * VOLUME_FACTOR < typical
        results.append(("WARN", "rows added today are close to a typical day", not odd,
                        "%d chart rows for %s, typical day %d" % (today, run_day, typical)))

    recordings = scalar(con, COUNT_RECORDINGS) or 1
    shares = {"first_release_date": scalar(con, MISSING_RELEASE_DATE) / recordings,
              "length_ms": scalar(con, MISSING_LENGTH) / recordings}
    over = {name: share for name, share in shares.items() if share > cfg.MAX_MISSING_SHARE}
    results.append(("WARN", "missing share per recording column at most %d%%"
                    % round(100 * cfg.MAX_MISSING_SHARE), not over,
                    ", ".join("%s %.1f%%" % (n, 100 * s) for n, s in shares.items())))

    genres = scalar(con, GENRES_TOTAL)
    current = scalar(con, GENRES_WITH_LATEST, (latest,)) if latest else 0
    results.append(("WARN", "every genre has a chart on the newest day (%s)" % latest,
                    latest is not None and current == genres, "%d of %d genres" % (current, genres)))

    bad_chart = scalar(con, BAD_CHART_VALUES, (cfg.CHART_SIZE,))
    results.append(("WARN", "chart positions within 1..%d and rank > 0" % cfg.CHART_SIZE,
                    bad_chart == 0, "%d bad rows" % bad_chart))

    collisions = scalar(con, clean.UNRESOLVED_NAME_COLLISIONS)
    results.append(("WARN", "no artist-name collision without an identity decision",
                    collisions == 0, "%d unresolved" % collisions))

    # --- INFO: known limitations that are always true (see docs/pipeline.md) ---
    artists = scalar(con, COUNT_ARTISTS) or 1
    with_fans = scalar(con, COUNT_ARTISTS_WITH_FANS)
    results.append(("INFO", "share of artists that have a fan count", True,
                    "%d of %d artists (%.1f%%): ingest.py fetches at most MAX_ITEMS details"
                    % (with_fans, artists, 100 * with_fans / artists)))
    groups = scalar(con, SAME_SONG_GROUPS)
    results.append(("INFO", "songs under several track ids (same artist, same title)", True,
                    "%d groups, kept separate (M3 issue I-08)" % groups))
    return results


def run(con, run_time=None):
    """Prints every check and returns the exit code (1 if a STOP check failed)."""
    exit_code = 0
    for level, name, passed, detail in run_checks(con, run_time):
        status = "PASS" if passed else level
        if level == "INFO":
            status = "INFO"
        if not passed and level == "STOP":
            exit_code = 1
        print("%-5s %-62s %s" % (status, name, detail))
    print("\nSTATUS:", "STOP (a STOP check failed)" if exit_code else "OK (see WARN lines, if any)")
    return exit_code


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-time", help="the pipeline's clock, e.g. 2026-11-20T08:10Z (default: now)")
    args = parser.parse_args()
    return run(db.connect(), args.run_time)


if __name__ == "__main__":
    sys.exit(main())
