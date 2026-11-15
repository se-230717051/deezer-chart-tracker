# Exploratory Analysis: deezer-chart-longevity-pipeline

## 1. Summary

The question is what goes with a Deezer chart track being in the top 20 rather than at positions 21 to 100, and,
with two snapshot days (2026-10-12 and 2026-11-15), whether top tracks stay. Of the 20 tracks in the global top 20 on
12 October, 13 (65%) were still in the top 20 and 19 (95%) were still in the chart 34 days later. Top-20 tracks are not
clearly shorter or longer than the others (median difference -3.5 s, 95% interval [-13.0, 4.0]), and fan count
has only a weak negative relation to chart position in the global chart (Spearman -0.19, n = 100). All findings are
exploratory, and fan counts exist for only 19% of the chart entries. The main thing that could change the picture is
more snapshot days, especially with a 7-day gap as in the M0 question. M3 issues fixed since the M3 tag: none.

## 2. Raw versus cleaned

Key number: the median fan count of the artists behind the global top-20 tracks (one value per track, latest
snapshot, 2026-11-15).

Raw query (`artist_fans`, no flag filter):

```sql
SELECT af.nb_fan FROM chart_entry AS ce
JOIN genre AS g ON g.genre_key = ce.genre_key
JOIN track AS t ON t.track_key = ce.track_key
JOIN artist_fans AS af ON af.artist_key = t.artist_key AND af.snapshot_date = ce.snapshot_date
WHERE g.deezer_id = 0 AND ce.position <= 20 AND ce.snapshot_date = '2026-11-15';
```

Cleaned query: the same with `artist_fans_clean`, `nb_fan_flag IN ('ok','unusual_low','unusual_high')` and
`nb_fan IS NOT NULL`.

| | raw (M2) | cleaned |
|---|---|---|
| n (tracks) | 20 | 20 |
| median fan count | 4,960,808 | 4,960,808 |
| mean fan count | 6,691,222 | 6,691,222 |

Cleaning changed nothing for this number, and that is a result: the M3 rules set a value to NULL only when it is
impossible, and no fan count was impossible (M3 report, "Checked and not found"). Where cleaning did change a count is
identity: distinct artists among the tracks are 1,675 on the raw tables and 1,674 after the identity decisions (the two
`Vacra` profiles are treated as one artist; this decision is inferred and not yet confirmed, see the M3 report).

## 3. The question and its summary

Question: how long are the tracks in each genre chart, and does the answer depend on the summary?
(notebook §2, latest day, flag filter `ok + unusual_high + unusual_low`, n = 100 chart entries per genre.)

The summary is the **median** duration per genre. Durations are right-skewed (overall mean 215.9 s, median
206.0 s), and the median is not moved by a few very long tracks. The mean and the 95th percentile answer other
questions: the mean "how long on average, long tracks included", the 95th percentile "how long are the long tracks".

| Genre | n | median (s) | mean (s) | p95 (s) |
|---|---|---|---|---|
| Brezilya müziği (shortest by median) | 100 | 128.0 | 142.4 | 256.6 |
| Hepsi (global chart) | 100 | 202.0 | 206.0 | 286.2 |
| Metal (longest by median) | 100 | 268.5 | 288.8 | 477.8 |
| Blues (longest by p95) | 100 | 260.0 | 280.1 | 486.6 |

The summaries mostly agree: the Spearman correlation of the genre rankings is 0.95 between median and mean, 0.80 between
mean and p95, and 0.67 between median and p95. At the top they differ: Metal has the longest median and mean, Blues
the longest 95th percentile. The first ranking answers "which genre has the longest typical track", the second "which
genre has the longest long tracks". The shortest genre by median and mean is Brezilya müziği; by p95 it is Asya müziği.

## 4. What the data is made of

**Shape** (figures 1 and 2). Duration is right-skewed: the mean is 10 s above the median, and the 95th percentile of a
genre reaches 487 s. The histogram bin width was chosen after trying three widths: 5 s gives 253 bins and is noisy (the
tallest bin holds 90 of 2,300 entries); 30 s gives 43 bins and puts 476 entries in one bin, which hides the shape; 10 s
(127 bins, tallest bin 168) shows the main hump and the tail. The ECDF shows the same data without bins, overall and for
the four genres with the shortest and longest medians. Fan counts range from 44 to 20,971,170, about 5.7 orders of
magnitude with a median of 706,468, so they are shown on a log scale and summarised by the median.

![Duration shape](../figures/fig1_duration_shape.png)

![Fan count shape](../figures/fig2_fans_shape.png)

