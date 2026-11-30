-- Question: what does the run log say about the schedule? (run it with: python src/run_query.py --log sql/queries/run_log_summary.sql)
-- Result grain: one row for the whole log.
-- Each run writes one row per step, so runs are counted as distinct run_id, days as distinct UTC dates of run_time.
SELECT MIN(run_time)                          AS first_run,
       MAX(run_time)                          AS last_run,
       COUNT(DISTINCT run_id)                 AS runs,
       COUNT(DISTINCT substr(run_time, 1, 10)) AS days_covered,
       SUM(CASE WHEN exit_code <> 0 THEN 1 ELSE 0 END) AS failed_steps
FROM pipeline_run;
