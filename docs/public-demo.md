# Public demo handoff

The dashboard can be built as a static site backed by locally generated aggregate JSON. The
database, trained model, API and raw match-level detail stay local; do not deploy them.

## Generate the local snapshot

From the repository root, with the local database and trained model already available:

```sh
PYTHONPATH=api:pipeline .venv/bin/python -m tacticaleye_pipeline.export_demo
```

The exporter calls the existing API through FastAPI's `TestClient`, writes to
`dashboard/public/snapshot/`, and prints only the number of JSON files and their total size. It takes about six minutes.
That directory is ignored by Git. It must be empty before exporting; move aside an earlier local
snapshot before rerunning. The snapshot is limited to Cloud9, Cloud9 GC and teams with valid
VCT Americas rounds, with per-team map lists and team/map/side aggregates. Heatmap cells with
fewer than 2 events and all single-event IDs/timestamps are excluded. Operator profiles include
players with at least 12 rounds (omitting 1-kill timing bins and spots with fewer than 2 kills);
match-by-match Drift is disabled; Execute omits event paths/examples and Predict offers only
three documented precomputed scenarios.

## Build the static site

`NEXT_PUBLIC_SNAPSHOT` is read at build time. Build with the API stopped:

```sh
NEXT_PUBLIC_SNAPSHOT=1 npm --prefix dashboard run build
```

Next.js writes the static site to `dashboard/out/`, including the local snapshot assets. Preview
or host that directory with any static web server; do not run `next start` for this export. The
public UI explains which filters and views are omitted. No API URL or credentials are required.

## Before any deployment

Ask the organisers to confirm that publishing these aggregate results on a public page is allowed.
The project owner handles deployment. Never upload the database, trained model, API, raw data or
the generated snapshot directory to this repository or a service.
