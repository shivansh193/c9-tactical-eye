import type { Choice, SelfScout } from "@/lib/api";

const percent = (value: number) => `${Math.round(value * 100)}%`;
const side = (value: string | null) =>
  value === "ATK" ? "Attack" : value === "DEF" ? "Defence" : "Both sides";
const ability = (value: string) =>
  value.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

function Habit({ choice }: { choice: Choice }) {
  return (
    <li className="rounded border border-line p-3 text-sm">
      <p className="flex items-baseline gap-2">
        <span className="font-semibold">{choice.title}</span>
        <span className="text-muted">{side(choice.side)}</span>
        <span className="ml-auto font-mono">
          {choice.percentile ?? "–"}
          <span className="text-muted">/100</span>
        </span>
      </p>
      <p className="text-xs text-muted">
        {choice.percentile === null
          ? "Too few teams on this map to rank."
          : `More concentrated than about ${choice.percentile}% of ${choice.teams} teams.`}{" "}
        {choice.trials} {choice.kind === "utility" ? "casting spots" : "rounds"}.
      </p>
      {choice.options.length > 0 && (
        <table className="mt-2 w-full text-left">
          <thead className="text-xs text-muted">
            <tr>
              <th className="font-normal">Option</th>
              <th className="font-normal">You</th>
              {choice.options[0].field_share !== null && (
                <th className="font-normal">Others</th>
              )}
              <th className="font-normal">Rounds won</th>
            </tr>
          </thead>
          <tbody>
            {choice.options.map((option) => (
              <tr key={option.name}>
                <td>{option.name}</td>
                <td className="font-mono">{percent(option.share)}</td>
                {option.field_share !== null && (
                  <td className="font-mono text-muted">{percent(option.field_share)}</td>
                )}
                <td className="font-mono">
                  {option.wins}/{option.hits}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </li>
  );
}

export default function SelfPanel({ report, heading }: { report: SelfScout; heading: string }) {
  return (
    <div className="mx-auto w-full max-w-5xl space-y-5 p-4">
      <header className="flex flex-wrap items-center gap-4">
        <p className="font-mono text-4xl text-accent">{report.score ?? "–"}</p>
        <div className="text-sm">
          <h2 className="font-semibold">Predictability: {heading}</h2>
          <p className="text-muted">
            0 to 100, higher is easier to read. {report.rounds} rounds on {report.maps} maps.
            {report.score === null && " Not enough to give a score."}
          </p>
          {report.maps < 5 && <p className="text-amber-400">⚠ Limited data</p>}
        </div>
      </header>

      <section aria-label="Recent changes">
        <h3 className="mb-2 font-semibold">Changed in the last 5 maps</h3>
        {report.changes.length === 0 ? (
          <p className="text-sm text-muted">
            No change large enough to tell apart from chance. This also needs 12 rounds before
            the last 5 maps.
          </p>
        ) : (
          <ul className="space-y-1 text-sm">
            {report.changes.map((c) => (
              <li key={`${c.side}-${c.title}`} className="rounded border border-amber-400/40 p-2">
                <span className="font-semibold">
                  {c.title} ({side(c.side)}): {c.option}
                </span>{" "}
                went from {c.before_hits} of {c.before_trials} rounds to {c.recent_hits} of{" "}
                {c.recent_trials}.
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-label="Habits">
        <h3 className="mb-2 font-semibold">Habits, most predictable first</h3>
        <ul className="grid gap-2 md:grid-cols-2">
          {report.choices.map((c) => (
            <Habit key={`${c.kind}-${c.side}`} choice={c} />
          ))}
        </ul>
        <p className="mt-2 text-xs text-muted">
          Win counts describe past rounds. They do not show that switching would win more.
        </p>
      </section>

      <section aria-label="Repeated utility">
        <h3 className="mb-2 font-semibold">Utility you cast from the same place</h3>
        {report.spots.length === 0 ? (
          <p className="text-sm text-muted">Nothing stands out from other teams.</p>
        ) : (
          <ul className="space-y-1 text-sm">
            {report.spots.map((s) => (
              <li key={`${s.side}-${s.agent}-${s.ability}`} className="rounded border border-line p-2">
                <p>
                  <span className="font-semibold">
                    {ability(s.agent)} {ability(s.ability)}
                  </span>{" "}
                  ({side(s.side)}): from {s.area} in {s.hits} of {s.trials} rounds
                  {s.field_share !== null && `; others do in ${percent(s.field_share)}`}.
                </p>
                {s.alternatives.length > 0 && (
                  <p className="text-xs text-muted">
                    Others also cast it from{" "}
                    {s.alternatives.map(([area, share]) => `${area} (${percent(share)})`).join(", ")}.
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
