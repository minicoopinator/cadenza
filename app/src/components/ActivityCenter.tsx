import * as Dialog from "@radix-ui/react-dialog";
import clsx from "clsx";
import { Activity, CheckCircle2, Clock3, History, OctagonX, TriangleAlert, Undo2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { useStore, type ActivityEntry } from "../lib/store";
import { Button, Empty } from "./ui";

const shortTime = (ms: number) =>
  new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

function operationTime(id: string): number {
  const parts = id.split("-");
  if (parts.length >= 2 && /^\d{19}$/.test(parts[1])) return Number(parts[1]) / 1_000_000;
  if (parts.length >= 4 && /^\d{8}$/.test(parts[0]) && /^\d{6}$/.test(parts[1])) {
    return new Date(`${parts[0]}T${parts[1].slice(0, 2)}:${parts[1].slice(2, 4)}:${parts[1].slice(4, 6)}`).getTime();
  }
  return 0;
}

function StatusIcon({ status }: { status: ActivityEntry["status"] }) {
  if (status === "done") return <CheckCircle2 className="size-4 shrink-0 text-good" />;
  if (status === "error") return <TriangleAlert className="size-4 shrink-0 text-bad" />;
  if (status === "cancelled") return <OctagonX className="size-4 shrink-0 text-warn" />;
  return <Clock3 className="size-4 shrink-0 animate-pulse text-accent-hi" />;
}

export function ActivityCenter() {
  const {
    activityOpen, setActivityOpen, activity, card, history, refreshHistory,
    cancelActivity, undoOperation, invalidate, loadTags,
  } = useStore();
  const [tab, setTab] = useState<"activity" | "history">("activity");
  const [localOnly, setLocalOnly] = useState(true);

  useEffect(() => {
    if (activityOpen) void refreshHistory();
  }, [activityOpen, refreshHistory]);

  const shownHistory = useMemo(() => {
    if (!localOnly || !card) return history;
    const wanted = card.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
    return history.filter((item) => item.root.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase() === wanted);
  }, [history, localOnly, card]);

  const undo = async (id: string) => {
    try {
      const restored = await undoOperation(id);
      toast.success(`Restored ${restored} file${restored === 1 ? "" : "s"}`);
      invalidate();
      await loadTags(true);
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  return (
    <Dialog.Root open={activityOpen} onOpenChange={setActivityOpen}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-[2px]" />
        <Dialog.Content className="glass fixed right-0 top-0 z-50 flex h-full w-[460px] max-w-[94vw] flex-col p-5 shadow-2xl">
          <div className="flex items-center justify-between">
            <Dialog.Title className="flex items-center gap-2 text-[17px] font-semibold">
              <Activity className="size-5 text-accent-hi" />
              Activity center
            </Dialog.Title>
            <Dialog.Close asChild>
              <button aria-label="Close activity" className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-white/10 hover:text-text">
                <X className="size-4" />
              </button>
            </Dialog.Close>
          </div>

          <div className="mt-4 flex gap-1 rounded-xl bg-black/25 p-1">
            {(["activity", "history"] as const).map((name) => (
              <button key={name} type="button" onClick={() => setTab(name)}
                className={clsx("flex-1 cursor-pointer rounded-lg px-3 py-1.5 text-[12.5px] font-medium capitalize transition",
                  tab === name ? "bg-white/10 text-text" : "text-muted hover:text-text")}>
                {name}
              </button>
            ))}
          </div>

          <div className="scroll mt-3 min-h-0 flex-1 space-y-2.5 overflow-y-auto pr-1">
            {tab === "activity" ? (
              activity.length === 0 ? (
                <Empty icon={<Activity className="size-6" />} title="Nothing running" hint="Builds, imports and bulk edits appear here with their progress and logs." />
              ) : activity.map((entry) => (
                <div key={entry.id} className="rounded-2xl border border-white/10 bg-white/[.04] p-3.5">
                  <div className="flex items-start gap-2.5">
                    <StatusIcon status={entry.status} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline justify-between gap-2">
                        <div className="truncate text-[13.5px] font-semibold">{entry.title}</div>
                        <div className="shrink-0 text-[11px] tabular-nums text-faint">{shortTime(entry.finished ?? entry.started)}</div>
                      </div>
                      {entry.detail && <div className="mt-0.5 text-[12px] text-muted">{entry.detail}</div>}
                      {entry.card && <div className="mt-0.5 truncate text-[11px] text-faint">{entry.card}</div>}
                    </div>
                    {entry.status === "running" && entry.requestId !== undefined && (
                      <Button size="sm" variant="subtle" onClick={() => void cancelActivity(entry.id)}>Cancel</Button>
                    )}
                  </div>
                  {entry.logs.length > 0 && (
                    <pre className="scroll mt-2.5 max-h-32 overflow-auto rounded-xl bg-black/25 p-2.5 font-mono text-[11px] leading-relaxed text-[#c9c9d1]">
                      {entry.logs.join("\n")}
                    </pre>
                  )}
                  {entry.operation && <div className="mt-2 text-[11px] text-faint">Undo ID: {entry.operation}</div>}
                </div>
              ))
            ) : (
              <>
                <label className="flex cursor-pointer items-center gap-2 px-1 text-[12px] text-muted">
                  <input type="checkbox" checked={localOnly} onChange={(e) => setLocalOnly(e.target.checked)} className="accent-accent-hi" />
                  Show edits for the selected card only
                </label>
                {shownHistory.length === 0 ? (
                  <Empty icon={<History className="size-6" />} title="No undo history" hint="Tag, cover, lyric and cleanup edits are backed up here." />
                ) : shownHistory.map((item) => (
                  <div key={item.id} className="rounded-2xl border border-white/10 bg-white/[.04] p-3.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-[13px] font-semibold">
                          {new Date(operationTime(item.id)).toLocaleString() || item.id}
                        </div>
                        <div className="mt-0.5 truncate text-[11.5px] text-faint">{item.root}</div>
                      </div>
                      <Button size="sm" icon={<Undo2 className="size-3.5" />} onClick={() => void undo(item.id)}>Undo</Button>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-muted">
                      <span>{item.files} file{item.files === 1 ? "" : "s"}</span>
                      {item.covers > 0 && <span>· {item.covers} cover{item.covers === 1 ? "" : "s"}</span>}
                      {item.created > 0 && <span>· {item.created} created</span>}
                    </div>
                  </div>
                ))}
              </>
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
