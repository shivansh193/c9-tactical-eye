# C9 TacticalEye

VALORANT visual scouting platform. See [PRD.md](PRD.md). Current state: match data loads into DuckDB and the Scout view shows heatmaps, utility spots,
Operator profiles and anti-strat cards with a Markdown export.
The Execute mode shows repeated attack patterns and Predict estimates a round's outcome.
Self scores how readable a team's own habits are and flags recent changes.
Drift marks the points in a team's history where several habits changed at once.
On macOS, XGBoost needs OpenMP (`brew install libomp`).
Report writes a scouting brief with a model on Amazon Bedrock and is off unless
configured (see [docs/hosting.md](docs/hosting.md)). Minimaps load from valorant-api.com, so the dashboard needs a connection.

## Setup

Needs Python 3.12–3.14 and Node 20+.

```bash
python3.13 -m venv .venv
.venv/bin/pip install -e '.[dev]'
npm --prefix dashboard install
```

## Data

Clone the [hackathon data repository](https://github.com/cloud9esports/stl-hackathon-2026-grid-starter)
next to this one (or set `STL_DATA_DIR`), then load it. Takes about 90 seconds.

```bash
.venv/bin/python -m tacticaleye_pipeline.ingest
.venv/bin/python -m tacticaleye_pipeline.train
```

The data is licensed for the hackathon only. Never commit it or the database built from it.

## Add new matches

Drop one match feed into a running app, without reloading everything:

```bash
TACTICALEYE_UPLOADS=local .venv/bin/uvicorn tacticaleye_api.main:app --reload
```

An **Add matches** button appears in the dashboard. Or import from the command
line with `python -m tacticaleye_pipeline.importer events.jsonl.zst`. Every view
updates from the new match. The round predictor only learns from it after
`python -m tacticaleye_pipeline.train`. Ability slots are blank for imported
matches, because they come from a separate supplement file.

## Try it without the data

The app also runs on invented matches, so it can be shown in public. See
[docs/hosting.md](docs/hosting.md).

## Run

API on http://localhost:8000 (docs at `/docs`):

```bash
.venv/bin/uvicorn tacticaleye_api.main:app --reload
```

Dashboard on http://localhost:3000:

```bash
npm --prefix dashboard run dev
```

Tests:

```bash
.venv/bin/pytest
```

## Data notes

See [docs/grid-access.md](docs/grid-access.md) for licence rules and
[docs/data-notes.md](docs/data-notes.md) for what the database can and cannot tell you.

## Layout

| Path | Contents |
|---|---|
| `pipeline/` | Feed parser, loader, DuckDB schema |
| `api/` | FastAPI service |
| `dashboard/` | Next.js app |
| `data/` | Local database (not committed) |
