import { ExternalLink, Heart, Music2, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Glass } from "../components/ui";
import { core } from "../lib/core";
import { openLink } from "../lib/open";

const LINKS = [
  { label: "Source and issues", url: "https://github.com/minicoopinator/cadenza" },
  { label: "Design brief and roadmap", url: "https://github.com/minicoopinator/cadenza/blob/main/docs/FORK_DESIGN_BRIEF.md" },
  { label: "License (GPL-3.0-or-later)", url: "https://www.gnu.org/licenses/gpl-3.0.html" },
];

export function AboutPage() {
  const [version, setVersion] = useState("");
  useEffect(() => {
    void core.ping().then((answer) => setVersion(answer.version)).catch(() => {});
  }, []);

  return (
    <Glass className="scroll h-full overflow-y-auto p-6">
      <div className="mx-auto flex max-w-[680px] flex-col gap-5">
        <div className="flex items-center gap-3">
          <div className="grid size-14 place-items-center rounded-2xl bg-gradient-to-br from-accent-hi to-accent text-white shadow-lg">
            <Music2 className="size-7" />
          </div>
          <div>
            <h1 className="text-[22px] font-bold tracking-tight">Cadenza</h1>
            <p className="text-[12px] text-muted">A local-first music tagger, catalog and playlist studio · v{version || "…"}</p>
          </div>
        </div>

        <p className="text-[13.5px] leading-relaxed text-muted">
          Cadenza keeps a persistent catalog of your music so adding a folder never means reading every file again.
          Edit tags and artwork safely, keep the tags you actually want, and build playlists from a library you can search instantly.
          Everything runs on your computer; no account or cloud service is required.
        </p>

        <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
          <h2 className="mb-2 flex items-center gap-2 text-[14px] font-semibold"><ShieldCheck className="size-4 text-good" />Your files stay yours</h2>
          <ul className="space-y-1.5 text-[12.5px] leading-relaxed text-muted">
            <li>Edits are written to a hidden temporary copy, verified, then swapped in; originals are backed up outside your music folders.</li>
            <li>Every batch can be undone from the activity center. Nothing is written by an AI helper without your review.</li>
            <li>Optional lookups (for example LRCLIB lyrics) are opt-in and send only the metadata needed for the lookup.</li>
            <li>No firmware files, device formats or removable-media assumptions are part of the core.</li>
          </ul>
        </section>

        <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
          <h2 className="mb-2 flex items-center gap-2 text-[14px] font-semibold"><Heart className="size-4 text-accent-hi" />Links</h2>
          <div className="flex flex-col gap-1">
            {LINKS.map((link) => (
              <button key={link.url} type="button" onClick={() => void openLink(link.url)}
                className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[12.5px] text-muted hover:bg-white/[.07] hover:text-text">
                <ExternalLink className="size-3.5 shrink-0" />{link.label}
              </button>
            ))}
          </div>
        </section>

        <p className="text-[11.5px] leading-relaxed text-faint">
          Cadenza is independent and open source under GPL-3.0-or-later. It grows out of DAPSync and is not affiliated with any audio hardware maker.
          Metadata from open sources is attributed in the interface where it is shown.
        </p>
      </div>
    </Glass>
  );
}
