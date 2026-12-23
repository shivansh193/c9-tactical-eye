import type { Tendency } from "@/lib/api";

const percent = (value: number) => `${Math.round(value * 100)}%`;
const side = (t: Tendency) => (t.side === "ATK" ? "Attack" : "Defence");
const CONFIDENCE = {
  high: "text-emerald-400",
  medium: "text-accent",
  limited: "text-amber-400",
};
const LABEL = { high: "High confidence", medium: "Medium confidence", limited: "⚠ Limited data" };

function evidence(t: Tendency) {
  const buys = Object.entries(t.by_buy)
    .map(([buy, [hits, trials]]) => `${buy} ${hits}/${trials}`)
    .join(", ");
  return `${t.hits} of ${t.trials} rounds; last 5 maps ${t.recent_hits}/${t.recent_trials}. By buy: ${buys}.`;
}

/** The brief as Markdown, for printing or pasting into notes. */
export function brief(heading: string, tendencies: Tendency[]) {
  const cards = tendencies.map(
    (t) =>
      `## ${side(t)}: ${t.title} (${percent(t.share)})\n\n` +
      `- **Counter:** ${t.counter}\n` +
      `- **Evidence:** ${evidence(t)}\n` +
      `- **Likely range:** ${percent(t.low)}–${percent(t.high)} · ${LABEL[t.confidence]}\n`,
  );
  return `# ${heading}\n\nCounters are general starting points; check them before use.\n\n${cards.join("\n")}`;
}

export default function AntiStratPanel(props: {
  tendencies: Tendency[];
  selected: number | null;
  onSelect: (index: number) => void;
  heading: string;
}) {
  const download = () => {
    const url = URL.createObjectURL(
      new Blob([brief(props.heading, props.tendencies)], { type: "text/markdown" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = `${props.heading.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.md`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-2">
      {props.tendencies.length > 0 && (
        <button
          type="button"
          onClick={download}
          className="w-full rounded border border-accent px-2 py-1.5 text-sm text-accent"
        >
          Export brief
        </button>
      )}
      <ol className="space-y-2">
        {props.tendencies.map((t, i) => (
          <li key={`${t.side}-${t.title}-${t.x}-${t.y}`}>
            <button
              type="button"
              aria-pressed={props.selected === i}
              onClick={() => props.onSelect(i)}
              className={`w-full rounded border p-2 text-left text-sm ${props.selected === i ? "border-accent bg-panel" : "border-line"} ${t.confidence === "limited" ? "opacity-60" : ""}`}
            >
              <span className="flex gap-2">
                <span className="font-mono text-muted">{i + 1}</span>
                <span className="font-semibold">{t.title}</span>
                <span className="ml-auto font-mono">{percent(t.share)}</span>
              </span>
              <span className="mt-1 block">{t.counter}</span>
              <span className="mt-1 block text-xs text-muted">
                {side(t)} · {t.hits} of {t.trials} rounds · likely {percent(t.low)}–
                {percent(t.high)}
              </span>
              <span className={`block text-xs ${CONFIDENCE[t.confidence]}`}>
                {LABEL[t.confidence]}
              </span>
              {props.selected === i && (
                <span className="mt-1 block text-xs text-muted">{evidence(t)}</span>
              )}
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}
