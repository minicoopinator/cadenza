import * as Dialog from "@radix-ui/react-dialog";
import { ExternalLink, ImagePlus, Loader2 } from "lucide-react";
import type { AlbumMetadata, LibraryGroup } from "../lib/types";
import { Button } from "./ui";

const FACT_LABELS: Record<string, string> = {
  title: "Release", artist: "Artist", date: "Date", country: "Country", status: "Status",
  label: "Label", format: "Format", tracks: "Tracks", barcode: "Barcode", mbid: "MusicBrainz ID",
};

export function AlbumMetadataDialog({ group, metadata, loading, onClose, onApplyCover }: {
  group: LibraryGroup | null;
  metadata: AlbumMetadata | null;
  loading: boolean;
  onClose: () => void;
  onApplyCover: (dataUrl: string) => void;
}) {
  const cover = metadata?.images.find((image) => image.data_url);
  return (
    <Dialog.Root open={Boolean(group)} onOpenChange={(open) => { if (!open) onClose(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/55 backdrop-blur-sm" />
        <Dialog.Content className="glass modal-panel fixed left-1/2 top-1/2 z-50 flex max-h-[80vh] w-[min(720px,92vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-4 p-6 focus:outline-none">
          <div className="flex items-start gap-4">
            <div className="size-28 shrink-0 overflow-hidden rounded-xl border border-white/10 bg-white/[.05]">
              {cover ? <img src={cover.data_url} alt="" className="size-full object-cover" /> : (
                <div className="grid size-full place-items-center text-[11px] text-faint">No cover</div>
              )}
            </div>
            <div className="min-w-0 flex-1">
              <Dialog.Title className="text-[17px] font-semibold">{group?.name}</Dialog.Title>
              <Dialog.Description asChild>
                <div className="text-[12px] text-muted">{group?.artist} · cached metadata, never written to tags automatically</div>
              </Dialog.Description>
              {loading && (
                <div className="mt-3 flex items-center gap-2 text-[12px] text-accent-hi">
                  <Loader2 className="size-4 animate-spin" />Looking up release and cover art…
                </div>
              )}
            </div>
          </div>

          {metadata && (
            <>
              <div className="grid gap-2 sm:grid-cols-2">
                {Object.entries(metadata.facts)
                  .filter(([key, value]) => key !== "status" && value)
                  .map(([key, value]) => (
                    <div key={key} className="rounded-lg border border-white/[.08] bg-white/[.03] px-3 py-2">
                      <div className="text-[10.5px] uppercase tracking-wide text-faint">{FACT_LABELS[key] ?? key}</div>
                      <div className="truncate text-[12.5px]">{value}</div>
                    </div>
                  ))}
              </div>
              <div className="flex flex-wrap gap-2">
                {metadata.sources.map((source) => (
                  <a key={`${source.source}-${source.url}`} href={source.url} target="_blank" rel="noreferrer"
                    className="flex items-center gap-1.5 rounded-full border border-white/10 px-2.5 py-1 text-[11px] text-muted hover:text-text">
                    {source.source} · {source.license} <ExternalLink className="size-3" />
                  </a>
                ))}
              </div>
              {cover && (
                <div className="rounded-lg border border-white/[.08] bg-white/[.03] p-3 text-[11px] text-muted">
                  Cover: {cover.attribution} · {cover.license}
                </div>
              )}
            </>
          )}

          <div className="flex justify-end gap-2">
            <Button onClick={onClose}>Close</Button>
            <Button variant="primary" disabled={!cover} icon={<ImagePlus className="size-4" />}
              onClick={() => cover && onApplyCover(cover.data_url)}>
              Use cover on this album
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
