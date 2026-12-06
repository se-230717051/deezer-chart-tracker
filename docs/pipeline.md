**Pipeline: deezer-chart-longevity-pipeline**  
   
 **1. The graph**  
```  
flowchart LR    
      A[Deezer + MusicBrainz APIs] --> B[ingest.py]    
      B --> C[(data/raw/ files)]    
      C --> D[load.py]    
      D --> E[(M2 tables in data/deezer.db)]    
      E --> F[clean.py]    
      F --> G[(cleaned layer in data/deezer.db)]    
      G --> H[validate.py]    
      R[run_pipeline.py] -. runs each step as a process .-> B    
      R -. writes .-> L[(data/pipeline_log.db)]    
      L --> M[monitor.py]    
      G --> M    
      
   
```  
  
|  |  |  |  |  
| - | - | - | - |  
|   |    |    |    |  
| **Step** |  **Input** |  **Output** |  **Can be rebuilt from** |  
| `ingest.py` |  the two APIs |  new files in `data/raw/` (never overwritten) |  cannot: the charts have no history (section 2) |  
| `load.py` |  all files in `data/raw/` |  the M2 tables |  the raw files |  
| `clean.py` |  the M2 tables |  the `*_clean` tables, `identity_map`, views |  the M2 tables and `data/mappings/*.csv` |  
| `validate.py` |  the cleaned layer, `--run-time` |  PASS / WARN / INFO / STOP lines |  n/a |  
| `run_pipeline.py` |  none |  `data/pipeline_log.db` (table `pipeline_run`) |  n/a (it is the evidence) |  
| `monitor.py` |  the run log and the database, read-only |  PASS / ALARM lines, exit code |  n/a |  
  
   
   
   
 **2. Design decisions**  
  
