"""Runs the failure drills on temporary copies and prints the evidence for docs/pipeline.md.

    python src/drills.py

Needs the landed raw data (data/raw/). Never touches your real database or run log.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import clean
import db
import load

RUN_PIPELINE = str(db.ROOT / "src" / "run_pipeline.py")
MONITOR = str(db.ROOT / "src" / "monitor.py")
FIXED_RUN_TIME = "2026-11-29T05:00Z"
results = []


def pipeline(env_paths, *args, extra_env=None, wait=True):
    env = {**os.environ, **env_paths, **(extra_env or {})}
    command = [sys.executable, RUN_PIPELINE, *args]
    if not wait:
        return subprocess.Popen(command, env=env, cwd=db.ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
    done = subprocess.run(command, env=env, cwd=db.ROOT, capture_output=True, text=True)
    return done.returncode, (done.stdout + done.stderr).strip().splitlines()[-1:]


def log_rows(log_path):
    if not Path(log_path).exists():
        return []
    con = db.connect(log_path)
    rows = con.execute("SELECT step, exit_code FROM pipeline_run ORDER BY rowid").fetchall()
    con.close()
    return rows


def full_state(path):
    con = db.connect(path)
    state = (db.snapshot(con), clean.clean_snapshot(con))
    con.close()
    return state


def report(number, name, what, passed, evidence):
    results.append(passed)
    print("\nDRILL %d: %s\n  what we did: %s" % (number, name, what))
    for line in evidence:
        print("  " + line)
    print("  result: %s" % ("PASS" if passed else "FAIL"))


def main():
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)

        def paths(name):
            return {"DB_PATH": str(tmp / (name + ".db")), "PIPELINE_LOG_DB": str(tmp / (name + "_log.db")),
                    "PIPELINE_LOCK": str(tmp / (name + ".lock"))}

        # --- baseline: build from scratch, twice with the same run time ---
        base = paths("base")
        code1, _ = pipeline(base, "--skip-ingest", "--run-time", FIXED_RUN_TIME)
        first = full_state(base["DB_PATH"]) if code1 == 0 else None
        code2, _ = pipeline(base, "--skip-ingest", "--run-time", FIXED_RUN_TIME)
        same = first is not None and first == full_state(base["DB_PATH"])
        report(0, "builds from scratch and is reproducible",
               "ran run_pipeline.py --skip-ingest twice with --run-time %s on an empty folder" % FIXED_RUN_TIME,
               code1 == 0 and code2 == 0 and same,
               ["exit codes %d and %d; every table identical after the second run: %s" % (code1, code2, same)])
        if first is None:
            print("The baseline build failed: fix that first (python src/run_pipeline.py --skip-ingest).")
            return 1

        # --- 1. credential failure ---
        env = paths("d1")
        code, last = pipeline(env, extra_env={"MUSICBRAINZ_CONTACT": ""})
        rows = log_rows(env["PIPELINE_LOG_DB"])
        report(1, "credential / configuration failure",
               "ran run_pipeline.py (with ingest) with MUSICBRAINZ_CONTACT empty (the project has no API key, "
               "this is its only required setting)",
               code == 1 and rows == [("src/ingest.py", 1)],
               ["runner exit code %d; log rows: %s; last line: %s" % (code, rows, last)])

        # --- 2. a step that fails ---
        env = paths("d2")
        shutil.copyfile(base["DB_PATH"], env["DB_PATH"])
        con = db.connect(env["DB_PATH"])
        con.execute("CREATE TRIGGER drill_boom BEFORE INSERT ON artist_clean "
                    "BEGIN SELECT RAISE(ABORT, 'drill: injected failure'); END")
        con.commit()
        con.close()
        before = full_state(env["DB_PATH"])
        code, last = pipeline(env, "--skip-ingest", "--run-time", FIXED_RUN_TIME)
        rows = log_rows(env["PIPELINE_LOG_DB"])
        report(2, "a step that fails",
               "added a trigger that makes every insert into artist_clean fail, then ran --skip-ingest",
               code == 1 and rows == [("src/load.py", 0), ("src/clean.py", 1)]
               and full_state(env["DB_PATH"]) == before,
               ["runner exit code %d; log rows: %s (validate did not run)" % (code, rows),
                "database unchanged by the failed run: %s" % (full_state(env["DB_PATH"]) == before)])

        # --- 3. a step that hangs ---
        env = paths("d3")
        shutil.copyfile(base["DB_PATH"], env["DB_PATH"])
        code, last = pipeline(env, "--skip-ingest", "--step-timeout", "3",
                              extra_env={"PIPELINE_DRILL": "hang:src/load.py"})
        rows = log_rows(env["PIPELINE_LOG_DB"])
        report(3, "a step that hangs",
               "replaced load.py by a stub that sleeps for an hour (PIPELINE_DRILL=hang:src/load.py), timeout 3 s",
               code == 124 and rows == [("src/load.py", 124)],
               ["runner exit code %d; log rows: %s" % (code, rows)])

        # --- 4. two runs at once ---
        env = paths("d4")
        shutil.copyfile(base["DB_PATH"], env["DB_PATH"])
        first_run = pipeline(env, "--skip-ingest", "--step-timeout", "12", wait=False,
                             extra_env={"PIPELINE_DRILL": "hang:src/load.py"})
        time.sleep(2)
        code, last = pipeline(env, "--skip-ingest")
        first_run.wait()
        rows = log_rows(env["PIPELINE_LOG_DB"])
        report(4, "two runs at once",
               "started a run that holds the lock (hanging step), then started a second run",
               code == 75 and rows == [("src/load.py", 124)],
               ["second run exit code %d (75 = already running); last line: %s" % (code, last),
                "log rows (only the first run wrote any): %s" % rows])

        # --- 5. an old file re-loaded after a newer version ---
        raw_copy = tmp / "raw"
        shutil.copytree(load.RAW_DIR, raw_copy)
        files = sorted((raw_copy / "deezer_artist").glob("*.json"))
        if not files:
            report(5, "an old file re-loaded", "no deezer_artist files found", False, [])
        else:
            newest = files[-1]
            stamp, _, label = newest.stem.partition("_")
            con = db.connect(tmp / "d5.db", create=True)
            db.create_schema(con)
            load.load_all(con, raw_copy)
            query = ("SELECT nb_fan FROM artist_fans WHERE snapshot_date = ? AND artist_key = "
                     "(SELECT artist_key FROM artist WHERE deezer_id = ?)")
            day = "%s-%s-%s" % (stamp[:4], stamp[4:6], stamp[6:8])
            kept = con.execute(query, (day, int(label))).fetchone()
            old = raw_copy / "deezer_artist" / ("%sT000000Z_%s.json" % (stamp[:8], label))
            old.write_text(newest.read_text().replace('"nb_fan": ', '"nb_fan": 111, "was": ', 1))
            load.load_all(con, raw_copy)   # the old file is read again (a backfill)
            after = con.execute(query, (day, int(label))).fetchone()
            con.close()
            report(5, "an old file re-loaded after a newer version",
                   "landed a copy of %s with the same day but an earlier time and nb_fan = 111, then loaded again" % newest.name,
                   kept is not None and kept == after and after[0] != 111,
                   ["nb_fan before %s, after re-loading the older file %s (111 would mean the old file won)" % (kept, after)])

        # --- 6. missed runs, seen by monitor.py (simulated clock) ---
        env = paths("d6")
        pipeline(env, "--skip-ingest", "--run-time", FIXED_RUN_TIME)
        shutil.copyfile(base["DB_PATH"], env["DB_PATH"])
        later = "2026-12-02T09:00Z"
        done = subprocess.run([sys.executable, MONITOR, "--now", later], capture_output=True, text=True,
                              env={**os.environ, **env}, cwd=db.ROOT)
        report(6, "missed runs: monitor.py raises ALARMs",
               "last run was %s; asked monitor.py for %s, as if three daily runs had been missed "
               "(a simulated clock: the real demonstration needs real days, see docs/pipeline.md)" % (FIXED_RUN_TIME, later),
               done.returncode == 1 and done.stdout.count("ALARM") >= 4,
               ["monitor exit code %d" % done.returncode] + done.stdout.strip().splitlines())

    print("\n%d of %d drills passed" % (sum(results), len(results)))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
