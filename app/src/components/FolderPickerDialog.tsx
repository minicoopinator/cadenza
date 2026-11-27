import * as Dialog from "@radix-ui/react-dialog";
import { ArrowUp, Folder, HardDrive, Home } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { core } from "../lib/core";
import type { DirEntry } from "../lib/types";
import { Button } from "./ui";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialPath?: string;
  onSelect: (path: string) => void;
}

export function FolderPickerDialog({ open, onOpenChange, initialPath, onSelect }: Props) {
  const [current, setCurrent] = useState("");
  const [parent, setParent] = useState<string | null>(null);
  const [dirs, setDirs] = useState<DirEntry[]>([]);
  const [loading, setLoading] = useState(false);

  const load = async (path?: string) => {
    setLoading(true);
    try {
      const r = await core.browseDirs(path);
      setCurrent(r.current);
      setParent(r.parent);
      setDirs(r.dirs);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) void load(initialPath || undefined);
  }, [open, initialPath]);

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm" />
        <Dialog.Content className="glass fixed left-1/2 top-1/2 z-50 flex max-h-[75vh] w-[520px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 flex-col p-6 shadow-2xl">
          <Dialog.Title className="text-[17px] font-semibold">Select SD card or folder</Dialog.Title>
          <div className="mt-3 flex items-center gap-2">
            <Button size="sm" variant="subtle" icon={<Home className="size-3.5" />} onClick={() => void load(undefined)}>
              Locations
            </Button>
            <Button size="sm" variant="subtle" icon={<ArrowUp className="size-3.5" />} disabled={!current} onClick={() => void load(parent ?? undefined)}>
              Up
            </Button>
            <div className="min-w-0 flex-1 truncate rounded-xl border border-white/10 bg-white/[.04] px-3 py-1.5 text-[12.5px] text-muted">
              {current || "Mounted drives & locations"}
            </div>
          </div>

          <div className="glass-inset scroll mt-3 min-h-[240px] flex-1 overflow-y-auto p-1.5">
            {loading ? (
              <div className="p-4 text-[13px] text-muted">Loading…</div>
            ) : dirs.length === 0 ? (
              <div className="p-4 text-[13px] text-muted">No subfolders here.</div>
            ) : (
              dirs.map((d) => (
                <button
                  key={d.path}
                  type="button"
                  onClick={() => void load(d.path)}
                  className="flex w-full cursor-pointer items-center gap-2.5 rounded-xl px-3 py-2 text-left text-[13.5px] transition hover:bg-white/[.08]"
                >
                  {!current ? <HardDrive className="size-4 shrink-0 text-accent-hi" /> : <Folder className="size-4 shrink-0 text-accent-hi/80" />}
                  <span className="min-w-0 flex-1 truncate">{d.name}</span>
                </button>
              ))
            )}
          </div>

          <div className="mt-4 flex justify-end gap-2.5">
            <Dialog.Close asChild>
              <Button>Cancel</Button>
            </Dialog.Close>
            <Button
              variant="primary"
              disabled={!current}
              onClick={() => {
                onSelect(current);
                onOpenChange(false);
              }}
            >
              Select this folder
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