**Coverage** (figure 3). Each chart has 100 positions, and all 23 genres have 100 entries on 2026-11-15. Fan counts
exist for 428 of the 2,300 chart entries (19%) and release dates for 279 (12%): `ingest.py` fetches details for
at most `MAX_ITEMS` = 100 items, in order of first appearance, so the global chart is covered and most genres are
not. Five genres have no artist with a fan count at all.

![Coverage](../figures/fig3_coverage.png)

**Coverage rules.**

| Aggregate | Rule | Why | Without the rule | With the rule |
|---|---|---|---|---|
| median duration of a genre | at least 90 of 100 rows with a trusted duration | a median of a half-empty chart describes only the rows present | 23 genres; overall median 206.0 s | 23 genres (all pass); 206.0 s |
| median fan count of a genre | at least 10 artists with a count | a median of two or three artists is not a statement about a genre | 18 genres could be reported | 12 genres can be reported |

Rule 1 changes nothing because duration is complete; rule 2 removes six genres (Yeniler, Blues, Asya müziği, Klasik,
Folk, Metal) whose fan-count medians would rest on 1 to 8 artists.

**Flag filter.** Reported: `ok + unusual_high + unusual_low` for durations, because the unusual values are real tracks
(M3 report). With `ok` only, 83 of the 2,300 entries on this day are dropped.

| Filter | entries | median (all) | mean (all) | median top-20 | median rest |
|---|---|---|---|---|---|
| ok | 2,217 | 203.0 | 206.1 | 203.0 (n = 445) | 203.0 (n = 1,772) |
| ok + unusual | 2,300 | 206.0 | 215.9 | 206.0 (n = 460) | 206.0 (n = 1,840) |

The filter moves the overall median by 3 s and the mean by 9.8 s, but the top-20 and rest medians are identical under
both, so the comparison in section 7 does not depend on this choice.

## 5. Time

**Clock.** A snapshot is labelled with the UTC date of retrieval. Charts update once a day, so no hour-of-day question
arises and no time-zone conversion is needed. Release dates are calendar dates from the provider, with no time zone.

**Edges.** First snapshot day 2026-10-12 (2,299 entries; one chart has 99 rows, M3 issue I-11), last 2026-11-15
(2,300 entries); all 23 genres are present on both days.

**Persistence.** Of the 20 tracks in the global top 20 on 2026-10-12, 13 (65%) are in the top 20 on 2026-11-15 and 19
(95%) are still in the global chart. The two days are 34 days apart, not the 7 days of the M0 question, so this is a
long-gap version of the question, from one pair of days.

**Two scales** (figure 4): weekday of release and age at the snapshot. Of the 100 global-chart tracks with a release
date, 57 were released on a Friday (an even spread would be 14%), 45 are under a year old and 49 are more than 3 years
old.

![Release time](../figures/fig4_release_time.png)

**Calendar.** Fridays dominate. A likely cause is the global Friday release day used by the industry; this is inferred
from the pattern and not checked against a source. Holidays were not checked separately: the release-date sample is
100 tracks.

## 6. Relationships

Fan count against chart position in the global chart (figure 5), plotted first (n = 100 tracks), then measured.

![Fans against position](../figures/fig5_fans_vs_position.png)

| Subset | Pearson | Spearman | n |
|---|---|---|---|
| all tracks | -0.20 | -0.19 | 100 |
| without the 5 artists with most fans | -0.19 | -0.18 | 95 |
| explicit = 0 | not computed | -0.26 | 77 |
| explicit = 1 | not computed | +0.14 | 23 |

The relationship is weak: artists in the highest fan-count quartile have a median position of 38, the lowest quartile
63, but the middle quartiles (46.5 and 52) are not in order. Spearman describes the picture better than Pearson, because
fan counts span several orders of magnitude and the question is about order. Removing the five biggest artists does not
change it, so no handful of artists makes the relationship. Splitting by the explicit flag gives -0.26 and +0.14, with only 23 explicit
tracks, which is not enough to say whether the flag matters. This is the relationship within the global chart only.

## 7. The comparison

Median duration of tracks whose best chart position is in the top 20, versus the rest. Unit: the track (a track in
several charts counts once, at its best position), 2,000 bootstrap resamples over tracks, seed 20261115, flag filter
`ok + unusual_high + unusual_low`.

![Top 20 versus the rest](../figures/fig6_top20_vs_rest.png)

| | difference (s) | 95% interval | n top / n rest |
|---|---|---|---|
| unadjusted | -3.5 (202.5 vs 206.0) | [-13.0, 4.0] | 418 / 1,647 |
| within genre (stratified, 23 genres) | -7.3 | [-12.5, 3.2] | 418 / 1,647 |

