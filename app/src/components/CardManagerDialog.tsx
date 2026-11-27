import * as Dialog from "@radix-ui/react-dialog";
import clsx from "clsx";
import { Disc3, FolderOpen, HardDrive, RefreshCw, TriangleAlert, Unplug, Wrench, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { BlockDevice } from "../lib/types";
import { FolderPickerDialog } from "./FolderPickerDialog";
import { FormatCardDialog } from "./FormatCardDialog";
import { Button, formatBytes } from "./ui";

async function pickNativeFolder(): Promise<string | null> {
  if ("__TAURI_INTERNALS__" in window) {
    const { open } = await import("@tauri-apps/plugin-dialog");
    const chosen = await open({ directory: true, multiple: false, title: "Select the SD card" });
    return typeof chosen === "string" ? chosen : null;
  }
  return null;
}

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function CardManagerDialog({ open, onOpenChange }: Props) {
  const { card, cards, info, infoError, setCard, refreshCards, refreshInfo } = useStore();
  const [pickerOpen, setPickerOpen] = useState(false);
  const [formatOpen, setFormatOpen] = useState(false);
  const [devices, setDevices] = useState<BlockDevice[]>([]);
  const [busyOp, setBusyOp] = useState<"unmount" | "repair" | null>(null);

  const loadDevices = () => {
    void core.listBlockDevices().then(setDevices).catch(() => setDevices([]));
  };

  useEffect(() => {
    if (open) {
      void refreshCards();
      void refreshInfo();
      loadDevices();
    }
  }, [open, refreshCards, refreshInfo]);

  const matchedDevice = devices.find((d) => d.mountpoint && d.mountpoint === card) ?? (devices.length === 1 ? devices[0] : undefined);

  const handleUnmount = async () => {
    if (!matchedDevice) return;
    setBusyOp("unmount");
    try {
      await core.unmountCard(matchedDevice.path);
      toast.success(`Unmounted ${matchedDevice.path}`);
      if (matchedDevice.mountpoint === card) void setCard("");
      void refreshCards();
      loadDevices();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusyOp(null);
    }
  };

  const handleRepair = async () => {
    if (!matchedDevice) return;
    setBusyOp("repair");
    try {
      const r = await core.repairCard(matchedDevice.path);
      toast.success(`Repaired ${r.device} (${r.fstype.toUpperCase()})`, {
        description: r.mountpoint ? `Mounted at ${r.mountpoint}` : "Check complete.",
      });
      if (r.mountpoint) void setCard(r.mountpoint);
      void refreshCards();
      void refreshInfo();
      loadDevices();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusyOp(null);
    }
  };

  const openPicker = async () => {
    if ("__TAURI_INTERNALS__" in window) {
      try {
        const chosen = await pickNativeFolder();
        if (chosen) void setCard(chosen);
      } catch (e) {
        toast.error((e as Error).message);
      }
    } else {
      setPickerOpen(true);
    }
  };

  return (
    <>
      <Dialog.Root open={open} onOpenChange={onOpenChange}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm" />
          <Dialog.Content className="glass fixed left-1/2 top-1/2 z-50 w-[560px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 p-6 shadow-2xl">
            <div className="flex items-center justify-between">
              <Dialog.Title className="flex items-center gap-2 text-[17px] font-semibold">
                <HardDrive className="size-5 text-accent-hi" />
                SD card &amp; storage
              </Dialog.Title>
              <div className="flex items-center gap-1.5">
                <Button size="sm" variant="subtle" icon={<RefreshCw className="size-3.5" />} onClick={() => { void refreshInfo(); void refreshCards(); }}>
                  Refresh
                </Button>
                <Dialog.Close asChild>
                  <button aria-label="Close" className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-white/10 hover:text-text">
                    <X className="size-4" />
                  </button>
                </Dialog.Close>
              </div>
            </div>

            <div className="mt-4 flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => void openPicker()}
                className="input flex flex-1 cursor-pointer items-center justify-between text-left"
              >
                <span className={clsx("truncate", !card && "text-faint")}>
                  {card || "No SD card or folder selected — click Choose"}
                </span>
              </button>
              <Button icon={<FolderOpen className="size-4" />} onClick={() => void openPicker()}>
                Choose
              </Button>
              <Button icon={<Disc3 className="size-4" />} onClick={() => setFormatOpen(true)}>
                Format SD
              </Button>
            </div>

            {cards.length > 0 && (
              <div className="mt-4">
                <div className="mb-2 text-[11.5px] font-semibold uppercase tracking-wider text-faint">Detected drives</div>
                <div className="flex flex-wrap gap-2">
                  {cards.map((c) => (
                    <button
                      key={c.path}
                      type="button"
                      onClick={() => void setCard(c.path)}
                      className={clsx(
                        "cursor-pointer rounded-full border px-3 py-1 text-[12px] transition",
                        c.path === card
                          ? "border-accent-hi/60 bg-accent/30 text-text"
                          : "border-white/10 bg-white/[.05] text-muted hover:bg-white/10 hover:text-text",
                      )}
                    >
                      {c.path}
                      <span className="ml-2 opacity-60">
                        {c.file_system}{c.used_by_player ? " · player card" : ""}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {info && (
              <div className="mt-4 grid grid-cols-3 gap-2.5 rounded-2xl border border-white/10 bg-white/[.04] p-3.5 text-[12.5px]">
                <div>
                  <div className="text-faint">Total</div>
                  <div className="mt-0.5 font-semibold tabular-nums">{info.total_bytes ? formatBytes(info.total_bytes) : "—"}</div>
                </div>
                <div>
                  <div className="text-faint">Used</div>
                  <div className="mt-0.5 font-semibold tabular-nums">{info.used_bytes != null ? formatBytes(info.used_bytes) : "—"}</div>
                </div>
                <div>
                  <div className="text-faint">Remaining</div>
                  <div className="mt-0.5 font-semibold tabular-nums">{formatBytes(info.free_bytes)}</div>
                </div>
              </div>
            )}

            {(infoError || info?.read_only || (info && !info.supported)) && (
              <div className="mt-3 flex flex-col gap-1.5">
                {infoError && (
                  <span className="flex items-center gap-1.5 text-[12.5px] text-bad"><TriangleAlert className="size-3.5" />{infoError}</span>
                )}
                {info && !info.supported && (
                  <span className="flex items-center gap-1.5 text-[12.5px] text-warn"><TriangleAlert className="size-3.5" />Not FAT32/exFAT</span>
                )}
                {info?.read_only && (
                  <span className="flex items-center gap-1.5 text-[12.5px] text-bad"><TriangleAlert className="size-3.5" />Read-only filesystem</span>
                )}
              </div>
            )}

            <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {matchedDevice && (
                  <>
                    <Button
                      size="sm"
                      loading={busyOp === "unmount"}
                      disabled={busyOp !== null || !matchedDevice.mountpoint}
                      icon={<Unplug className="size-3.5" />}
                      onClick={() => void handleUnmount()}
                    >
                      Unmount
                    </Button>
                    <Button
                      size="sm"
                      loading={busyOp === "repair"}
                      disabled={busyOp !== null}
                      icon={<Wrench className="size-3.5" />}
                      onClick={() => void handleRepair()}
                    >
                      Repair FS
                    </Button>
                  </>
                )}
              </div>
              <Dialog.Close asChild>
                <Button variant="primary">Done</Button>
              </Dialog.Close>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      <FolderPickerDialog
        open={pickerOpen}
        onOpenChange={setPickerOpen}
        initialPath={card}
        onSelect={(path) => void setCard(path)}
      />
      <FormatCardDialog
        open={formatOpen}
        onOpenChange={setFormatOpen}
        onFormatted={(mountpoint) => {
          void refreshCards();
          void setCard(mountpoint);
        }}
      />
    </>
  );
}
