import { Database, History, Palette, Settings2, ShieldCheck, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Button, ConfirmDialog, Glass, Switch } from "../components/ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";

export function SettingsPage() {
  const { card, theme, setTheme, settings, updateSettings, history, refreshHistory, undoOperation, invalidate, loadTags } = useStore();
  const [confirmClear, setConfirmClear] = useState(false);
  const [clearing, setClearing] = useState(false);

  const lastForCard = useMemo(() => {
    if (!card) return null;
    const wanted = card.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
    return history.find((item) => item.root.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase() === wanted) ?? null;
  }, [history, card]);

  const clearCache = async () => {
    setClearing(true);
    try {
      const result = await core.cacheClear();
      toast.success(`Cleared ${result.removed} cached build database${result.removed === 1 ? "" : "s"}`);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setClearing(false);
    }
  };

  const undo = async () => {
    if (!lastForCard) return;
    try {
      const restored = await undoOperation(lastForCard.id);
      toast.success(`Restored ${restored} file${restored === 1 ? "" : "s"}`);
      invalidate();
      await loadTags(true);
      await refreshHistory();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  return (
    <div className="scroll h-full space-y-4 overflow-y-auto pr-1">
      <Glass className="px-6 py-5">
        <h1 className="text-[24px] font-semibold leading-tight">Settings</h1>
        <p className="mt-1 text-muted">Preferences stay on this computer. Nothing here changes the player’s own files.</p>
      </Glass>

      <div className="grid grid-cols-2 gap-4">
        <Glass className="p-5">
          <div className="flex items-center gap-2 text-[15px] font-semibold"><Palette className="size-4 text-accent-hi" />Appearance</div>
          <p className="mt-1 text-[12.5px] text-muted">Choose the look that is easiest to read.</p>
          <div className="mt-4 flex gap-2">
            {(["dark", "light"] as const).map((value) => (
              <button key={value} type="button" onClick={() => setTheme(value)}
                className={`flex-1 cursor-pointer rounded-xl border px-3 py-2.5 text-[13px] font-medium capitalize transition ${theme === value ? "border-accent-hi/60 bg-accent/25 text-text" : "border-white/10 bg-white/[.04] text-muted hover:text-text"}`}>
                {value}
              </button>
            ))}
          </div>
        </Glass>

        <Glass className="p-5">
          <div className="flex items-center gap-2 text-[15px] font-semibold"><Settings2 className="size-4 text-accent-hi" />Build defaults</div>
          <p className="mt-1 text-[12.5px] text-muted">New builds start with these options. You can still change them per build.</p>
          <div className="mt-2 divide-y divide-white/[.07]">
            <Switch title="Fast rebuild" detail="Reuse results for unchanged files"
              checked={settings.fastBuild} onChange={(v) => updateSettings({ fastBuild: v })} />
            <label className="mt-3 block text-[12px] text-muted">
              Fingerprint scope
              <select value={settings.scope}
                onChange={(e) => updateSettings({ scope: Number(e.target.value) as 0 | 1 })}
                className="mt-1 w-full rounded-xl border border-white/[.10] bg-black/25 px-3 py-2 text-[12.5px] text-text">
                <option value={0}>Full card</option>
                <option value={1}>Audiobook folders only</option>
              </select>
            </label>
            <label className="mt-3 block text-[12px] text-muted">
              Firmware version override
              <input value={settings.firmwareVersion}
                onChange={(e) => updateSettings({ firmwareVersion: e.target.value })}
                placeholder="Keep the version on the card"
                className="mt-1 w-full rounded-xl border border-white/[.10] bg-black/25 px-3 py-2 text-[12.5px] text-text placeholder:text-faint" />
            </label>
          </div>
        </Glass>

        <Glass className="p-5">
          <div className="flex items-center gap-2 text-[15px] font-semibold"><Database className="size-4 text-accent-hi" />Local cache</div>
          <p className="mt-1 text-[12.5px] text-muted">Cached tags and cover renders make repeat builds much faster. Clearing is safe; the next build just takes longer.</p>
          <label className="mt-3 block text-[12px] text-muted">
            Activity log lines to keep
            <select value={settings.logLimit}
              onChange={(e) => updateSettings({ logLimit: Number(e.target.value) })}
              className="mt-1 w-full rounded-xl border border-white/[.10] bg-black/25 px-3 py-2 text-[12.5px] text-text">
              {[50, 100, 200, 500].map((n) => <option key={n} value={n}>{n} lines</option>)}
            </select>
          </label>
          <Button className="mt-4" variant="subtle" loading={clearing} icon={<Trash2 className="size-4" />} onClick={() => setConfirmClear(true)}>
            Clear build cache
          </Button>
        </Glass>

        <Glass className="p-5">
          <div className="flex items-center gap-2 text-[15px] font-semibold"><History className="size-4 text-accent-hi" />Undo</div>
          <p className="mt-1 text-[12.5px] text-muted">Edits are backed up outside the card. Undo always targets the exact operation, never “whatever was last” on another card.</p>
          {lastForCard ? (
            <>
              <div className="mt-3 truncate text-[12.5px] text-muted">{lastForCard.id}</div>
              <div className="text-[11.5px] text-faint">{lastForCard.files} file{lastForCard.files === 1 ? "" : "s"} · {lastForCard.covers} cover{lastForCard.covers === 1 ? "" : "s"}</div>
              <Button className="mt-3" variant="subtle" icon={<History className="size-4" />} onClick={() => void undo()} disabled={!card}>Undo last edit on this card</Button>
            </>
          ) : (
            <div className="mt-3 text-[12.5px] text-faint">No edits recorded for this card yet.</div>
          )}
        </Glass>
      </div>

      <Glass className="p-5">
        <div className="flex items-center gap-2 text-[15px] font-semibold"><ShieldCheck className="size-4 text-good" />Safety</div>
        <p className="mt-1 max-w-3xl text-[12.5px] leading-relaxed text-muted">
          DAPSync only writes <code>.echo/library.db</code>, <code>.echo/covers.bin</code>, <code>.echo/scan.bin</code> and an optional
          <code> .echo/chapters.bin</code>. The player’s bookmarks and overlays are never touched. Card formatting and filesystem repair were
          removed because they could not be made reliable across platforms. Use your operating system’s disk utility for that.
        </p>
      </Glass>

      <ConfirmDialog open={confirmClear} onOpenChange={setConfirmClear} confirm="Clear cache" danger
        title="Clear the local build cache?"
        body="Only cached tag and cover results on this computer are removed. Your music and card are untouched."
        onConfirm={() => void clearCache()} />
    </div>
  );
}