Both intervals include 0, so there is no clear duration difference; with `ok` only the unadjusted difference is -4.0 s.

**Composition check.** The two groups have almost the same genre mixture (about 4.8% per genre in each), which is built
into the definition: every genre chart contributes its top 20 and about 80 other tracks. The within-genre estimate
therefore differs little from the unadjusted one and the sign does not change; there is no Simpson reversal here.

**Looks.** Six comparisons of the top 20 against the rest were computed (notebook §7, look log): median duration (-3.5 s),
mean duration (-6.9 s), 95th percentile of duration (-11.4 s), explicit share (+0.4 percentage points), median fan count
(+3.3 million, global chart only) and Friday share (-21 percentage points, global chart only). Duration was chosen
because it is one of the predictors named in the M0 question, not because it had the largest difference. With six looks, any one striking
result would be a hypothesis, not a finding.

## 8. Findings

| ID | Finding | Evidence | Label | What would change it | Explored by |
|---|---|---|---|---|---|
| F-01 | 13 of the 20 global top-20 tracks of 12 Oct were still in the top 20 on 15 Nov, and 19 of 20 were still in the chart | Notebook §5 | Exploratory (one pair of days, 20 tracks) | More snapshot days; a 7-day gap; the genre charts | Hasan Alparslan |
| F-02 | Top-20 tracks are not clearly shorter or longer than the rest (-3.5 s, interval [-13.0, 4.0]; within genre -7.3 s, [-12.5, 3.2]) | Figure 6 | Exploratory | More days of data; a different definition of "top" | Hasan Alparslan |
| F-03 | Genres differ far more in duration (median 128 s to 268.5 s) than top-20 differs from the rest, and the genre ranking depends on the summary (median versus 95th percentile: Spearman 0.67) | Figures 1 and notebook §2 | Confirmed (arithmetic, for this day) | Another day; a different flag filter (the ranking by the mean is almost the same) | Hasan Alparslan |
| F-04 | In the global chart, artists with more fans rank slightly higher (Spearman -0.19, n = 100); no handful of artists drives it, and the explicit split is inconclusive | Figure 5 | Exploratory | Fan counts for more artists; the genre charts | Hasan Alparslan |
| F-05 | Fan counts exist for 19% of the chart entries and release dates for 12%; five genres have none | Figure 3 | Confirmed (arithmetic: `MAX_ITEMS` limit) | Raising `MAX_ITEMS` and running `ingest.py` again | Hasan Alparslan |
| F-06 | 57 of the 100 global-chart tracks with a release date were released on a Friday | Figure 4 | Exploratory (cause inferred) | Share by age group; the genre charts | Hasan Alparslan |

### Back to cleaning

Nothing in the cleaned layer was wrong; one thing was missed and is added to the M3 issues register as I-12 (family 5,
categories). The genre names come back in Turkish ("Hepsi" for the global chart, "Yeniler", which means "new"): the names
appear to depend on the request's locale (inferred), and "Yeniler" may be a new-releases chart rather than a genre
(not confirmed). `clean.py` does not change genre names, so nothing to fix there; modelling must treat the global
chart and "Yeniler" separately from real genres. One value to inspect later: the median duration of 128 s in
"Brezilya müziği" is plausible for short tracks but was not checked track by track. The checks that would have shown a
cleaning error are the unusual-value flags on durations (notebook §3), the identity count (§1) and the coverage table (§4).

### Forward to modelling

- The target (still in the top 20 seven days later) needs snapshots 7 days apart; so far there are two days, 34 days
  apart. Take daily snapshots first.
- Fan counts exist for few artists: a model that needs them is trained on the global chart only, or `ingest.py`
  must fetch more details first. Genres with fewer than 10 artists with a count should not be modelled separately.
- Leakage: Deezer's `rank` field and the chart position are outcomes of popularity and must not be predictors of staying
  in the chart.
- Friday releases enter the chart together: a time split must keep release weeks together.
- Treat "Hepsi" and "Yeniler" apart from genres.

## 9. What we can't say

- Anything about 7-day chart longevity: there are two snapshot days, 34 days apart, and the persistence figure rests on 20 tracks.
- Anything about artists without a fan count (about 80% of chart entries) or about tracks without a release date.
- Whether the Friday share is a real release pattern or an effect of which tracks have a release date.
- The findings are exploratory: seen in this data, not tested on data we did not look at. Six comparisons were looked at.
- The intervals describe variation between tracks on one day; they say nothing about other days.
