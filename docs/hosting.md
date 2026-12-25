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

Any service that builds a Dockerfile and sets `PORT` should work. Run a single
instance: visitors' copies are kept on the instance's disk and are lost when it
restarts. For AWS, use the stack below instead.

## AWS

`infra/` is a CDK stack: CloudFront in front of an HTTP API and one Lambda built
from `Dockerfile.lambda`, an S3 bucket for visitors' copies (deleted after 3
days) and a DynamoDB table that caches reports. A scheduled ping every five
minutes keeps one instance warm. A cold start still takes several seconds, and
the page retries while it waits.

```bash
cd infra
```

```bash
npm install
```

```bash
npx cdk deploy
```

It needs Docker, and a one-off `npx cdk bootstrap` per account. Remove
everything with `npx cdk destroy`. AWS bills for what the demo uses.

Deploy from an IAM role or user rather than the account's root sign-in.

## Scouting reports

The Report view asks a model on Amazon Bedrock to write up the findings for one
team and map, and prints to PDF. The stack uses Amazon Nova Pro; pick another
with `npx cdk deploy -c reportModel=<inference profile id>`. Claude models need
the account's Anthropic use-case form submitted in the Bedrock console first.

Reports are cached by their figures, and at most 200 new ones are written a day.
Generated text can misread a figure, so check it against the views.

On your own machine, set `TACTICALEYE_REPORT_MODEL` to turn reports on. That
sends the summary figures for the team to Bedrock. With licensed data, check the
licence and the provider's data terms first, and do not publish the result.

## Limits

| Setting | Value |
|---|---|
| Upload size | 3 MB compressed, 40 MB unpacked |
| Matches one visitor can add | 25 |
| Visitor copies kept | 40, oldest removed first |

## Keep licensed data out

Never set `TACTICALEYE_DB` to the real database on a public host. `.dockerignore`
is an allow-list, so data, databases, models and snapshots stay out of the image.
