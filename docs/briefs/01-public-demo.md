# Brief 01: public demo from aggregates

## Goal
A public URL where judges can use the dashboard without the data leaving this machine.

## Constraint
The data licence notes forbid uploading the data or derived datasets containing it, so do not
host the database, the model or the API with them. Export the answers instead.

## Task
1. Add `pipeline/tacticaleye_pipeline/export_demo.py`. It calls the existing API with
   FastAPI's test client and writes JSON to `dashboard/public/snapshot/`.
2. Scope it: Cloud9, Cloud9 GC and the VCT Americas teams; their maps; team-level and side
   filters. Predict uses a fixed grid of inputs. Report the file count and total size.
3. In the snapshot, drop heatmap cells with a count below 2 and include no ids or timestamps
   of single events.
4. When `NEXT_PUBLIC_SNAPSHOT=1`, `getJson` in `dashboard/src/lib/api.ts` reads those files.
   Hide or disable every control the snapshot cannot answer, and say why on screen.
5. Add a test for the path-to-file mapping and the cell threshold, on synthetic data.
6. Write deploy steps for a static build. Do not deploy: the owner does that.

## Done when
The build with the flag set works with the API stopped, every view loads for Cloud9, and
`git status` shows no snapshot files.

## Owner, before deploying
Ask the organisers to confirm that publishing these aggregates on a public page is allowed.