|  |  |  |  
| - | - | - |  
|   |    |    |  
| **Decision** |  **Our choice** |  **Why** |  
| Ingestion: where each run starts |  every run fetches the current charts; nothing is "since the last run" |  The Deezer chart endpoint returns only the current ranking. It has no date parameter and no history, so there is nothing to ask for "since". |  
| Overlap |  none (not applicable) |  See "How late our data arrives". |  
| Loading |  full reload of all raw files on every run |  Simple and correct. Timing: see below. |  
| Version rule |  `retrieved_at` (the UTC time in the raw file name) |  The APIs give no version stamp. The upsert is guarded: `ON CONFLICT ... DO UPDATE ... WHERE excluded.retrieved_at > table.retrieved_at`, so a re-read old file cannot undo a newer value (drill 5). |  
| Cleaning |  full rebuild of the cleaned layer on every run |  Flags are computed on the whole history (the IQR fences use all rows), so how the runs were split cannot change them. Old flags may change when history grows; that is intended. |  
| The clock |  `--run-time`, default now (UTC, minute precision) |  `validate.py` takes it for freshness, volume and the future-date rule. The other steps make no time-based decisions: `load.py` takes the snapshot day from the raw file name, `clean.py` from the data. `datetime.now()` appears only in the log columns and in the raw file names (the real retrieval time is provenance). |  
| Schedule |  once a day, 07:07 local (04:07 UTC) |  Deezer charts update daily, so a more frequent run would only fetch the same chart. |  
  
   
   
   
 **Loading time.** `python src/load.py` prints `load time: <N> s` for a full reload of  raw files   
   
  (files read: 2392 raw files (2026-10-12T00:22:36Z .. 2026-11-30T00:03:43Z)( load time: 0.9s ). It stays acceptable while a reload takes a small fraction of the time between two runs (24 hours); with one snapshot day adding about 2,300 chart rows and a few hundred raw files, that is far away. It would stop being acceptable around a reload time of tens of minutes.  
   
 **How late our data arrives**  
   
 Not measurable for the charts: a chart snapshot has no event time of its own. The `snapshot_date` is the UTC date of the retrieval, so the delay between the time a record describes and the time of the file that holds it is zero by construction.  
   
  A run at 04:07 UTC fetches the chart as Deezer shows it at that moment. Whether Deezer revises a day's chart later is unknown (not tested), which is why the version rule exists. The release dates (`track_detail.release_date`) are a different  
  kind of time: they describe the track, not the data, and are not used for freshness.  
   
 **The source's memory**  
   
 **Zero.** Deezer returns only the current chart. A missed run loses that day's snapshot permanently: the next run cannot fetch it. This is the main limit of the pipeline. Ingestion therefore cannot "heal" a missed run for the charts. What the pipeline does is notice it: `monitor.py` raises an ALARM for a gap between runs, for a day without all 23 genres (completeness against a calendar of days) and for a stale genre. The detail endpoints (track, artist, album) are re-fetched every run, so nothing is lost there (fan counts are stored per day). MusicBrainz keeps its data indefinitely, so ISRC lookups can be repeated at any time.  
   
 **3. Operations**  
- **Run by hand:** `python src/run_pipeline.py` (fetch, load, clean, validate), `python src/monitor.py` (is it healthy?).  
- **Rebuild / backfill:** `python src/run_pipeline.py --skip-ingest` rebuilds the whole database from the landed raw files without the network. After fixing a cleaning rule, run the same command: the cleaned layer is rebuilt on the whole history and two runs with the same `--run-time` give identical tables (drill 0).  
- **Schedule:** `ops/crontab.txt` (`crontab -e`, then `mkdir -p logs`). The machine must be on at 07:07: cron does not catch up on missed runs.  
- **Exit codes:** 0 success · 1 a step failed (the step's own code is passed on) · 2 bad `--run-time` · 75 another run is in  progress (nothing was run) · 124 a step ran out of time.  
- **Logs:** the run log is `data/pipeline_log.db` (table `pipeline_run`; query it with `python src/run_query.py --log sql/queries/run_log_summary.sql`);  the text output of every scheduled run is in `logs/pipeline.log`, the monitor's in `logs/monitor.log`.  
- **Lock:** `data/pipeline.lock` is created atomically and removed at the end of a run; a lock older than 4 hours is treated as left over from a crash.  
**Drills:** `python src/drills.py` runs all drills on temporary copies. The hook `PIPELINE_DRILL=hang:<step>` / `fail:<step>` replaces a step by a stub; it is off unless the variable is set.  
 **4. Evidence**  
 **The schedule**  
   
 Machine: Hasan Alparslan's laptop (Linux), interval: once a day at 07:07 local time, committed in `ops/crontab.txt`.  
   
    
   
  The schedule was installed on 2026-11-29T23:42Z.  
 **The run log**  
   
 Query `sql/queries/run_log_summary.sql` and its output on the day of tagging:  
   
 first_run | last_run | runs | days_covered | failed_steps  
2026-11-29T23:42Z | 2026-12-06T04:07Z | 9 | 8 | 0  
 Failures by step and cause (`sql/queries/run_log_failures.sql`):  
   
 step | exit_code | times | last_time | last_detail  
   
 src/clean.py | 0 | 1 | 2026-11-29T23:42Z | STATUS: COMPLETE  
   
 src/ingest.py | 0 | 1 | 2026-11-29T23:42Z | RESULT: finished OK  
   
 src/load.py | 0 | 1 | 2026-11-29T23:42Z | STATUS: COMPLETE  
   
 src/validate.py | 0 | 1 | 2026-11-29T23:42Z | STATUS: OK (see WARN lines, if any)  
 **Status of the scheduled operation (honest).** The pipeline was scheduled late. The run log covers 0  
   
  day(s) of scheduled runs yet, not the seven that the milestone asks for. Every row in `data/pipeline_log.db` was written by a real run of `run_pipeline.py`; nothing was added by hand. Runs started by hand are in the log too and do not count as scheduled runs. The schedule keeps running after the tag, and the log grows.  
   
 **Missed runs**  
   
  "not done yet: it needs at least three days of schedule"> Drill 6 below shows the monitor's ALARMs on a simulated clock, which proves that the checks can fail, not that data was recovered. Because the charts have no history (section 2), data of a missed day is **not** recovered by the next run: the completeness check keeps reporting that day.  
 **Drills**  
   
 Output of `python src/drills.py` (each drill runs on a temporary copy):  
   
 DRILL 0: builds from scratch and is reproducible  
   
   what we did: ran run_pipeline.py --skip-ingest twice with --run-time 2026-11-29T05:00Z on an empty folder  
   
   exit codes 0 and 0; every table identical after the second run: True  
   
   result: PASS  
   
 DRILL 1: credential / configuration failure  
   
   what we did: ran run_pipeline.py (with ingest) with MUSICBRAINZ_CONTACT empty (the project has no API key, this is its only required setting)  
   
   runner exit code 1; log rows: \[('src/ingest.py', 1)\]; last line: \['PIPELINE FAILED at src/ingest.py (exit code 1), run 03730994'\]  
   
   result: PASS  
   
    
   
 DRILL 2: a step that fails  
   
   what we did: added a trigger that makes every insert into artist_clean fail, then ran --skip-ingest  
   
   runner exit code 1; log rows: \[('src/load.py', 0), ('src/clean.py', 1)\] (validate did not run)  
   
   database unchanged by the failed run: True  
   
   result: PASS  
   
    
   
 DRILL 3: a step that hangs  
   
   what we did: replaced load.py by a stub that sleeps for an hour (PIPELINE_DRILL=hang:src/load.py), timeout 3 s  
   
   runner exit code 124; log rows: \[('src/load.py', 124)\]  
   
   result: PASS  
   
    
   
 DRILL 4: two runs at once  
   
   what we did: started a run that holds the lock (hanging step), then started a second run  
   
   second run exit code 75 (75 = already running); last line: \['PIPELINE NOT STARTED: another run is in progress (lock /tmp/tmpkjcrh9qc/d4.lock)'\]  
   
   log rows (only the first run wrote any): \[('src/load.py', 124)\]  
   
   result: PASS  
   
 DRILL 5: an old file re-loaded after a newer version  
   
   what we did: landed a copy of 20261130T000051Z_6918661.json with the same day but an earlier time and nb_fan = 111, then loaded again  
   
   nb_fan before (5132,), after re-loading the older file (5132,) (111 would mean the old file won)  
   
   result: PASS  
   
    
   
 DRILL 6: missed runs: monitor.py raises ALARMs  
   
   what we did: last run was 2026-11-29T05:00Z; asked monitor.py for 2026-12-02T09:00Z, as if three daily runs had been missed (a simulated clock: the real demonstration needs real days, see docs/pipeline.md)  
   
   monitor exit code 1  
   
   monitor.py at 2026-12-02T09:00Z  
   
   ALARM  last success                   2026-11-29T05:00Z, 76.0 hours ago (limit 36)  
   
   ALARM  gaps between runs              1 gap(s) over 36 h, e.g. 2026-11-29T05:00Z -> 2026-12-02T09:00Z = 76 h  
   
   ALARM  completeness (days x genres)   7 day(s) incomplete: 2026-11-25 (0/23 genres), 2026-11-26 (0/23 genres), 2026-11-27 (0/23 genres), 2026-11-28 (0/23 genres), 2026-11-30 (0/23 genres)  
   
   ALARM  freshness from --now           23 genre(s) stale or empty, e.g. Hepsi (latest 2026-11-29)  
   
    
   STATUS: 4 ALARM(S)  
   
   result: PASS  
   
 7 of 7 drills passed  
  
|  |  |  |  
| - | - | - |  
|   |    |    |  
| **Drill** |  **What we did** |  **What the log, the runner and the monitor said** |  
| 1 Credential failure |  ran with `MUSICBRAINZ_CONTACT` empty (the project has no API key; this is its only required setting) |  `ingest.py` exits 1, the runner exits 1, one row in the log, no later step ran |  
| 2 A step that fails |  a trigger made every insert into `artist_clean` fail |  the runner stopped at `clean.py` (exit 1); `validate.py` is not in the log; the database is unchanged |  
| 3 A step that hangs |  `load.py` replaced by a stub that sleeps, timeout 3 s |  exit code 124, logged |  
| 4 Two runs at once |  a run holding the lock, then a second run |  the second exits 75 and writes no row |  
| 5 An old file re-loaded |  a copy of a raw file with an earlier time and another value, loaded after the newer one |  the newer value stays |  
| 6 Missed runs |  monitor.py asked for a clock three days after the last run |  four ALARMs: last success, gaps, completeness, freshness |  
  
   
   
   
 **The monitor and validate thresholds**  
  
|  |  |  |  
| - | - | - |  
|   |    |    |  
| **Constant** |  **Value** |  **Why** |  
| `MAX_HOURS_SINCE_SUCCESS` |  36 |  the pipeline runs daily: 24 hours plus 12 hours of slack for a late start |  
| `MAX_GAP_HOURS` |  36 |  same reason; a larger gap means at least one missed run |  
| `FRESH_MAX_AGE` |  1 day |  one missed run is tolerated here (completeness reports it separately) |  
| `LAST_PERIOD_GRACE` |  4 hours |  today's snapshot is expected only after the 04:07 UTC run |  
| `FRESH_MODIFIER` (validate) |  1 day |  same as above, measured from `--run-time` |  
| `VOLUME_FACTOR` (validate) |  10 |  zero, or ten times or a tenth of a typical day's chart rows, is a WARN |  
  
   
   
   
 No permanent WARNs: two things that are always true are INFO lines and not WARNs, on purpose: the share of artists with a fan count (a small share, because `ingest.py` fetches details for at most `MAX_ITEMS` = 100 items per run) and the songs that appear under several track ids (M3 issue I-08). A WARN on every run would stop being read.  
   
 **monitor.py on the day we tagged**  
monitor.py at 2026-12-06T19:58Z  
PASS   last success                   2026-12-06T04:07Z, 15.8 hours ago (limit 36)  
PASS   gaps between runs              none over 36 hours in the last 7 days  
PASS   completeness (days x genres)   every day of the last 7 has all 23 genres  
PASS   freshness from --now           every genre has a snapshot from the last day  
STATUS: ALL CHECKS PASS  
 **5. What can still go wrong**  
- **A missed run loses that day's chart for good** (source memory zero). The monitor reports it; nothing recovers it.  
- **The laptop is the single point of failure.** If it is off or asleep at 07:07, nothing runs, and cron does not catch up. The monitor  
   
    
   
  runs on the same machine and cron: if the whole machine is off, nothing reports it. A monitor on another machine would be needed.  
- **A change in the source's format** (a renamed field, a different chart length) may pass `ingest.py` and show up only as odd data;  
   
  `validate.py` catches missing genres, bad positions and volume changes, not every change.  
- **Deezer revising a chart after we fetched it** is not detected.  
- **`MAX_ITEMS`** means most artists never get a fan count: this is a coverage limit, not a failure, so it is an INFO line.  
- **A stale lock** after a crash blocks runs for up to 4 hours (exit 75).  
- **A step that exits 0 without doing its job** would pass the runner; the checks in `validate.py` and the completeness check of `monitor.py` are the second line of defence.  
- **The time zone:** cron uses the machine's time zone, the log UTC. If the time zone of the machine changes, the run moves in UTC.  
