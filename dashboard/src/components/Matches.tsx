"use client";

import { useRef, useState } from "react";
import { addMatch, resetMatches, sampleFileUrl, type Added, type Uploads } from "@/lib/api";

const button =
  "rounded border border-line bg-panel px-3 py-1.5 text-sm hover:border-accent disabled:text-muted";

/** Adds matches while the app runs. Every open view reloads afterwards. */
export default function Matches({ uploads, map }: { uploads: Uploads; map: string }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ text: string; failed?: boolean }>();
  const input = useRef<HTMLInputElement>(null);

  const run = async (work: () => Promise<string>) => {
    setBusy(true);
    setMessage({ text: "Working…" });
    try {
      setMessage({ text: await work() });
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "That did not work.", failed: true });
    } finally {
      setBusy(false);
    }
  };
  const describe = (added: Added) =>
    `Added ${added.teams.join(" v ")} on ${added.maps.join(", ")}: ${added.rounds} rounds, ${added.date}.`;

  return (
    <div className="relative ml-auto">
      <button type="button" className={button} aria-expanded={open} onClick={() => setOpen(!open)}>
        Add matches
      </button>
      {open && (
        <div className="absolute right-0 top-full z-20 mt-2 w-80 space-y-3 rounded border border-line bg-panel p-3 text-sm shadow-xl">
          <p className="text-muted">
            <span className="font-mono text-ink">{uploads.matches}</span> matches loaded
            {uploads.added > 0 && `, ${uploads.added} added by you`}.{" "}
            {uploads.mode === "sandbox" && "Your additions are visible only to you."}
          </p>
          {uploads.sample && (
            <div className="space-y-2">
              <button
                type="button"
                className={`${button} w-full`}
                disabled={busy}
                onClick={() => run(async () => describe(await addMatch(null, map)))}
              >
                Play a new invented match on {map}
              </button>
              <a className="block text-accent underline" href={sampleFileUrl(map)} download>
                Or download a match file to upload
              </a>
            </div>
          )}
          <input
            ref={input}
            type="file"
            accept=".zst,.jsonl"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = ""; // the same file can be chosen again
              if (!file) return;
              run(async () => {
                if (file.size > uploads.max_bytes) {
                  throw new Error(`File is larger than ${Math.floor(uploads.max_bytes / 1024 ** 2)} MB.`);
                }
                return describe(await addMatch(file, map));
              });
            }}
          />
          <button type="button" className={`${button} w-full`} disabled={busy} onClick={() => input.current?.click()}>
            Upload a match feed (.jsonl or .zst)
          </button>
          {uploads.mode === "sandbox" && uploads.added > 0 && (
            <button
              type="button"
              className={`${button} w-full`}
              disabled={busy}
              onClick={() => run(async () => (await resetMatches(), "Back to the starting data."))}
            >
              Reset my additions
            </button>
          )}
          <p role="status" className={message?.failed ? "text-red-400" : ""}>
            {message?.text}
          </p>
        </div>
      )}
    </div>
  );
}
