import * as Dialog from "@radix-ui/react-dialog";
import { ImagePlus, RefreshCw, Sparkles, Trash2, Upload, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { core, CoreError } from "../lib/core";
import { useStore } from "../lib/store";
import { Button } from "./ui";

const MAX_SIDE = 900;

function toDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Couldn't read that image."));
    reader.onload = () => {
      const image = new Image();
      image.onerror = () => reject(new Error("That file isn't a readable image."));
      image.onload = () => {
        const scale = Math.min(1, MAX_SIDE / Math.max(image.width, image.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(image.width * scale));
        canvas.height = Math.max(1, Math.round(image.height * scale));
        const context = canvas.getContext("2d");
        if (!context) { reject(new Error("Canvas isn't available.")); return; }
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL("image/jpeg", 0.86));
      };
      image.src = String(reader.result);
    };
    reader.readAsDataURL(file);
  });
}

export function PlaylistArtDialog({ open, onOpenChange, card, name, onChanged }: {
  open: boolean; onOpenChange: (open: boolean) => void; card: string; name: string;
  onChanged?: () => void;
}) {
  const { settings, updateSettings } = useStore();
  const [image, setImage] = useState<string | null>(null);
  const [key, setKey] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [loadingModels, setLoadingModels] = useState(false);
  const [status, setStatus] = useState("");

  useEffect(() => {
    if (!open || !card || !name.trim()) return;
    let live = true;
    core.playlistArtGet(card, name.trim())
      .then((result) => { if (live) { setImage(result.image); setKey(result.key); } })
      .catch((error) => { if (live) setStatus((error as Error).message); });
    return () => { live = false; };
  }, [open, card, name]);

  useEffect(() => {
    if (!open) return;
    const onPaste = (event: ClipboardEvent) => {
      const file = Array.from(event.clipboardData?.items ?? [])
        .find((item) => item.type.startsWith("image/"))?.getAsFile();
      if (!file) return;
      event.preventDefault();
      void toDataUrl(file).then((data) => { setImage(data); setStatus("Pasted image ready to save."); })
        .catch((error) => toast.error((error as Error).message));
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [open]);

  const pick = async (file?: File) => {
    if (!file) return;
    try {
      setImage(await toDataUrl(file));
      setStatus("Image ready to save.");
    } catch (error) { toast.error((error as Error).message); }
  };

  const fetchModels = async () => {
    setLoadingModels(true); setStatus("");
    try {
      const result = await core.imageModels(settings.imageBaseUrl, settings.imageApiKey);
      setModels(result.models);
      updateSettings({ imageModel: result.models.includes(settings.imageModel) ? settings.imageModel : (result.models[0] ?? "") });
      setStatus(result.models.length ? `${result.models.length} model(s) found.` : "No models returned.");
    } catch (error) { toast.error((error as Error).message); }
    finally { setLoadingModels(false); }
  };

  const generate = async () => {
    setBusy(true); setStatus("Generating…");
    try {
      const result = await core.imageGenerate({
        base_url: settings.imageBaseUrl, api_key: settings.imageApiKey,
        model: settings.imageModel, prompt: settings.imagePrompt,
      });
      setImage(result.image); setStatus("Generated image ready to save.");
    } catch (error) { setStatus(error instanceof CoreError ? error.message : (error as Error).message); }
    finally { setBusy(false); }
  };

  const save = async () => {
    if (!image) return;
    setBusy(true); setStatus("Saving…");
    try {
      const result = await core.playlistArtSet(card, name.trim(), image);
      setKey(result.key);
      toast.success("Playlist artwork saved", { description: "It will be written into covers.bin on the next Build." });
      onChanged?.();
      onOpenChange(false);
    } catch (error) { setStatus((error as Error).message); }
    finally { setBusy(false); }
  };

  const remove = async () => {
    setBusy(true);
    try {
      await core.playlistArtClear(card, name.trim());
      setImage(null);
      onChanged?.();
      toast.success("Playlist artwork removed");
    } catch (error) { setStatus((error as Error).message); }
    finally { setBusy(false); }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm" />
        <Dialog.Content className="glass modal-panel scroll fixed left-1/2 top-1/2 z-50 max-h-[88vh] w-[580px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 overflow-auto p-6 focus:outline-none">
          <div className="mb-4 flex items-start justify-between gap-3">
            <div>
              <Dialog.Title className="text-[17px] font-semibold">Artwork for “{name || "new playlist"}”</Dialog.Title>
              <Dialog.Description className="mt-1 text-[12px] text-muted">
                Paste an image (including one generated in Gemini), choose a file, or generate one locally.
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button aria-label="Close" className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-white/10 hover:text-text"><X className="size-4" /></button>
            </Dialog.Close>
          </div>

          <div className="flex gap-4">
            <div className="control grid size-32 shrink-0 place-items-center overflow-hidden rounded-2xl">
              {image ? <img src={image} alt="Playlist artwork preview" className="size-full object-cover" /> :
                <ImagePlus className="size-8 text-faint" />}
            </div>
            <div className="min-w-0 flex-1">
              <div
                className="control rounded-2xl border border-dashed p-3 text-center text-[12px] text-muted"
                onDragOver={(event) => event.preventDefault()}
                onDrop={(event) => { event.preventDefault(); void pick(event.dataTransfer.files[0]); }}
              >
                Drop an image here, or paste with Ctrl+V.
                <label className="mt-2 flex cursor-pointer items-center justify-center gap-1.5 text-accent-hi hover:underline">
                  <Upload className="size-3.5" /> Choose file
                  <input type="file" accept="image/*" className="hidden"
                    onChange={(event) => void pick(event.target.files?.[0])} />
                </label>
              </div>
              {key && <p className="mt-2 truncate font-mono text-[10.5px] text-faint">covers.bin key {key}</p>}
            </div>
          </div>

          <div className="sunken mt-4 rounded-2xl border p-3.5">
            <div className="mb-2 flex items-center gap-1.5 text-[13px] font-semibold">
              <Sparkles className="size-4 text-accent-hi" /> Local image model
            </div>
            <div className="grid grid-cols-[1fr_auto] gap-2">
              <label className="block text-[11.5px] text-muted">
                Server (LM Studio, etc.)
                <input className="input mt-1 !py-1.5 text-[12px]" value={settings.imageBaseUrl}
                  placeholder="http://127.0.0.1:1234/v1"
                  onChange={(event) => updateSettings({ imageBaseUrl: event.target.value })} />
              </label>
              <div className="flex items-end">
                <Button size="sm" loading={loadingModels} icon={<RefreshCw className="size-3.5" />}
                  onClick={() => void fetchModels()}>Models</Button>
              </div>
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <label className="block text-[11.5px] text-muted">
                API key (optional)
                <input type="password" className="input mt-1 !py-1.5 text-[12px]" value={settings.imageApiKey}
                  placeholder="not needed locally"
                  onChange={(event) => updateSettings({ imageApiKey: event.target.value })} />
              </label>
              <label className="block text-[11.5px] text-muted">
                Model
                <input className="input mt-1 !py-1.5 text-[12px]" list="local-image-models"
                  value={settings.imageModel} placeholder="fetch or type a model id"
                  onChange={(event) => updateSettings({ imageModel: event.target.value })} />
                <datalist id="local-image-models">
                  {models.map((model) => <option key={model} value={model} />)}
                </datalist>
              </label>
            </div>
            <label className="mt-2 block text-[11.5px] text-muted">
              Prompt
              <textarea className="input mt-1 !py-1.5 text-[12px]" rows={2} value={settings.imagePrompt}
                onChange={(event) => updateSettings({ imagePrompt: event.target.value })} />
            </label>
            <Button className="mt-2" size="sm" loading={busy} disabled={!settings.imageModel.trim()}
              icon={<Sparkles className="size-3.5" />} onClick={() => void generate()}>Generate</Button>
          </div>

          {status && <p className="mt-2 text-[11.5px] text-muted">{status}</p>}
          <p className="mt-2 text-[11px] text-faint">
            Artwork is stored on this computer and packed into covers.bin at Build time. Current firmware
            shows album art only; playlist art needs a firmware reader update.
          </p>
          <div className="mt-4 flex items-center gap-2 border-t border-white/[.08] pt-4">
            <Button variant="subtle" loading={busy} disabled={!image} icon={<Trash2 className="size-3.5" />}
              onClick={() => void remove()}>Remove</Button>
            <span className="ml-auto flex items-center gap-2">
              <Button onClick={() => onOpenChange(false)}>Cancel</Button>
              <Button variant="primary" loading={busy} disabled={!image || !name.trim()}
                onClick={() => void save()}>Save artwork</Button>
            </span>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
