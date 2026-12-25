"use client";

import { useState } from "react";
import { writeReport, type Report } from "@/lib/api";

const button =
  "rounded border border-line bg-panel px-3 py-1.5 text-sm hover:border-accent disabled:text-muted";

/** A written scouting brief for one team on one map, printable to PDF. */
export default function ReportPanel(props: { map: string; team: string; teamName?: string }) {
  const [report, setReport] = useState<Report>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const write = async () => {
    setBusy(true);
    setError("");
    try {
      setReport(await writeReport(props.map, props.team));
    } catch (e) {
      setError(e instanceof Error ? e.message : "The report could not be written.");
    } finally {
      setBusy(false);
    }
  };

  if (!props.team) return <p className="p-4 text-sm text-muted">Select a team.</p>;
  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-4">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={button} disabled={busy} onClick={write}>
          {busy ? "Writing…" : `Write report: ${props.teamName} on ${props.map}`}
        </button>
        {report && (
          <button type="button" className={button} onClick={() => window.print()}>
            Save as PDF
          </button>
        )}
        <p role="status" className="text-sm text-red-400">{error}</p>
      </div>
      {report && (
        <article id="report" className="mt-4 max-w-2xl text-sm leading-relaxed">
          <h2 className="mb-2 text-lg font-semibold">
            {props.teamName} on {props.map}
          </h2>
          {report.text.split("\n").map((line, i) =>
            line.startsWith("#") ? (
              <h3 key={i} className="mt-3 font-semibold">{line.replace(/^#+\s*/, "")}</h3>
            ) : (
              <p key={i} className="min-h-2">{line.replaceAll("**", "")}</p>
            ),
          )}
          <p className="mt-4 text-xs text-muted">
            Written by an AI model ({report.model}) from this app&apos;s statistics. Check the numbers
            against the views before acting on them.
          </p>
        </article>
      )}
    </div>
  );
}
