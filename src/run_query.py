"""Runs a .sql file against the database (or, with --log, against the pipeline run log) and prints the result.
Examples: python src/run_query.py sql/queries/global_top20_longevity.sql
          python src/run_query.py --log sql/queries/run_log_summary.sql
"""
import sys
from pathlib import Path

import db

args = [a for a in sys.argv[1:] if a != "--log"]
con = db.connect_ro(db.LOG_DB_PATH) if "--log" in sys.argv else db.connect()
cursor = con.execute(Path(args[0]).read_text(encoding="utf-8"))
print(" | ".join(column[0] for column in cursor.description))
for row in cursor.fetchall():
    print(" | ".join(str(value) for value in row))
