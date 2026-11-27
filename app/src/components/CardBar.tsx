import { Disc3, FolderOpen, HardDrive, RefreshCw, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { useStore } from "../lib/store";
import { FolderPickerDialog } from "./FolderPickerDialog";
import { FormatCardDialog } from "./FormatCardDialog";
import { Button, Glass, Tip } from "./ui";
import clsx from "clsx";

async function pickNativeFolder(): Promise<string | null> {
  if ("__TAURI_INTERNALS__" in window) {
    const { open } = await import("@tauri-apps/plugin-dialog");
    const chosen = await open({ directory: true, multiple: false, title: "Select the SD card" });
    return typeof chosen === "string" ? chosen : null;
  }
  return null;
}

export function CardBar() {
  const { card, cards, info, infoError, setCard, refreshCards } = useStore();
  const [pickerOpen, setPickerOpen] = useState(false);
  const [formatOpen, setFormatOpen] = useState(false);

  useEffect(() => {
    void refreshCards();
    const timer = setInterval(() => void refreshCards(), 5000);
    return () => clearInterval(timer);
  }, [refreshCards]);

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
    <Glass className="flex flex-col gap-3 px-5 py-4">
      <div className="flex items-center gap-3">
        <HardDrive className="size-[18px] shrink-0 text-muted" />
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
        <Tip text="Re-read the card">
          <Button variant="subtle" aria-label="Refresh" onClick={() => { void useStore.getState().refreshInfo(); void refreshCards(); }}>
            <RefreshCw className="size-4" />
          </Button>
        </Tip>
      </div>
      {(cards.length > 0 || infoError || info?.read_only || (info && !info.supported)) && (
        <div className="flex flex-wrap items-center gap-2 pl-[30px]">
          {cards.map((c) => (
            <button
              key={c.path} onClick={() => void setCard(c.path)}
              className={clsx(
                "rounded-full border px-3 py-1 text-[12px] transition cursor-pointer",
                c.path === card ? "border-accent-hi/60 bg-accent/30 text-text" : "border-white/10 bg-white/[.05] text-muted hover:text-text hover:bg-white/10",
              )}
            >
              {c.path}<span className="ml-2 opacity-60">{c.file_system}{c.used_by_player ? " · player card" : ""}</span>
            </button>
          ))}
          {infoError && (
            <span className="flex items-center gap-1.5 text-[12px] text-bad"><TriangleAlert className="size-3.5" />{infoError}</span>
          )}
          {info && !info.supported && (
            <span className="flex items-center gap-1.5 text-[12px] text-warn"><TriangleAlert className="size-3.5" />Not FAT32/exFAT</span>
          )}
          {info?.read_only && (
            <span className="flex items-center gap-1.5 text-[12px] text-bad"><TriangleAlert className="size-3.5" />Read-only filesystem</span>
          )}
        </div>
      )}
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
    </Glass>
  );
}
