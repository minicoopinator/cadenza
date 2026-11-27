import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { core, type CoverResizeOptions, type CoverSource } from "./core";
import type { CoverPreview } from "./types";

const IMAGE_EXT = /\.(jpe?g|png|webp|bmp|gif)$/i;
const inTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

/** Choosing / dropping a cover image and previewing exactly what the player will show. */
export function useCoverPicker(options: CoverResizeOptions = {}) {
  const [source, setSource] = useState<CoverSource | null>(null);
  const [preview, setPreview] = useState<CoverPreview | null>(null);
  const [hover, setHover] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (next: CoverSource, overrideOpts?: CoverResizeOptions) => {
    setBusy(true);
    try {
      setPreview(await core.coverPreview(next, overrideOpts ?? options));
      setSource(next);
    } catch (e) {
      toast.error((e as Error).message);
    } finally { setBusy(false); }
  }, [options]);

  const reload = useCallback(async (overrideOpts?: CoverResizeOptions) => {
    if (!source) return;
    await load(source, overrideOpts);
  }, [source, load]);

  const clear = useCallback(() => { setSource(null); setPreview(null); }, []);

  const pick = useCallback(async () => {
    if (inTauri()) {
      const { open } = await import("@tauri-apps/plugin-dialog");
      const chosen = await open({ multiple: false, title: "Choose cover art", filters: [{ name: "Images", extensions: ["jpg", "jpeg", "png", "webp", "bmp"] }] });
      if (typeof chosen === "string") await load({ image_path: chosen });
    } else {
      const input = document.createElement("input");
      input.type = "file"; input.accept = "image/*";
      input.onchange = async () => { const f = input.files?.[0]; if (f) await load({ image_b64: await readAsBase64(f) }); };
      input.click();
    }
  }, [load]);

  // Files dropped on the window: Tauri reports real paths; browsers give File objects.
  useEffect(() => {
    let unlisten: (() => void) | undefined;
    let cancelled = false;
    if (inTauri()) {
      void import("@tauri-apps/api/webview").then(async ({ getCurrentWebview }) => {
        const off = await getCurrentWebview().onDragDropEvent((event) => {
          const p = event.payload;
          if (p.type === "enter" || p.type === "over") setHover(true);
          else if (p.type === "leave") setHover(false);
          else if (p.type === "drop") {
            setHover(false);
            const image = p.paths.find((x) => IMAGE_EXT.test(x));
            if (image) void load({ image_path: image }); else if (p.paths.length) toast.error("That isn't an image file");
          }
        });
        if (cancelled) off(); else unlisten = off;
      });
    } else {
      const over = (e: DragEvent) => { e.preventDefault(); setHover(true); };
      const leave = () => setHover(false);
      const drop = async (e: DragEvent) => {
        e.preventDefault(); setHover(false);
        const f = e.dataTransfer?.files[0];
        if (f && f.type.startsWith("image/")) await load({ image_b64: await readAsBase64(f) });
      };
      window.addEventListener("dragover", over); window.addEventListener("dragleave", leave); window.addEventListener("drop", drop);
      unlisten = () => { window.removeEventListener("dragover", over); window.removeEventListener("dragleave", leave); window.removeEventListener("drop", drop); };
    }
    return () => { cancelled = true; unlisten?.(); };
  }, [load]);

  return { source, preview, hover, busy, pick, load, reload, clear };
}
