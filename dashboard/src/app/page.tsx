import { Suspense } from "react";
import { connection } from "next/server";
import { getJson, type Team } from "@/lib/api";

const MODES = ["Scout", "Execute", "Predict", "Self", "Drift", "Report"];
const FILTERS = ["Player", "Agent", "Side", "Rounds", "Buy type", "Date range"];

const control = "rounded border border-line bg-panel px-3 py-1.5 text-sm disabled:text-muted";

function Picker({ label, options }: { label: string; options: { id: string; name: string }[] }) {
  return (
    <select aria-label={label} className={control} disabled={options.length === 0} defaultValue="">
      <option value="">{label}</option>
      {options.map((o) => (
        <option key={o.id} value={o.id}>
          {o.name}
        </option>
      ))}
    </select>
  );
}

async function Pickers() {
  await connection();
  const [teams, maps] = await Promise.all([
    getJson<Team[]>("/teams"),
    getJson<string[]>("/maps"),
  ]);
  return (
    <>
      <Picker label="Opponent" options={teams ?? []} />
      <Picker label="Map" options={(maps ?? []).map((m) => ({ id: m, name: m }))} />
      {teams === null && <span className="text-sm text-muted">No data: check the API and database</span>}
    </>
  );
}

export default function Home() {
  return (
    <div className="flex flex-1 flex-col">
      <header className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3">
        <h1 className="mr-auto font-semibold">
          <span className="text-accent">C9</span> TacticalEye
        </h1>
        <Suspense fallback={<span className="text-sm text-muted">Loading teams…</span>}>
          <Pickers />
        </Suspense>
      </header>
      <div className="flex flex-1 flex-col md:flex-row">
        <nav aria-label="Modes" className="border-line p-3 md:w-40 md:border-r">
          <ul className="flex gap-1 md:flex-col">
            {MODES.map((mode, i) => (
              <li
                key={mode}
                aria-current={i === 0 ? "page" : undefined}
                className={`rounded px-3 py-1.5 text-sm ${i === 0 ? "bg-panel text-accent" : "text-muted"}`}
              >
                {mode}
              </li>
            ))}
          </ul>
        </nav>
        <main className="flex flex-1 flex-col">
          <section aria-label="Map" className="flex min-h-96 flex-1 items-center justify-center text-muted">
            Select a team to begin
          </section>
          <section aria-label="Insights" className="min-h-40 border-t border-line p-4 text-sm text-muted">
            Stats and anti-strat cards will appear here.
          </section>
        </main>
      </div>
      <footer className="flex flex-wrap gap-2 border-t border-line p-3">
        {FILTERS.map((filter) => (
          <button key={filter} type="button" disabled className={control}>
            {filter}
          </button>
        ))}
        <span className="ml-auto self-center font-mono text-sm text-muted">Evidence: n≥12</span>
      </footer>
    </div>
  );
}
