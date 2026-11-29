import { Database, ExternalLink, FolderOpen, Headphones, Moon, RotateCcw, Settings, Sun, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { BackupPanel } from "../components/BackupPanel";
import { McpPanel } from "../components/McpPanel";
import { ProviderSettingsPanel } from "../components/ProviderSettingsPanel";
import { Button, ConfirmDialog, Glass, Switch } from "../components/ui";
import { core } from "../lib/core";
import { useStore, type Settings as SettingsValues } from "../lib/store";
import type { AudioDevice } from "../lib/types";

export function SettingsPage() {
  const { theme, setTheme, vibrant, setVibrant, settings, setSettings, roots, refreshRoots, refreshStats, refreshHistory } = useStore();
  const [models, setModels] = useState<string[]>([]);
  const [database, setDatabase] = useState("");
  const [removeRoot, setRemoveRoot] = useState<number | null>(null);
  const [nativeAvailable, setNativeAvailable] = useState(false);
  const [devices, setDevices] = useState<AudioDevice[]>([{ id: "", label: "System default" }]);
  const patch = (values: Partial<SettingsValues>) => setSettings({ ...settings, ...values });

  useEffect(() => {
    void core.ping().then((answer) => setDatabase(answer.database)).catch(() => {});
    void core.playerStatus()
      .then((state) => setNativeAvailable(state.available))
      .catch(() => setNativeAvailable(false));
  }, []);

  const refreshDevices = useCallback(async (provider: SettingsValues["playback"]) => {
    const fallback: AudioDevice[] = [{ id: "", label: "System default" }];
    try {
      if (provider === "native") {
        const found = await core.playerDevices();
        const seen = new Set(["auto"]);
        setDevices([...fallback, ...found.devices.filter((device) => {
          if (!device.id || seen.has(device.id)) return false;
          seen.add(device.id);
          return true;
        })]);
      } else {
        const found = await core.browserAudioDevices();
        setDevices([...fallback, ...found.filter((device) => device.id !== "")]);
      }
    } catch {
      setDevices(fallback);
    }
  }, []);
  useEffect(() => { void refreshDevices(settings.playback); }, [settings.playback, refreshDevices]);

  const fetchModels = async () => {
    try {
      const answer = await core.imageModels(settings.imageBaseUrl, settings.imageApiKey);
      setModels(answer.models);
      toast.success(`${answer.models.length} model${answer.models.length === 1 ? "" : "s"} available`);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const toggleRoot = async (id: number, enabled: boolean) => {
    try {
      await core.rootSetEnabled(id, !enabled);
      await refreshRoots();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const deleteRoot = async () => {
    if (removeRoot === null) return;
    try {
      await core.rootRemove(removeRoot);
      toast.success("Library root removed from the catalog");
      await Promise.all([refreshRoots(), refreshStats(), refreshHistory()]);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setRemoveRoot(null);
    }
  };

  const undoLast = async () => {
    try {
      const answer = await core.undo();
      toast.success(`Restored ${answer.restored} file${answer.restored === 1 ? "" : "s"}`);
      await Promise.all([refreshRoots(), refreshStats(), refreshHistory()]);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  return (
    <Glass className="scroll h-full overflow-y-auto p-5">
      <div className="mx-auto flex max-w-[760px] flex-col gap-5">
        <div>
          <h1 className="flex items-center gap-2 text-[18px] font-semibold"><Settings className="size-5 text-accent-hi" />Settings</h1>
          <p className="text-[12px] text-muted">Appearance, library roots and optional local image generation</p>
        </div>

        <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
          <h2 className="mb-1 text-[14px] font-semibold">Appearance</h2>
          <Switch checked={theme === "light"} onChange={(light) => setTheme(light ? "light" : "dark")}
            title="Light theme" detail={theme === "light" ? "Using the light palette" : "Using the dark palette"} />
          <Switch checked={vibrant} onChange={setVibrant}
            title="Window effects" detail="Use Mica, acrylic or vibrancy when the operating system provides it" />
        </section>

        <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
          <h2 className="mb-1 flex items-center gap-2 text-[14px] font-semibold"><Headphones className="size-4 text-accent-hi" />Playback engine</h2>
          <p className="mb-2 text-[11.5px] text-muted">The browser provider works everywhere. mpv is an optional local satellite for formats the browser cannot decode; the catalog remains the source of truth for metadata and listening history.</p>
          <Switch checked={settings.playback === "native"} onChange={(enabled) => {
            if (enabled && !nativeAvailable) {
              toast.error("mpv is not installed. Set CADENZA_MPV to its executable and restart the core.");
              return;
            }
            patch({ playback: enabled ? "native" : "html" });
          }} title="Native mpv provider"
            detail={nativeAvailable ? "mpv found on this machine" : "mpv not found; HTML audio stays active"} />

          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="mb-0.5 block text-[11px] text-muted">ReplayGain</span>
              <select value={settings.replayGain}
                onChange={(event) => patch({ replayGain: event.target.value as SettingsValues["replayGain"] })}
                className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60">
                <option value="off">Off</option>
                <option value="track">Track gain</option>
                <option value="album">Album gain</option>
              </select>
              <span className="mt-0.5 block text-[10.5px] text-faint">Uses the file's existing tags. Nothing is written to your music.</span>
            </label>
            <label className="block">
              <span className="mb-0.5 block text-[11px] text-muted">Output device</span>
              <span className="flex gap-2">
                <select value={settings.outputDevice}
                  onChange={(event) => patch({ outputDevice: event.target.value })}
                  className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60">
                  {devices.map((device) => <option key={device.id || "default"} value={device.id}>{device.label}</option>)}
                  {settings.outputDevice && !devices.some((device) => device.id === settings.outputDevice) && (
                    <option value={settings.outputDevice}>{settings.outputDevice}</option>
                  )}
                </select>
                <Button size="sm" onClick={() => void refreshDevices(settings.playback)}>Refresh</Button>
              </span>
              <span className="mt-0.5 block text-[10.5px] text-faint">Applies to both providers where the platform allows it.</span>
            </label>
          </div>

          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="mb-0.5 flex justify-between text-[11px] text-muted">
                <span>Preamp</span><span className="tabular-nums">{settings.replayGainPreamp > 0 ? "+" : ""}{settings.replayGainPreamp} dB</span>
              </span>
              <input type="range" min={-12} max={12} step={0.5} value={settings.replayGainPreamp}
                aria-label="ReplayGain preamp"
                onChange={(event) => patch({ replayGainPreamp: Number(event.target.value) })}
                className="player-range w-full" />
            </label>
            <label className="block">
              <span className="mb-0.5 flex justify-between text-[11px] text-muted">
                <span>Fallback gain</span><span className="tabular-nums">{settings.replayGainFallback > 0 ? "+" : ""}{settings.replayGainFallback} dB</span>
              </span>
              <input type="range" min={-12} max={12} step={0.5} value={settings.replayGainFallback}
                aria-label="ReplayGain fallback"
                onChange={(event) => patch({ replayGainFallback: Number(event.target.value) })}
                className="player-range w-full" />
            </label>
          </div>

          <div className="mt-2 grid gap-1 sm:grid-cols-2">
            <Switch checked={settings.gapless} onChange={(gapless) => patch({ gapless })}
              title="Gapless handoff" detail="Prepare the next track while the current one finishes" />
            <Switch checked={settings.replayGainClip} onChange={(replayGainClip) => patch({ replayGainClip })}
              title="Prevent clipping" detail="Lower gain when the declared peak would exceed full scale" />
          </div>

          <label className="mt-2 block">
            <span className="mb-0.5 flex justify-between text-[11px] text-muted">
              <span>Crossfade</span>
              <span className="tabular-nums">{settings.crossfade ? `${settings.crossfade.toFixed(1)} s` : "Off"}</span>
            </span>
            <input type="range" min={0} max={12} step={0.5} value={settings.crossfade}
              aria-label="Crossfade seconds"
              onChange={(event) => patch({ crossfade: Number(event.target.value) })}
              className="player-range w-full" />
            <span className="mt-0.5 block text-[10.5px] text-faint">Overlap two decks; 0 uses the gapless handoff instead.</span>
          </label>

          <Switch checked={settings.mediaKeys} onChange={(mediaKeys) => patch({ mediaKeys })}
            title="Media keys" detail="Play, pause, skip and previous from keyboard or system controls" />
        </section>

        <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
          <h2 className="mb-1 flex items-center gap-2 text-[14px] font-semibold"><FolderOpen className="size-4 text-accent-hi" />Library roots</h2>
          <p className="mb-2 text-[11.5px] text-muted">Disabling a root excludes it from scans and searches; the catalog entries remain.</p>
          <div className="space-y-1.5">
            {roots.length ? roots.map((root) => (
              <div key={root.id} className="flex items-center gap-2 rounded-xl border border-white/[.08] bg-white/[.035] px-3 py-2">
                <Database className="size-4 shrink-0 text-muted" />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[12.5px]">{root.label || root.path}</div>
                  <div className="truncate text-[11px] text-faint">{root.path} · {root.tracks} track{root.tracks === 1 ? "" : "s"}</div>
                </div>
                <Button size="sm" onClick={() => void toggleRoot(root.id, Boolean(root.enabled))}>
                  {root.enabled ? "Disable" : "Enable"}
                </Button>
                <button type="button" aria-label={`Remove ${root.label || root.path}`} onClick={() => setRemoveRoot(root.id)}
                  className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-white/10 hover:text-bad"><Trash2 className="size-4" /></button>
              </div>
            )) : <div className="py-4 text-center text-[11.5px] text-faint">No library roots yet</div>}
          </div>
        </section>

        <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
          <h2 className="mb-1 text-[14px] font-semibold">Local image server</h2>
          <p className="mb-3 text-[11.5px] text-muted">Optional OpenAI-compatible endpoint (LM Studio, Ollama-style servers). Images are only saved after you review them.</p>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="block">
              <span className="mb-0.5 block text-[11px] text-muted">Base URL</span>
              <input value={settings.imageBaseUrl} onChange={(event) => setSettings({ ...settings, imageBaseUrl: event.target.value })}
                placeholder="http://127.0.0.1:1234/v1" className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60" />
            </label>
            <label className="block">
              <span className="mb-0.5 block text-[11px] text-muted">API key (optional)</span>
              <input type="password" value={settings.imageApiKey} onChange={(event) => setSettings({ ...settings, imageApiKey: event.target.value })}
                className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60" />
            </label>
            <label className="block">
              <span className="mb-0.5 block text-[11px] text-muted">Model</span>
              <input list="cadenza-models" value={settings.imageModel} onChange={(event) => setSettings({ ...settings, imageModel: event.target.value })}
                className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60" />
              <datalist id="cadenza-models">{models.map((model) => <option key={model} value={model} />)}</datalist>
            </label>
            <div className="flex items-end gap-2">
              <Button onClick={() => void fetchModels()} disabled={!settings.imageBaseUrl.trim()}>Fetch models</Button>
            </div>
            <label className="block sm:col-span-2">
              <span className="mb-0.5 block text-[11px] text-muted">Default prompt</span>
              <textarea value={settings.imagePrompt} onChange={(event) => setSettings({ ...settings, imagePrompt: event.target.value })}
                rows={2} className="w-full resize-none rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60" />
            </label>
          </div>
        </section>

        <ProviderSettingsPanel />
        <McpPanel />
        <BackupPanel />

        <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
          <h2 className="mb-2 text-[14px] font-semibold">Data and undo</h2>
          <div className="mb-3 flex items-center gap-2 rounded-xl border border-white/[.08] bg-white/[.035] px-3 py-2 text-[11.5px] text-muted">
            <Database className="size-4 shrink-0" />
            <span className="min-w-0 flex-1 truncate" title={database}>{database || "Catalog not loaded"}</span>
          </div>
          <Button icon={<RotateCcw className="size-4" />} onClick={() => void undoLast()}>Undo last edit</Button>
          <p className="mt-2 text-[11px] leading-relaxed text-faint">Operation backups live in the Cadenza data directory, outside your music folders; the panel above makes a portable catalog backup. The activity center lists every undoable batch.</p>
        </section>

        <p className="flex items-center gap-1.5 text-[11px] text-faint">
          <Sun className="size-3" /> Local-first · no account · no required AI service <Moon className="ml-2 size-3" />
          <a href="https://github.com/minicoopinator/cadenza" target="_blank" rel="noreferrer" className="ml-auto inline-flex items-center gap-1 hover:text-text">
            Repository <ExternalLink className="size-3" />
          </a>
        </p>
      </div>
      <ConfirmDialog open={removeRoot !== null} onOpenChange={(open) => { if (!open) setRemoveRoot(null); }}
        title="Remove library root?" body="The catalog entries for this folder will be removed. Your music files are not touched."
        confirm="Remove" danger onConfirm={() => void deleteRoot()} />
    </Glass>
  );
}
