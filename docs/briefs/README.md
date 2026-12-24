# Junie task briefs

Run in this order, one Junie task per brief.

| Brief | Why |
|---|---|
| [01 Public demo](01-public-demo.md) | A working demo link is required |
| [02 Opponent brief](02-opponent-brief.md) | One coach-friendly page, printable as the report |
| [03 Demo Operator profiles](03-demo-operator-profiles.md) | The category's headline view, in the demo |

## Before the first run
1. Redeem the All Products Pack code, then the AI Ultimate code.
2. In the JetBrains IDE or account settings, turn off data sharing and training use.
   The data licence requires this.
3. Check that `.aiignore` is picked up.

## Evidence for judges
Keep `.junie/` in the repository. After each task, add a line below: date, tool, what it did,
what was changed by hand. The tooling explanation is written from this log, so record only
what happened.

## Log
- 2026-12-24, Junie CLI 26.9.7: implemented brief 01 (snapshot exporter, static build mode,
  dashboard changes, three tests, handoff notes). It did not run the exporter on real data.
  Afterwards, with Claude Code: ran the export, dropped utility spots seen in only one round
  (with a test), moved Junie's handoff notes to `docs/public-demo.md`, restored the brief, and
  checked the static build in a browser.
- 2026-12-24, Junie CLI 26.9.7: implemented brief 03 (Operator profiles in the demo, two tests).
  Claude Code re-ran the export, checked the profiles for single events, checked the Operators
  view in a browser and updated `docs/data-notes.md`. No code changes were needed.

## Submission checklist (deadline 13 Jan 2027, 12:30 am IST)
- [ ] Demo link, free to use until 3 Feb 2027
- [ ] YouTube video, under 3 minutes, showing the tool working
- [ ] Methodology write-up
- [ ] Tooling explanation: which JetBrains tools, and what each did
- [ ] Optional: AI workflow story for the bonus prize
- [ ] Check Riot's developer policies (minimaps come from valorant-api.com)
