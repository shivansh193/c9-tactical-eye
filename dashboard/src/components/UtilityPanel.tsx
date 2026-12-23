import type { Cluster } from "@/lib/api";
import { agentColor } from "@/lib/layers";

const percent = (value: number) => `${Math.round(value * 100)}%`;

export function when(seconds: number) {
  return seconds < 0 ? "during buy time" : `${Math.round(seconds)}s into the round`;
}

export default function UtilityPanel(props: {
  clusters: Cluster[];
  selected: number | null;
  onSelect: (index: number) => void;
}) {
  return (
    <ol className="space-y-1">
      {props.clusters.map((c, i) => (
        <li key={`${c.agent}-${c.ability}-${c.side}-${c.x}-${c.y}`}>
          <button
            type="button"
            aria-expanded={props.selected === i}
            onClick={() => props.onSelect(i)}
            className={`w-full rounded border px-2 py-1.5 text-left text-sm ${props.selected === i ? "border-accent bg-panel" : "border-line"}`}
          >
            <span className="flex items-center gap-2">
              <span className="font-mono text-muted">{i + 1}</span>
              <span
                className="size-2 rounded-full"
                style={{ background: `rgb(${agentColor(c.agent).join(",")})` }}
              />
              <span className="capitalize">
                {c.agent} {c.ability.replaceAll("-", " ")}
              </span>
              <span className="ml-auto font-mono">{percent(c.share)}</span>
            </span>
            <span className="block text-xs text-muted">
              {c.side === "ATK" ? "Attack" : "Defence"} · {c.rounds} of {c.agent_rounds} rounds
              {!c.enough_data && <span className="text-amber-400"> · ⚠ limited data</span>}
            </span>
            {props.selected === i && (
              <span className="mt-1 block space-y-0.5 text-xs">
                <span className="block">
                  Likely range: {percent(c.low)}–{percent(c.high)} of rounds
                </span>
                <span className="block">
                  Usually cast {when(c.median_seconds)} ({c.casts} casts)
                </span>
                <span className="block">
                  By buy:{" "}
                  {Object.entries(c.by_buy)
                    .map(([buy, rounds]) => `${buy} ${rounds}`)
                    .join(", ")}
                </span>
              </span>
            )}
          </button>
        </li>
      ))}
    </ol>
  );
}
