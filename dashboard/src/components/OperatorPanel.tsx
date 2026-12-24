import { SNAPSHOT_MODE, type Operator, type Profile } from "@/lib/api";

const percent = (value: number) => `${Math.round(value * 100)}%`;
const THREAT = { High: "text-red-400", Medium: "text-amber-400", Low: "text-muted" };

function Radar({ scores }: { scores: NonNullable<Profile["scores"]> }) {
  const axes: [string, number | null][] = [
    ["Early kills", scores.timing],
    ["Varied spots", scores.diversity],
    ["Moves", scores.repositioning],
    ["First kills", scores.first_kill],
  ];
  const point = (i: number, value: number) => {
    const angle = (i / axes.length) * 2 * Math.PI - Math.PI / 2;
    return [100 + Math.cos(angle) * value * 0.6, 80 + Math.sin(angle) * value * 0.6];
  };
  const shape = (value: (i: number) => number) =>
    axes.map((_, i) => point(i, value(i)).join(",")).join(" ");
  return (
    <svg viewBox="-25 0 250 165" role="img" aria-label="Style chart" className="w-full">
      {[50, 100].map((ring) => (
        <polygon key={ring} points={shape(() => ring)} fill="none" stroke="#30363d" />
      ))}
      <polygon
        points={shape((i) => axes[i][1] ?? 0)}
        fill="#00aeef44"
        stroke="#00aeef"
      />
      {axes.map(([name, value], i) => {
        const [x, y] = point(i, 122);
        return (
          <text key={name} x={x} y={y} textAnchor="middle" fontSize="9" fill="#8b949e">
            {name} {value === null ? "n/a" : Math.round(value)}
          </text>
        );
      })}
    </svg>
  );
}

function ProfileCard({ profile }: { profile: Profile }) {
  const busiest = Math.max(1, ...profile.timing_histogram);
  return (
    <div className="space-y-3 rounded border border-accent bg-panel p-3 text-sm">
      <p>
        <span className="font-semibold">{profile.name}</span>
        {profile.aggression !== null && (
          <span>
            {" "}
            · <span className="font-mono text-accent">{profile.aggression}</span>/100 aggression ·{" "}
            {profile.style}
          </span>
        )}
      </p>
      {profile.scores ? (
        <Radar scores={profile.scores} />
      ) : (
        <p className="text-amber-400">⚠ Fewer than 12 Operator rounds: not scored.</p>
      )}
      <p>
        First kill in <span className="font-mono">{percent(profile.first_kill_rate)}</span> of{" "}
        {profile.rounds} Operator rounds (likely {percent(profile.first_kill_low)}–
        {percent(profile.first_kill_high)})
        {profile.median_kill_seconds !== null &&
          `. Typical first Operator kill at ${Math.round(profile.median_kill_seconds)}s.`}
      </p>
      <div>
        <p className="text-muted">When the kills happen (10s steps)</p>
        {SNAPSHOT_MODE && (
          <p className="text-xs text-muted">Bins with one kill are hidden.</p>
        )}
        <div className="flex h-12 items-end gap-0.5">
          {profile.timing_histogram.map((kills, i) => (
            <div
              key={i}
              title={`${i * 10}${i === 10 ? "s+" : `–${i * 10 + 10}s`}: ${kills} kills`}
              className="flex-1 bg-accent/70"
              style={{ height: `${(kills / busiest) * 100}%` }}
            />
          ))}
        </div>
      </div>
      <div>
        <p className="text-muted">Rounds on the Operator, by team buy</p>
        {Object.entries(profile.buy_rounds).map(([buy, [held, total]]) => (
          <p key={buy} className="flex justify-between">
            <span className="capitalize">{buy}</span>
            <span className="font-mono">
              {held}/{total}
            </span>
          </p>
        ))}
      </div>
      <div>
        <p className="text-muted">Kill spots (numbered on the map)</p>
        {profile.spots.length === 0 && <p>No spot with three or more kills.</p>}
        {profile.spots.map((s, i) => (
          <p key={i}>
            {i + 1}. {s.kills} of {profile.kills} kills, {s.first_kills} were first kills
          </p>
        ))}
      </div>
    </div>
  );
}

export default function OperatorPanel(props: {
  operators: Operator[];
  selected: string;
  onSelect: (playerId: string) => void;
  profile?: Profile;
  teamName: (id: string) => string;
}) {
  return (
    <div className="space-y-2">
      {props.profile && <ProfileCard profile={props.profile} />}
      <ol className="space-y-1">
        {props.operators.map((o) => (
          <li key={o.player_id}>
            <button
              type="button"
              aria-pressed={props.selected === o.player_id}
              onClick={() => props.onSelect(o.player_id)}
              className={`w-full rounded border px-2 py-1.5 text-left text-sm ${props.selected === o.player_id ? "border-accent" : "border-line"}`}
            >
              <span className="flex justify-between gap-2">
                <span>{o.name}</span>
                {o.threat ? (
                  <span className={THREAT[o.threat]}>{o.threat} threat</span>
                ) : (
                  <span className="text-amber-400">⚠ limited data</span>
                )}
              </span>
              <span className="block text-xs text-muted">
                {props.teamName(o.team_id)} · {o.rounds} rounds · {o.kills} kills
                {o.style && ` · ${o.style} (${o.aggression})`}
              </span>
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}
