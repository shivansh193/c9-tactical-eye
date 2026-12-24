import type { Execute, ExecuteLibrary, Step } from "@/lib/api";
import { SNAPSHOT_MODE } from "@/lib/api";

const percent = (value: number) => `${Math.round(value * 100)}%`;
const words = (id: string) => id.replaceAll("-", " ");

export function describe(step: Step) {
  const what =
    step.kind === "cast"
      ? words(step.ability ?? "ability")
      : step.kind === "kill"
        ? "gets a kill"
        : "dies";
  return `${Math.round(step.seconds)}s · ${step.player} (${step.agent ?? "?"}) ${what}, ${step.area}`;
}

function Detail({ execute }: { execute: Execute }) {
  return (
    <span className="mt-2 block space-y-2 text-xs">
      <span className="block">
        Planted in {execute.planted} of {execute.rounds}
        {execute.median_plant_seconds !== null &&
          `, typically at ${Math.round(execute.median_plant_seconds)}s`}
        . Buys:{" "}
        {Object.entries(execute.by_buy)
          .map(([buy, n]) => `${buy} ${n}`)
          .join(", ")}
        {execute.last_run && `. Last run ${execute.last_run}.`}
      </span>
      <span className="block">
        <span className="text-muted">Common utility: </span>
        {execute.utility
          .map(([agent, ability, n]) => `${agent} ${words(ability)} (${n})`)
          .join(", ") || "none"}
      </span>
      {execute.steps?.length ? (
        <span className="block">
          <span className="text-muted">Most typical round, numbered on the map:</span>
          {execute.steps.map((step, i) => (
            <span key={i} className="block">
              {i + 1}. {describe(step)}
            </span>
          ))}
        </span>
      ) : null}
      {execute.examples?.length ? (
        <span className="block">
          <span className="text-muted">Rounds to review:</span>
          {execute.examples.map((e) => (
            <span key={`${e.series_id}-${e.game_number}-${e.round_num}`} className="block">
              {e.date} · series {e.series_id}, map {e.game_number}, round {e.round_num} ·{" "}
              {e.won ? "won" : "lost"}
            </span>
          ))}
        </span>
      ) : null}
    </span>
  );
}

export default function ExecutePanel(props: {
  library?: ExecuteLibrary;
  selected: number;
  onSelect: (index: number) => void;
}) {
  const library = props.library;
  if (!library) return null;
  return (
    <div className="space-y-2">
      {SNAPSHOT_MODE && (
        <p className="text-xs text-muted">
          Public view shows only repeated team-pattern aggregates; individual event paths and
          example-round identifiers are omitted.
        </p>
      )}
      <p className="text-xs text-muted">
        {library.assigned} of {library.analysed} attack rounds fall into a repeated pattern. The
        rest were one-offs. Names are automatic.
      </p>
      <ol className="space-y-2">
        {library.executes.map((e, i) => (
          <li key={e.name}>
            <button
              type="button"
              aria-pressed={props.selected === i}
              onClick={() => props.onSelect(i)}
              className={`w-full rounded border p-2 text-left text-sm ${props.selected === i ? "border-accent bg-panel" : "border-line"}`}
            >
              <span className="flex gap-2">
                <span className="font-semibold">{e.name}</span>
                <span className="ml-auto font-mono">{percent(e.share)}</span>
              </span>
              <span className="block text-xs text-muted">
                {e.rounds} rounds · won {e.wins}
                {e.rounds < 12 && <span className="text-amber-400"> · ⚠ limited data</span>}
              </span>
              {props.selected === i && <Detail execute={e} />}
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}
