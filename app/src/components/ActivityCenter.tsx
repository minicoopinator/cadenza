import * as Dialog from "@radix-ui/react-dialog";
import clsx from "clsx";
import { Activity, CheckCircle2, Clock3, History, OctagonX, TriangleAlert, Undo2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { useStore, type ActivityEntry } from "../lib/store";
import { Button, Empty } from "./ui";

function StatusIcon({ status }: { status: ActivityEntry["status"] }) {
  if (status === "done") return <CheckCircle2 className="size-4 shrink-0 text-good" />;
  if (status === "error") return <TriangleAlert className="size-4 shrink-0 text-bad" />;
  if (status === "cancelled") return <OctagonX className="size-4 shrink-0 text-warn" />;
  return <Clock3 className="size-4 shrink-0 animate-pulse text-accent-hi" />;
}

export function ActivityCenter() {
  const { activityOpen, setActivityOpen, activity, history, refreshHistory,
    cancelActivity, undoOperation, refreshRoots, refreshStats } = useStore();
  const [tab, setTab] = useState<"activity" | "history">("activity");

  useEffect(() => {
    if (activityOpen) void refreshHistory();
  }, [activityOpen, refreshHistory]);

  const undo = async (id: string) => {
    try {
      const restored = await undoOperation(id);
      await Promise.all([refreshRoots(), refreshStats()]);
      toast.success(`Restored ${restored} file${restored === 1 ? "" : "s"}`);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  return (
    <Dialog.Root open={activityOpen} onOpenChange={setActivityOpen}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-[2px]" />
        <Dialog.Content className="glass fixed right-0 top-0 z-50 flex h-full w-[460px] max-w-[94vw] flex-col p-5 shadow-2xl">
          <div className="flex items-center justify-between">
            <Dialog.Title className="flex items-center gap-2 text-[17px] font-semibold">
              <Activity className="size-5 text-accent-hi" /> Activity center
            </Dialog.Title>
            <Dialog.Close asChild>
              <button aria-label="Close activity" className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-white/10 hover:text-text">
                <X className="size-4" />
              </button>
            </Dialog.Close>
          </div>

          <div className="sunken mt-4 flex gap-1 rounded-xl border p-1">
            {(["activity", "history"] as const).map((name) => (
              <button key={name} type="button" onClick={() => setTab(name)}
                className={clsx("flex-1 cursor-pointer rounded-lg px-3 py-1.5 text-[12.5px] font-medium capitalize transition",
                  tab === name ? "segment text-text" : "text-muted hover:text-text")}>
                {name}
              </button>
            ))}
          </div>

          <div className="scroll mt-3 min-h-0 flex-1 space-y-2.5 overflow-y-auto pr-1">
            {tab === "activity" ? (
              activity.length === 0 ? (
                <Empty icon={<Activity className="size-6" />} title="Nothing running"
                  hint="Scans, imports and bulk edits appear here with their progress and logs." />
              ) : activity.map((entry) => (
                <div key={entry.id} className="rounded-2xl border border-white/10 bg-white/[.04] p-3.5">
                  <div className="flex items-start gap-2.5">
                    <StatusIcon status={entry.status} />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-[13.5px] font-semibold">{entry.title}</div>
                      {entry.detail && <div className="mt-0.5 text-[12px] text-muted">{entry.detail}</div>}
                      {entry.root && <div className="mt-0.5 truncate text-[11px] text-faint">{entry.root}</div>}
                    </div>
                    {entry.status === "running" && entry.requestId !== undefined && (
                      <Button size="sm" variant="subtle" onClick={() => void cancelActivity(entry.id)}>Cancel</Button>
                    )}
                  </div>
                  {entry.logs.length > 0 && (
                    <pre className="sunken log-text scroll mt-2.5 max-h-32 overflow-auto rounded-xl border p-2.5 font-mono text-[11px] leading-relaxed">
                      {entry.logs.join("\n")}
                    </pre>
                  )}
                </div>
              ))
            ) : history.length === 0 ? (
              <Empty icon={<History className="size-6" />} title="No undo history"
                hint="Tag, cover, lyric and hygiene edits are backed up here." />
            ) : history.map((item) => (
              <div key={item.id} className="rounded-2xl border border-white/10 bg-white/[.04] p-3.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-[13px] font-semibold">{item.id.slice(0, 10)}…</div>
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
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
