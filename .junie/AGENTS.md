# Project guidelines

C9 TacticalEye: a VALORANT scouting tool for coaches. `pipeline/` loads match data into
DuckDB, `api/` is FastAPI, `dashboard/` is Next.js 16. See README.md and docs/data-notes.md.

## Data licence (hard rules)
- Never commit, upload or publish the data, the database, the trained model, or any dataset
  derived from them that contains the data. Charts and aggregate results are fine.
- The data repository lives outside this project. Do not open files in it or in `data/`.
  Work from code, schema (`pipeline/tacticaleye_pipeline/schema.sql`) and test fixtures.
- Tests use synthetic fixtures only.

## Working rules
- Read `dashboard/AGENTS.md` and the bundled Next.js docs before changing the dashboard.
- Every number shown to a coach carries its sample size.
- Do not invent thresholds silently: record judgement calls in docs/data-notes.md.
- Before finishing: `.venv/bin/pytest`, `npm --prefix dashboard run lint`,
  `npm --prefix dashboard run build`.
- Commit in small steps. Do not push.
