# Roman WFI public MAST inventory

### Post-focus dashboard

Open postfocus/index.html. Run `python3 -B refresh.py` to rebuild from MAST through the previous complete UTC day. Auto mode uses 3 days normally, 15 days on Mondays and the previous two calendar months on the first of each month (takes priority over Monday). These are UTC File Date windows. The exposure-start cutoff remains 2026-10-13. Restore postfocus/ from inventory-state before running. MAST filedate refers to a detector file set. The latest recorded date per exposure is displayed. Only newly encountered sets, later dates and changed product levels trigger a product manifest lookup. The manifest tracks exact public filenames beginning with the set name plus underscore, excluding shared reference files. Compare by filename and size. A later date alone suggests reprocessing and does not prove which file changed. The first match on a historical exposure seeds a baseline, unless new product levels can already be established. Blank dates are untracked. Fields previously recorded are retained on partial updates. No File Date hit is interpreted as deletion. The exposure catalog in SQLite and file_windows have separate coverage. file_changes.csv records changes by file set, with suffixes relative to that set name. Each row in the dashboard shows the last detected event. The dashboard buttons select events from this run. Use --mode daily, weekly, monthly or full to override. This is a one-shot command. See DEPLOY.md for optional GitHub scheduling. Only the latest seven complete UTC days are flagged provisional, and older days can also change. Each successful local run retains the prior snapshot in a hidden .previous-* directory.

Within each program, 3 arcmin groups are assigned to the nearest field seed within 1 degree, largest groups first. These approximate fields support browsing. For PSF analysis use the smaller groups and verify the individual images. Field IDs and group IDs can change between runs. Use exposure keys to match snapshots. See fields.csv for the mapping. Internal calibrations are separate. The empirical focal-plane correction uses (3.41, −1.96) arcmin in the rotated frame. The main page and fields.csv use field centers, program_centers.csv uses the dominant fine pointing. The old programs.csv and psf.csv summaries group by visit prefix. fetch_centers.py is a legacy cache bootstrap only.

### Standalone test utility

From this directory, run a test hour:

```sh
python3 -m unittest -v
python3 inventory.py --start 2026-12-14T11:00:00Z --end 2026-12-14T12:00:00Z --hours 1
```

Open `output/index.html`; `output/exposures.json` is the portable machine-readable snapshot. Rows in the report come from all successfully fetched time windows saved in `output/inventory.sqlite3`, not just the most recent request. The former STScI curated inventory is separate and unchanged.

- Without date arguments the command refreshes the last three complete UTC days; this overlap can recover late-appearing records. Earlier gaps or older reprocessing need a separate historical refresh. For a resumable backfill, choose `--start`, `--end` (exclusive) and `--missing-only`; omit `--missing-only` to re-query the same dates.
- All public *detector* categories are included (L1-only is allowed, as is ENG). IDs are `visit_id + exposure index`; SCAs and available data levels are tracked as sets. This is a census only of the successfully queried windows, not every planned Roman visit. L3/catalog products are not independent exposures.
- API requests use UTC windows, split when a request times out or is dense, then paginate at 15 minutes or less. Failed windows are not saved as complete. Successful windows are committed independently; any failure exits non-zero and preserves the previously rendered HTML/JSON.
- `WIM`/`WSM` are planned mode flags, not verified tracking. `DEFO` is flagged in the archive mode; other records, including those after final adjustment, are not certified nominal focus. Assess PSF candidates using execution notes, telemetry and images.
- No upload or schedule is configured. To publish later, an approved GitHub workflow would persist the SQLite state across runs and deploy only the static report to Pages.



### All-sky field map

The offline dashboard embeds sky.html and sky.js. Plate carrée displays adaptive or fixed 2° and 5° RA/Dec bins with RA increasing leftward. Each bin sums exposures from mapped field centers. Color is linear in log10 N, with a common range for all PID choices and all grid sizes. Blank cells have no mapped centers. The pink dashed J2000 ecliptic latitude overlay uses 30° intervals without longitude lines and marks both ecliptic poles. Neither cell size nor counts represent coverage area.

Use the manual render workflow option to republish the current snapshot without querying MAST. It requires matching live status and stored query times.

Choose required imaging bands and a minimum number of distinct bands per program field. A field must contain every checked band across its visits. With checks, only checked WFI_IMAGE exposures count. A minimum alone counts all imaging bands in matching fields. Without either, all mapped exposure types count. View exposures applies the selection to the exposure table. Use +/− or Shift + wheel for 1–8× SVG zoom, drag to pan, and Fit sky to keep filters while restoring the full view. Auto uses 5° divided by the zoom factor (5°, 2.5°, 1.25°, 0.625°). Each zoom step regroups the same field centers locally and keeps screen cell size constant. Fixed grids retain their angular size. No MAST requests are made during zoom.
