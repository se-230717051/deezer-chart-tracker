"""Runs the whole pipeline: ingest -> load -> clean -> validate.

    python src/run_pipeline.py                      # fetch, load, clean, validate
    python src/run_pipeline.py --skip-ingest        # rebuild from the landed raw data (no network)
    python src/run_pipeline.py --run-time 2026-11-20T08:10Z

Exit code: 0 = every step worked; otherwise the exit code of the step that failed;
124 = a step ran out of time; 75 = another run is in progress (nothing was run).
Every step that ran is written to the run log (data/pipeline_log.db, table pipeline_run).
"""
import argparse
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone

import db

# ---------- constants (each with its reason) ----------
STEPS = [
    ("src/ingest.py", 1800),   # ~300 Deezer requests + ~100 MusicBrainz requests at 1 per second: 30 min is generous
    ("src/load.py", 900),      # a full reload of all raw files takes seconds to a minute
    ("src/clean.py", 900),     # rebuilds the cleaned layer: seconds
    ("src/validate.py", 600),  # a few queries
]
EXIT_TIMEOUT = 124             # the same code as the Unix `timeout` command
EXIT_LOCKED = 75               # EX_TEMPFAIL: try again later
LOCK_MAX_AGE_S = 4 * 3600      # a lock older than the sum of all step timeouts is left over from a crash

CREATE_LOG = """
CREATE TABLE IF NOT EXISTS pipeline_run (
    run_id      TEXT NOT NULL,   -- one per run
    run_time    TEXT NOT NULL,   -- the pipeline's clock, ISO 8601 UTC
    step        TEXT NOT NULL,   -- e.g. 'src/load.py'
    started_at  TEXT NOT NULL,   -- wall clock, ISO 8601 UTC
    finished_at TEXT NOT NULL,
    exit_code   INTEGER NOT NULL,
    detail      TEXT,            -- last line of the step's output
    PRIMARY KEY (run_id, step)
) STRICT;
"""
INSERT_LOG = ("INSERT INTO pipeline_run (run_id, run_time, step, started_at, finished_at, exit_code, detail) "
              "VALUES (?, ?, ?, ?, ?, ?, ?)")


def wall_clock():
    """Wall-clock time, used ONLY for the started_at / finished_at log columns."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def acquire_lock():
    """Creates the lock file atomically. False if another run holds it."""
    db.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    if db.LOCK_PATH.exists() and time.time() - db.LOCK_PATH.stat().st_mtime > LOCK_MAX_AGE_S:
        print("removing a stale lock (older than %d hours)" % (LOCK_MAX_AGE_S // 3600))
        db.LOCK_PATH.unlink()
    try:
        fd = os.open(db.LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return True


def command_for(step, run_iso):
    """The command of one step. DRILL HOOK (off by default, see docs/pipeline.md):
    PIPELINE_DRILL=hang:src/load.py or fail:src/clean.py replaces that step by a stub."""
    drill = os.environ.get("PIPELINE_DRILL", "")
    if drill == "hang:" + step:
        return [sys.executable, "-c", "import time; time.sleep(3600)"]
    if drill == "fail:" + step:
        return [sys.executable, "-c", "import sys; sys.exit(3)"]
    command = [sys.executable, str(db.ROOT / step)]
    if step == "src/validate.py":
        command += ["--run-time", run_iso]   # the only step that makes time-based decisions
    return command


def run_step(step, timeout, run_iso):
    """Runs one step as its own process. Returns (exit_code, last_output_line)."""
    started = time.monotonic()
    try:
        done = subprocess.run(command_for(step, run_iso), cwd=db.ROOT, capture_output=True,
                              text=True, timeout=timeout)
        output, code = (done.stdout or "") + (done.stderr or ""), done.returncode
    except subprocess.TimeoutExpired as expired:
        raw = (expired.stdout or b"")
        output = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
        output += "\nTIMEOUT: %s did not finish in %d s" % (step, timeout)
        code = EXIT_TIMEOUT
    print(output.rstrip())
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    print("--- %s finished with exit code %d after %.1f s" % (step, code, time.monotonic() - started))
    return code, (lines[-1][:200] if lines else "")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-time", help="the pipeline's clock, e.g. 2026-11-20T08:10Z (default: now)")
    parser.add_argument("--skip-ingest", action="store_true",
                        help="rebuild from the landed raw data, without the network")
    parser.add_argument("--step-timeout", type=int, help="override every step's timeout (seconds)")
    args = parser.parse_args()
    try:
        run_iso = db.format_run_time(db.parse_run_time(args.run_time))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    if not acquire_lock():
        print("PIPELINE NOT STARTED: another run is in progress (lock %s)" % db.LOCK_PATH)
        return EXIT_LOCKED
    try:
        run_id = uuid.uuid4().hex[:8]
        log = db.connect(db.LOG_DB_PATH, create=True)
        log.executescript(CREATE_LOG)
        print("run %s, run time %s%s" % (run_id, run_iso, " (ingest skipped)" if args.skip_ingest else ""))
        steps = [s for s in STEPS if not (args.skip_ingest and s[0] == "src/ingest.py")]
        for step, timeout in steps:
            started_at = wall_clock()
            code, detail = run_step(step, args.step_timeout or timeout, run_iso)
            with log:   # a failed step is logged too; a step that did not run is not
                log.execute(INSERT_LOG, (run_id, run_iso, step, started_at, wall_clock(), code, detail))
            if code != 0:
                print("PIPELINE FAILED at %s (exit code %d), run %s" % (step, code, run_id))
                return code
        print("PIPELINE OK: %d steps, run %s, run time %s" % (len(steps), run_id, run_iso))
        return 0
    finally:
        db.LOCK_PATH.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
