**deezer-chart-longevity-pipeline**  
   
    
 **The question**  
  Can we predict whether a track that enters a Deezer genre chart will still be in the top 20 (or climb) seven days later, using artist fan count, album age, genre, track duration and the explicit-content flag?  The project also looks at which factors (artist popularity, release recency or genre) matter most for chart longevity. A label, playlist curator or artist manager could use this to decide which new releases deserve promotion. MusicBrainz metadata (artist country, tags) adds context that Deezer alone does not give.  
   
  **Data sources**  
   
    
   
  Details and provenance are in [docs/sources.md.](docs/sources.md "docs/sources.md")  
- Deezer charts and genres  
- Deezer track, artist and album details  
- MusicBrainz recordings (looked up by ISRC)  
   
    
   
  Data from the [Deezer API and ](https://developers.deezer.com/api "https://developers.deezer.com/api")[MusicBrainz.  
   
    
   
     
   
    
   
   Raw data is not committed to this repository.  
   
  **How to run it**  
   
    
   
  Needs Python 3.9 or newer.](https://musicbrainz.org "https://musicbrainz.org")  
```  
git clone https://github.com/se-230717051/deezer-chart-tracker.git      
   cd deezer-chart-tracker      
         
   python -m venv venv      
   source venv/bin/activate        # Windows: venv\Scripts\activate      
         
   pip install -r requirements.txt      
         
   cp .env.example .env            # Windows: copy .env.example .env      
   # open .env and put your e-mail after MUSICBRAINZ_CONTACT=      
         
   python src/ingest.py      
         
      
   
```  
No API key is needed. Environment variables:  
- `MUSICBRAINZ_CONTACT` (required): your e-mail, sent to MusicBrainz in the User-Agent header  
- `MAX_ITEMS` (optional, default 100): max tracks / artists / albums / ISRC lookups per run  
   
    
   
  A run takes a few minutes. Every run saves new files in `data/raw/<source>/` named with the UTC time  
   
    
   
     
   
    
   
   (for example `20261012T091244Z_genre0_p1.json`). Old files are never overwritten.  
   
    
   
     
   
    
   
   The script prints a summary at the end.  
   
  **Repository structure**  
```  
├── README.md      
   ├── requirements.txt      
   ├── .env.example           environment variable names (the real .env is not committed)      
   ├── .gitignore      
   ├── data/      
   │   ├── raw/               landed raw data (not committed, created by ingest.py)      
   │   └── mappings/          identity decisions as CSV (artist_identity.csv)      
   ├── sql/      
   │   ├── schema.sql         M2 tables      
   │   ├── clean_schema.sql   cleaned layer      
   │   └── queries/           analytical queries      
   ├── src/      
   │   ├── ingest.py          M1: download raw data      
   │   ├── db.py, load.py     M2: connection helper, loader      
   │   ├── checks.py          M2: six database checks      
   │   ├── clean.py, clean_config.py, validate.py, checks_m3.py   M3: cleaning and validation      
   │   ├── eda_helpers.py     M4: helpers for the notebook      
   │   └── explore.py, profile_m3.py, run_query.py   helper scripts      
   ├── notebooks/      
   │   ├── m3_profile.ipynb   M3 profile      
   │   └── m4_eda.ipynb       M4 exploration      
   ├── figures/               written by m4_eda.ipynb      
   └── docs/      
       ├── sources.md         data source cards      
       ├── cleaning_report.md M3 report      
       └── eda_report.md      M4 report      
         
      
   
```  
**Data Model**  
   
    
   
  **ER diagram**  
```  
erDiagram      
       GENRE ||--o{ CHART_ENTRY : "has"      
       TRACK ||--o{ CHART_ENTRY : "appears in"      
       ARTIST ||--o{ TRACK : "performs"      
       ALBUM ||--o{ TRACK : "contains"      
       ARTIST ||--o{ ARTIST_FANS : "has"      
       TRACK ||--o| TRACK_DETAIL : "has"      
       ALBUM ||--o| ALBUM_DETAIL : "has"      
       TRACK ||--o{ TRACK_RECORDING : "matches"      
       RECORDING ||--o{ TRACK_RECORDING : "matches"      
         
       GENRE { INTEGER genre_key PK      
               INTEGER deezer_id UK      
               TEXT name      
               TEXT retrieved_at }      
       ARTIST { INTEGER artist_key PK      
                INTEGER deezer_id UK      
                TEXT name      
                TEXT retrieved_at }      
       ALBUM { INTEGER album_key PK      
               INTEGER deezer_id UK      
               TEXT title      
               TEXT retrieved_at }      
       TRACK { INTEGER track_key PK      
               INTEGER deezer_id UK      
               TEXT title      
               INTEGER duration      
               INTEGER explicit      
               INTEGER artist_key FK      
               INTEGER album_key FK      
               TEXT retrieved_at }      
       TRACK_DETAIL { INTEGER track_key PK, FK      
                      TEXT isrc      
                      TEXT release_date      
                      TEXT retrieved_at }      
       ALBUM_DETAIL { INTEGER album_key PK, FK      
                      TEXT release_date      
                      INTEGER nb_tracks      
                      TEXT retrieved_at }      
       CHART_ENTRY { INTEGER genre_key PK, FK      
                     TEXT snapshot_date PK      
                     INTEGER position PK      
                     INTEGER track_key FK      
                     INTEGER rank      
                     TEXT retrieved_at }      
       ARTIST_FANS { INTEGER artist_key PK, FK      
                     TEXT snapshot_date PK      
                     INTEGER nb_fan      
                     TEXT retrieved_at }      
       RECORDING { INTEGER recording_key PK      
                   TEXT mbid UK      
                   TEXT title      
                   INTEGER length_ms      
                   TEXT first_release_date      
                   TEXT retrieved_at }      
       TRACK_RECORDING { INTEGER track_key PK, FK      
                         INTEGER recording_key PK, FK      
                         TEXT retrieved_at }      
         
      
   
```  
(`quarantine` is not drawn: it has no foreign keys.)  
   
    
   
  **Grain of every table**  
- `genre`: one row = one Deezer genre.  
- `artist`: one row = one Deezer artist.  
- `album`: one row = one Deezer album.  
- `track`: one row = one Deezer track.  
- `track_detail`: one row = the extra details (ISRC, release date) of one track.  
- `album_detail`: one row = the extra details (release date, number of tracks) of one album.  
- `chart_entry`: one row = one chart position in one genre chart on one day.  
- `artist_fans`: one row = the fan count of one artist on one day.  
- `recording`: one row = one MusicBrainz recording.  
- `track_recording`: one row = one Deezer track matched to one MusicBrainz recording (by ISRC).  
- `quarantine`: one row = one raw record that could not be loaded, with the reason.  
   
  **Decisions and findings**  
   
  **Keys.** Every entity has a surrogate key and keeps the Deezer id (or the MusicBrainz id) as  
   
   `NOT NULL UNIQUE`. A chart entry is identified by (genre, day, position); the day is the UTC date of the file. If the chart was fetched twice on one day, the later file wins. An artist's fan count is identified by (artist, day). The keys were tested with `src/explore.py` on the first snapshot (2026-10-12):  
- (genre, day, position) is unique after keeping the latest file per day: 4,598 items in the files, 2,299 distinct keys (the chart was fetched twice that day); 0 positions missing.  
- A track id always has the same title and artist: 2,048 distinct track ids, 0 whose title or artist changes.  
- Every reference resolves: 1,176 artists and 2,048 tracks in the charts; 0 artist files and 0 track files point to something that is not in a chart; 0 of the tracks with details lack an ISRC.  
   
  **Missing values.** A missing value (`null`, empty) is stored as NULL and means "not recorded". A real 0  
   stays 0 (for example `nb_fan = 0`). Text where a number belongs, and invalid dates such as Deezer's  
   
   `0000-00-00`, become NULL and are counted in "values cleaned". MusicBrainz dates that are only a year  
   (`2013`) become NULL too, because the column holds full dates only.  
   
  **Unknown references.** A record that points to something we do not have (a detail file for a track that is in no chart, a chart item without a track, artist or album id or without a position, a chart of an unknown genre, an ISRC no track has) goes to the `quarantine` table with the reason and the raw record. It is not dropped and it does not crash the load. The quarantine table is rebuilt on each run, so it always shows the  current state.  
   
  **Change over time.** Names and titles are type 1: the latest retrieved version replaces the old one.   
   
   Things that change daily (chart positions, fan counts) are not stored on the entity but as events with a  date, so the history is kept.  
   
  **Known issues.**  
- `ingest.py` fetches details for at most `MAX_ITEMS` tracks/artists/albums per run, so many artists have no fan count.  
- One ISRC can belong to several Deezer tracks, and one track can match several MusicBrainz recordings.  
- Partial MusicBrainz dates (year only) are lost.  
- Nothing was quarantined in the first load. 16 values were cleaned to NULL (see the load summary).  
   
  **One analytical query**  
   
  `sql/queries/global_top20_longevity.sql` answers: which tracks stayed in the global top 20 on the most  
   snapshot days? Result grain: one row per track (`chart_entry` has one row per genre, day and position;  filtering to the global chart and position <= 20 leaves one row per track per day, and the joins to `track`  
   
   and `artist` are many-to-one).  
```  
SELECT t.title,      
          a.name                          AS artist,      
          COUNT(DISTINCT c.snapshot_date) AS days_in_top20,      
          MIN(c.position)                 AS best_position      
   FROM chart_entry AS c      
   JOIN genre  AS g ON g.genre_key  = c.genre_key      
   JOIN track  AS t ON t.track_key  = c.track_key      
   JOIN artist AS a ON a.artist_key = t.artist_key      
   WHERE g.deezer_id = 0      
     AND c.position <= 20      
   GROUP BY t.track_key      
   ORDER BY days_in_top20 DESC, best_position ASC      
   LIMIT 10;      
         
      
   
```  
Output (`python src/run_query.py sql/queries/global_top20_longevity.sql`):  
```  
       
      
   
```  
title | artist | days_in_top20 | best_position  
   
    
   
  Dai Dai | Shakira | 2 | 1  
   
    
   
  Loser | Tame Impala | 2 | 2  
   
    
   
  Dracula (with JENNIE) | Tame Impala | 2 | 3  
   
    
   
  Movin' To The Sun | HUGEL | 2 | 4  
   
    
   
  Get Lucky (Radio Edit - feat. Pharrell Williams and Nile Rodgers) | Daft Punk | 2 | 4  
   
    
   
  Billie Jean | Michael Jackson | 2 | 6  
   
    
   
  Skyfall | Adele | 2 | 6  
   
    
   
  Beat It | Michael Jackson | 2 | 7  
   
    
   
  Self Aware | Temper City | 2 | 9  
   
    
   
  Another Love | Tom Odell | 2 | 12  
   
    
   
  **How to build the database**  
   
    
   
  From a fresh clone, with the raw data already landed by `python src/ingest.py`:  
```  
python src/load.py      # builds data/deezer.db from data/raw/ (run it again: nothing changes)      
   python src/checks.py    # six checks, on a temporary copy      
         
      
   
```  
**Data Quality**  
   
    
   
  The raw data have four kinds of problems: text that looks equal but is not (padded and non-breaking  
   
   spaces, decomposed accents), artists that may be recorded twice, a few extreme but real numbers, and a  
   
   large coverage gap (only about 100 of the 1,675 artists have a fan count). The cleaned layer keeps every  
   
    
   row, stores raw value, cleaned value and a flag side by side, and never imputes. Details, evidence and  
    
   
   decisions: [docs/cleaning_report.md.  
    
   
  From a fresh clone, with raw data already landed by `python src/ingest.py`:](docs/cleaning_report.md "docs/cleaning_report.md")  
```  
python src/load.py       # M2 tables      
   python src/clean.py      # cleaned layer (cleaned tables, identity_map, views)      
   python src/validate.py   # data-quality checks: PASS / WARN / STOP      
   python src/checks_m3.py  # proves clean.py and validate.py behave (temporary copies only)      
         
      
   
```  
Identity decisions are data, not code: [data/mappings/artist_identity.csv.  
    
     
   
    
   The profile is in `notebooks/m3_profile.ipynb` (run it after `load.py`).  
   
    
   
  **Exploration**  
   
    
   
  ![](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAALklEQVR4nO3OMQEAAAjDsIF/z0MGT2qgmbb5bF/vAAAAAAAAAAAAAAAAAAAASQ5AtAM9yMAItAAAAABJRU5ErkJggg==)  
   
    
   
  On two snapshot days 34 days apart, 13 of the 20 tracks in the global top 20 were still in the top 20 and  
   
    
   
     
   
    
   
   19 of 20 were still in the chart (exploratory, 20 tracks). Top-20 tracks are not clearly shorter or longer  
   
    
   
     
   
    
   
   than the others (median difference -3.5 s, 95% interval \[-13.0, 4.0\]; exploratory), and artists with more  
   
    
   
     
   
    
   
   fans rank only slightly higher in the global chart (Spearman -0.19, n = 100; exploratory). Fan counts exist  
   
    
   
     
   
    
   
   for only 19% of the chart entries, so most comparisons by genre rest on the global chart. Details:  
   
    
   
     
   
    
   
   ](data/mappings/artist_identity.csv "data/mappings/artist_identity.csv")[docs/eda_report.md.  
   
    
   
  Reproduce everything from a fresh clone with landed raw data:](docs/eda_report.md "docs/eda_report.md")  
```  
python src/load.py      
   python src/clean.py      
   python src/validate.py      
   jupyter nbconvert --to notebook --execute --inplace notebooks/m4_eda.ipynb      
         
      
   
```  
The notebook opens the database read-only and writes its figures to `figures/`.  
   
    
   
  **Status**  
   
    
   
  M5 — pipeline running on a schedule since 2026-11-30  
    
   
  **Team**  
- Hasan Alparslan (230717051) - GitHub: `se-230717051`  
   
    
   
 Pipeline  
   
   
 python src/run_pipeline.py                 # fetch, load, clean, validate  
   
 python src/run_pipeline.py --skip-ingest   # rebuild from landed raw data (no network)  
   
 python src/monitor.py                      # is it healthy?  
   
  The pipeline runs once a day at 07:07 (the Deezer charts update daily); the schedule is committed inops/crontab.txt. Every step runs as its own process; the runner stops at the first failure and exits withthat step's code (124 for a timeout, 75 if another run is in progress), and every step is written to the run logdata/pipeline_log.db. monitor.py runs separately and raises an ALARM for a missing run, a gap, an incomplete day or a stalegenre. The charts have no history, so a missed day cannot be fetched later. Design, operation and evidence:docs/pipeline.md.  
