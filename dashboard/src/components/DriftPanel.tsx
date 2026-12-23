"use client";

import { useState } from "react";
import type { Drift } from "@/lib/api";

type Move = Drift["shifts"][number]["moves"][number];

const STALE_DAYS = 21;
const format = (move: Move, value: number) =>
  move.unit === "rate" ? `${Math.round(value * 100)}%` : `${Math.round(value)} s`;

function change(move: Move) {
  const delta = move.after - move.before;
  const size =
    move.unit === "rate"
      ? `${Math.round(Math.abs(delta) * 100)} points`
      : `${Math.round(Math.abs(delta))} s`;
  const word =
    move.unit === "rate" ? (delta > 0 ? "up" : "down") : delta > 0 ? "later" : "earlier";
  return `${size} ${word}`;
}

/** One dot per match, so the spread behind an average is visible. */
function Dots({ move }: { move: Move }) {
  const values = [...move.before_values, ...move.after_values];
  const top = move.unit === "rate" ? 1 : Math.max(...values);
  const split = move.before_values.length;
  const column = (from: number, to: number, colour: string) =>
    values.slice(from, to).map((value, i) => (
      <span key={from + i} className="relative h-full flex-1">
        <span
          className={`absolute left-1/2 size-1.5 -translate-x-1/2 rounded-full ${colour}`}
          style={{ bottom: `${(value / (top || 1)) * 85}%` }}
        />
      </span>
    ));
  return (
    <div className="mt-2 flex h-12" aria-hidden>
      {column(0, split, "bg-muted")}
      <span className="h-full w-px bg-line" />
      {column(split, values.length, "bg-accent")}
    </div>
  );
}

export default function DriftPanel({ report, heading }: { report: Drift; heading: string }) {
  const [picked, setPicked] = useState<number | null>(null);
  const shift = report.shifts.find((s) => s.index === picked) ?? report.shifts.at(-1);
  const starts = new Set(report.shifts.map((s) => s.index));

  return (
    <div className="mx-auto w-full max-w-5xl space-y-5 p-4">
      <header className="text-sm">
        <h2 className="text-lg font-semibold">Style drift: {heading}</h2>
        <p className="text-muted">
          {report.matches.length} matches
          {report.latest && `, latest on ${report.latest}`}. Maps do not change this view.
        </p>
        {report.days_since !== null && report.days_since > STALE_DAYS && (
          <p className="text-amber-400">
            ⚠ The latest match here is {report.days_since} days old. Their style may have changed
            since.
          </p>
        )}
      </header>

      {!report.enough ? (
        <p className="text-sm text-muted">Not enough matches to look for a change. It needs 13.</p>
      ) : (
        <section aria-label="Timeline">
          <ol className="flex items-end gap-0.5">
            {report.matches.map((match, i) => {
              const tip = `${match.date} vs ${match.opponent ?? "unknown"} (${match.maps.join(", ")})${
                match.joined.length ? `. In: ${match.joined.join(", ")}` : ""
              }${match.left.length ? `. Out: ${match.left.join(", ")}` : ""}`;
              return (
                <li key={match.series_id} className="flex min-w-0 flex-1 flex-col items-center gap-1">
                  {starts.has(i) ? (
                    <button
                      type="button"
                      aria-label={`Shift from ${match.date}`}
                      aria-pressed={shift?.index === i}
                      onClick={() => setPicked(i)}
                      className={`text-lg leading-none ${shift?.index === i ? "text-accent" : "text-muted"}`}
                    >
                      ▼
                    </button>
                  ) : null}
                  <span
                    title={tip}
                    className={`h-6 w-full rounded-sm ${shift && i >= shift.index && i < shift.index + 5 ? "bg-accent" : "bg-line"}`}
                  />
                  <span className="h-2 text-[8px] leading-none text-amber-400">
                    {match.joined.length ? "●" : ""}
                  </span>
                </li>
              );
            })}
          </ol>
          <p className="flex justify-between text-xs text-muted">
            <span>{report.matches[0]?.date}</span>
            <span>▼ shift · ● new player · hover a bar for the match</span>
            <span>{report.latest}</span>
          </p>
        </section>
      )}

      {report.enough && !shift && (
        <p className="text-sm text-muted">
          No point where 3 or more habits changed together by more than chance.
        </p>
      )}

      {shift && (
        <section aria-label="Shift" className="space-y-2">
          <h3 className="font-semibold">From {shift.date}</h3>
          <p className="text-sm text-muted">
            The next 5 matches against up to 15 before.
            {shift.joined.length > 0 && ` New players: ${shift.joined.join(", ")}.`}
            {shift.left.length > 0 && ` Gone: ${shift.left.join(", ")}.`}
            {shift.new_patches.length > 0 && ` Game patch ${shift.new_patches[0]} arrived.`}
            {" "}These happened at the same time; they are not shown to be the cause.
          </p>
          <ul className="grid gap-2 md:grid-cols-2">
            {shift.moves.map((move) => (
              <li key={move.habit} className="rounded border border-line p-3 text-sm">
                <p className="font-semibold">{move.habit}</p>
                <p>
                  <span className="font-mono">{format(move, move.before)}</span> →{" "}
                  <span className="font-mono text-accent">{format(move, move.after)}</span>
                  <span className="text-muted"> ({change(move)})</span>
                </p>
                <Dots move={move} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
