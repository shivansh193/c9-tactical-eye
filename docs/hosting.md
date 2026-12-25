# Public demo on invented matches

The hosted demo is the full app with a live API. Its teams, players and matches
are invented by `pipeline/tacticaleye_pipeline/sample.py`, from habits written by
hand. Nothing is measured from the licensed data, and the round model is trained
only on the invented matches. The numbers say nothing about real teams.

Visitors can play a new invented match or upload a match file. Each browser gets
its own copy of the data, so one visitor never changes what another sees.

## Run it locally

```bash
docker build -t tacticaleye-demo .
```

```bash
docker run --rm -p 8000:8000 tacticaleye-demo
```

Then open http://localhost:8000. It used about 130 MB of memory when idle.

## Host it

Any service that builds a Dockerfile and sets `PORT` should work. It has not been
deployed anywhere yet. Run a single instance: visitors' copies are kept on the
instance's disk and are lost when it restarts.

## Limits

| Setting | Value |
|---|---|
| Upload size | 3 MB compressed, 40 MB unpacked |
| Matches one visitor can add | 25 |
| Visitor copies kept | 40, oldest removed first |

## Keep licensed data out

Never set `TACTICALEYE_DB` to the real database on a public host. `.dockerignore`
is an allow-list, so data, databases, models and snapshots stay out of the image.
