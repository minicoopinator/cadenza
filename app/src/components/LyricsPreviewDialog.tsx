import * as Dialog from "@radix-ui/react-dialog";
import { AudioLines, Loader2, Save } from "lucide-react";
import type { LrclibResult, Track } from "../lib/types";
import { Button } from "./ui";

export function LyricsPreviewDialog({ track, hit, loading, onClose, onSave }: {
  track: Track | null;
  hit: LrclibResult | null;
  loading: boolean;
  onClose: () => void;
  onSave: (text: string) => void;
}) {
  const text = hit?.synced || hit?.plain || "";
  return (
    <Dialog.Root open={Boolean(track)} onOpenChange={(open) => { if (!open) onClose(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/55 backdrop-blur-sm" />
        <Dialog.Content className="glass modal-panel fixed left-1/2 top-1/2 z-50 flex max-h-[80vh] w-[min(680px,92vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-3 p-6 focus:outline-none">
          <div className="flex items-start gap-3">
            <AudioLines className="mt-0.5 size-5 shrink-0 text-accent-hi" />
            <div className="min-w-0 flex-1">
              <Dialog.Title className="truncate text-[17px] font-semibold">{track?.title || track?.relative}</Dialog.Title>
              <Dialog.Description asChild>
                <div className="text-[12px] text-muted">{track?.artist} · LRCLIB match, preview only until saved</div>
              </Dialog.Description>
            </div>
          </div>
          {loading && (
            <div className="flex items-center gap-2 text-[12px] text-accent-hi">
              <Loader2 className="size-4 animate-spin" />Looking up lyrics…
            </div>
          )}
          {hit && (
            <>
              <div className="text-[11.5px] text-muted">
                {hit.found ? `Found ${hit.synced ? "synced" : "plain"} lyrics${hit.instrumental ? " (instrumental)" : ""}` : "No match"}
              </div>
              {text && (
                <pre className="scroll max-h-[46vh] overflow-y-auto rounded-xl border border-white/[.08] bg-black/25 p-3 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap">
                  {text}
                </pre>
              )}
            </>
          )}
          <div className="flex justify-end gap-2">
            <Button onClick={onClose}>Close</Button>
            <Button variant="primary" disabled={!text} icon={<Save className="size-4" />}
              onClick={() => text && onSave(text)}>
              Save to track
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
