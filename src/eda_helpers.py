"""Helpers for notebooks/m4_eda.ipynb. Nothing here changes the database."""
import hashlib
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

import clean
import db

ROOT = db.ROOT
FIG_DIR = ROOT / "figures"
ALL_QUERIES = {**db.TABLE_QUERIES, **clean.CLEAN_QUERIES}   # every table: M2 + cleaned layer


def connect_ro(path=None):
    """Open the database READ-ONLY: an accidental write raises an error."""
    path = Path(path or db.DB_PATH).resolve()
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def fingerprint(con):
    """One hash per table. Equal before and after = the notebook changed nothing."""
    return {table: hashlib.sha256(repr(sorted(con.execute(query).fetchall(), key=repr)).encode()).hexdigest()
            for table, query in ALL_QUERIES.items()}


def spearman(x, y):
    """Spearman correlation = Pearson correlation of the ranks (no scipy needed)."""
    return x.rank().corr(y.rank())


def ecdf(values):
    x = np.sort(np.asarray(values, dtype=float))
    return x, np.arange(1, len(x) + 1) / len(x)


def bootstrap_median_diff(a, b, reps, seed):
    """95% interval for median(a) - median(b), resampling the units (rows) of each group."""
    rng = np.random.default_rng(seed)
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    diffs = np.empty(reps)
    for i in range(reps):
        diffs[i] = (np.median(rng.choice(a, size=len(a), replace=True))
                    - np.median(rng.choice(b, size=len(b), replace=True)))
    return np.percentile(diffs, [2.5, 97.5])


def save_figure(fig, name, title, subtitle, caption):
    """Finding as title, question as subtitle, n + flag filter + clock as caption. Written by code."""
    FIG_DIR.mkdir(exist_ok=True)
    fig.text(0.01, 0.985, title, fontsize=13, fontweight="bold", va="top", ha="left")
    fig.text(0.01, 0.925, subtitle, fontsize=9.5, color="#444444", va="top", ha="left")
    fig.text(0.01, 0.012, caption, fontsize=8, color="#444444", va="bottom", ha="left", wrap=True)
    fig.tight_layout(rect=(0, 0.09, 1, 0.88))
    path = FIG_DIR / name
    fig.savefig(path, dpi=130)
    return path
