import * as Dialog from "@radix-ui/react-dialog";
import clsx from "clsx";
import { Disc3, RefreshCw, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { core } from "../lib/core";
import type { BlockDevice } from "../lib/types";
import { Button, formatBytes } from "./ui";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onFormatted: (mountpoint: string) => void;
}

export function FormatCardDialog({ open, onOpenChange, onFormatted }: Props) {
  const [devices, setDevices] = useState<BlockDevice[]>([]);
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState("");
  const [fstype, setFstype] = useState<"fat32" | "exfat">("fat32");
  const [label, setLabel] = useState("DAPNEO");
  const [confirmed, setConfirmed] = useState(false);
  const [formatting, setFormatting] = useState(false);

  const refresh = async () => {
    setLoading(true);
    try {
      const list = await core.listBlockDevices();
      setDevices(list);
      if (list.length > 0 && !list.some((d) => d.path === selected)) {
        setSelected(list[0].path);
      }
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) {
      setConfirmed(false);
      void refresh();
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async () => {
    if (!selected) return;
    setFormatting(true);
    try {
      const res = await core.formatCard(selected, fstype, label);
      toast.success(`Formatted ${res.device} as ${res.fstype.toUpperCase()} (${res.label})`);
      onOpenChange(false);
      if (res.mountpoint) onFormatted(res.mountpoint);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setFormatting(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm" />
        <Dialog.Content className="glass fixed left-1/2 top-1/2 z-50 w-[480px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 p-6 shadow-2xl">
          <div className="flex items-center justify-between">
            <Dialog.Title className="flex items-center gap-2 text-[17px] font-semibold">
              <Disc3 className="size-5 text-accent-hi" />
              Format SD card
            </Dialog.Title>
            <Button size="sm" variant="subtle" icon={<RefreshCw className="size-3.5" />} onClick={() => void refresh()}>
              Refresh
            </Button>
          </div>
          <p className="mt-1.5 text-[13px] text-muted">
            Prepare a removable SD card with FAT32 or exFAT for the player.
          </p>

          <div className="mt-4 flex flex-col gap-2">
            {loading ? (
              <div className="text-[13px] text-muted">Scanning removable drives…</div>
            ) : devices.length === 0 ? (
              <div className="rounded-xl border border-white/10 bg-white/[.04] p-3 text-[13px] text-muted">
                No removable SD/USB partitions detected. Insert a card and click Refresh.
              </div>
            ) : (
              devices.map((d) => (
                <button
                  key={d.path}
                  type="button"
                  onClick={() => setSelected(d.path)}
                  className={clsx(
                    "flex cursor-pointer items-center justify-between rounded-xl border px-3.5 py-2.5 text-left transition",
                    selected === d.path
                      ? "border-accent-hi/60 bg-accent/25"
                      : "border-white/10 bg-white/[.04] hover:bg-white/[.08]",
                  )}
                >
                  <div className="min-w-0">
                    <div className="text-[13.5px] font-medium">
                      {d.path} {d.label ? `(${d.label})` : ""}
                    </div>
                    <div className="truncate text-[12px] text-muted">
                      {[d.model, d.fstype || "unformatted", d.mountpoint ?? "not mounted"].filter(Boolean).join(" · ")}
                    </div>
                  </div>
                  <span className="ml-3 shrink-0 text-[12.5px] tabular-nums text-muted">{formatBytes(d.size)}</span>
                </button>
              ))
            )}
          </div>

          <div className="mt-4 grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-[12px] text-muted">Filesystem</label>
              <div className="flex gap-1.5 rounded-xl bg-white/[.04] p-1">
                {(["fat32", "exfat"] as const).map((fs) => (
                  <button
                    key={fs}
                    type="button"
                    onClick={() => setFstype(fs)}
                    className={clsx(
                      "flex-1 cursor-pointer rounded-lg px-2 py-1.5 text-[12.5px] font-medium uppercase transition",
                      fstype === fs ? "bg-accent/35 text-text" : "text-muted hover:text-text",
                    )}
                  >
                    {fs}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <label className="mb-1 block text-[12px] text-muted">Volume label</label>
              <input
                className="input !py-1.5 text-[13px]"
                value={label}
                maxLength={fstype === "fat32" ? 11 : 15}
                onChange={(e) => setLabel(e.target.value)}
                placeholder="DAPNEO"
              />
            </div>
          </div>

          <div className="mt-4 rounded-xl border border-bad/30 bg-bad/10 p-3 text-[12.5px] text-text">
            <div className="flex items-center gap-2 font-semibold text-bad">
              <TriangleAlert className="size-4" />
              All existing data on {selected || "the selected drive"} will be permanently erased.
            </div>
            <label className="mt-2 flex cursor-pointer items-center gap-2 text-[12.5px] text-muted">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
                className="accent-accent-hi"
              />
              I understand and want to erase and format this SD card.
            </label>
          </div>

          <div className="mt-5 flex justify-end gap-2.5">
            <Dialog.Close asChild>
              <Button>Cancel</Button>
            </Dialog.Close>
            <Button
              variant="danger"
              loading={formatting}
              disabled={!selected || !confirmed || devices.length === 0}
              onClick={() => void run()}
            >
              Format SD card
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
