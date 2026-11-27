import * as Dialog from "@radix-ui/react-dialog";
import { TriangleAlert } from "lucide-react";
import { useState } from "react";
import { APP_NAME, APP_TAGLINE, BrandLogo } from "./BrandLogo";
import { Button } from "./ui";

const STORAGE_KEY = "hideSplash";

export function SplashDialog() {
  const [open, setOpen] = useState(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) !== "1";
    } catch {
      return true;
    }
  });
  const [dontShow, setDontShow] = useState(false);

  const close = () => {
    try {
      if (dontShow) localStorage.setItem(STORAGE_KEY, "1");
    } catch {
      // storage unavailable
    }
    setOpen(false);
  };

  return (
    <Dialog.Root open={open} onOpenChange={(next) => { if (!next) close(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/70 backdrop-blur-md" />
        <Dialog.Content className="glass fixed left-1/2 top-1/2 z-50 w-[440px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 p-7 text-center shadow-2xl">
          <div className="flex flex-col items-center">
            <BrandLogo size={68} />
            <Dialog.Title className="mt-4 text-[24px] font-bold tracking-tight">{APP_NAME}</Dialog.Title>
            <p className="mt-1 text-[13.5px] text-muted">{APP_TAGLINE}</p>
          </div>

          <div className="mt-5 rounded-2xl border border-warn/35 bg-warn/10 p-4 text-left text-[13px] leading-relaxed">
            <div className="flex items-center gap-2 font-semibold text-warn">
              <TriangleAlert className="size-4 shrink-0" />
              Custom firmware required
            </div>
            <p className="mt-1.5 text-muted">
              This companion app builds library databases, cover art, and playlists specifically for custom DAP
              firmware. It will not work with stock player firmware.
            </p>
          </div>

          <div className="mt-6 flex items-center justify-between gap-4">
            <label className="flex cursor-pointer items-center gap-2 text-[12.5px] text-muted hover:text-text">
              <input
                type="checkbox"
                checked={dontShow}
                onChange={(e) => setDontShow(e.target.checked)}
                className="accent-accent-hi"
              />
              Do not show on startup
            </label>
            <Button variant="primary" size="lg" onClick={close}>
              Get started
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
