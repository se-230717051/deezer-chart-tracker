-- Question: which steps failed, with which exit code, and what did they say last?
-- Result grain: one row per (step, exit code). 0 = success, 124 = timeout, 75 never appears (a locked run writes no row).
SELECT step, exit_code, COUNT(*) AS times, MAX(run_time) AS last_time, MAX(detail) AS last_detail
FROM pipeline_run
GROUP BY step, exit_code
ORDER BY step, exit_code;
