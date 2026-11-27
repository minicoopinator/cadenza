import { ExternalLink, Cpu, ShoppingBag, Globe } from "lucide-react";
import { useEffect, useState } from "react";
import { APP_NAME, BrandLogo } from "../components/BrandLogo";
import { Glass } from "../components/ui";
import { core } from "../lib/core";
import { openLink } from "../lib/open";
import { useStore } from "../lib/store";

const APP_VERSION = "0.2.0";
const LINKS = {
  product: "https://fosiaudio.com/products/dap-neo-mp3-player",
  site: "https://fosiaudio.com",
  firmware: "https://github.com/danielNZ27/NeoPod-Fosi-DAP-Neo-Custom-Firmware",
};

/** Shows a user-supplied file from /brand/ if present, otherwise the fallback. */
function Brand({ names, alt, className, fallback }: { names: string[]; alt: string; className?: string; fallback: React.ReactNode }) {
  const [i, setI] = useState(0);
  if (i >= names.length) return <>{fallback}</>;
  return <img src={`/brand/${names[i]}`} alt={alt} className={className} onError={() => setI(i + 1)} draggable={false} />;
}

/** A generic click-wheel player drawn from scratch — not a depiction of any specific product. */
function GenericPlayer() {
  return (
    <svg viewBox="0 0 160 260" className="h-full max-h-[320px]" role="img" aria-label="Generic music player illustration">
      <defs>
        <linearGradient id="body" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#3a4156" /><stop offset="1" stopColor="#1c2030" /></linearGradient>
        <linearGradient id="screen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3d78d8" /><stop offset="1" stopColor="#1a2f66" /></linearGradient>
      </defs>
      <rect x="8" y="6" width="144" height="248" rx="24" fill="url(#body)" stroke="rgba(255,255,255,.18)" />
      <rect x="22" y="22" width="116" height="96" rx="8" fill="url(#screen)" />
      <rect x="32" y="34" width="44" height="44" rx="5" fill="rgba(255,255,255,.22)" />
      <rect x="84" y="38" width="46" height="6" rx="3" fill="rgba(255,255,255,.7)" />
      <rect x="84" y="52" width="34" height="5" rx="2.5" fill="rgba(255,255,255,.4)" />
      <rect x="32" y="96" width="98" height="4" rx="2" fill="rgba(255,255,255,.25)" />
      <rect x="32" y="96" width="38" height="4" rx="2" fill="rgba(255,255,255,.85)" />
      <circle cx="80" cy="186" r="56" fill="#111522" stroke="rgba(255,255,255,.14)" />
      <circle cx="80" cy="186" r="22" fill="#2a3045" stroke="rgba(255,255,255,.14)" />
    </svg>
  );
}

function LinkCard({ icon, title, detail, url }: { icon: React.ReactNode; title: string; detail: string; url: string }) {
  return (
    <button onClick={() => void openLink(url)} title={url}
      className="group flex w-full cursor-pointer items-center gap-3.5 rounded-2xl border border-white/[.09] bg-white/[.045] p-4 text-left transition hover:border-accent-hi/50 hover:bg-white/[.08]">
      <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent/20 text-accent-hi">{icon}</div>
      <div className="min-w-0 flex-1">
        <div className="text-[14px] font-semibold">{title}</div>
        <div className="truncate text-[12.5px] text-muted">{detail}</div>
      </div>
      <ExternalLink className="size-4 shrink-0 text-faint transition group-hover:text-text" />
    </button>
  );
}

export function AboutPage() {
  const [coreVersion, setCoreVersion] = useState<string | null>(null);
  const theme = useStore((s) => s.theme);
  useEffect(() => { core.ping().then((r) => setCoreVersion(r.version)).catch(() => {}); }, []);

  return (
    <div className="scroll h-full overflow-y-auto">
      <div className="flex min-h-full gap-4">
        <Glass className="flex min-w-0 flex-1 flex-col gap-6 p-7">
          <div>
            <div className="flex items-center gap-3">
              <BrandLogo size={44} />
              <div>
                <h1 className="text-[24px] font-semibold leading-tight">{APP_NAME}</h1>
                <div className="text-[12.5px] text-muted">App {APP_VERSION}{coreVersion ? ` · core ${coreVersion}` : ""}</div>
              </div>
            </div>
            <p className="mt-4 max-w-[60ch] text-[14px] leading-relaxed text-muted">
              Prepares an SD card for custom firmware on the Fosi Audio DAP Neo: it builds the
              player's library on your computer, and gives you tools for tags, covers, playlists, lyrics and card tidying.
            </p>
          </div>

          <section className="flex flex-col gap-2.5">
            <h2 className="text-[13px] font-semibold uppercase tracking-wider text-faint">Links</h2>
            <LinkCard icon={<ShoppingBag className="size-5" />} title="Fosi Audio DAP Neo — product page" detail="fosiaudio.com/products/dap-neo-mp3-player" url={LINKS.product} />
            <LinkCard icon={<Globe className="size-5" />} title="Fosi Audio" detail="fosiaudio.com" url={LINKS.site} />
            {LINKS.firmware ? (
              <LinkCard icon={<Cpu className="size-5" />} title="Custom firmware" detail={LINKS.firmware} url={LINKS.firmware} />
            ) : (
              <div className="flex w-full items-center gap-3.5 rounded-2xl border border-white/[.07] bg-white/[.03] p-4 text-left opacity-80">
                <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-white/10 text-muted"><Cpu className="size-5" /></div>
                <div className="min-w-0 flex-1">
                  <div className="text-[14px] font-semibold">Custom firmware repository</div>
                  <div className="truncate text-[12.5px] text-muted">Repository URL not configured yet</div>
                </div>
              </div>
            )}
          </section>

          <section className="flex flex-col gap-1.5 text-[12.5px] leading-relaxed text-muted">
            <h2 className="text-[13px] font-semibold uppercase tracking-wider text-faint">Notices</h2>
            <p>{APP_NAME} is an independent, community project. It is not made, endorsed or supported by Fosi Audio. “Fosi Audio” and “DAP Neo” are trademarks of their owners.</p>
            <p>This app requires compatible custom firmware on the player and is released under GPL-3.0-or-later.</p>
            <p>Custom firmware and card changes are at your own risk — keep a backup of anything you care about. Device warranty questions go to Fosi Audio.</p>
          </section>
        </Glass>

        <Glass className="flex w-[360px] shrink-0 flex-col items-center gap-5 p-7">
          <div className="flex h-14 items-center justify-center">
            <Brand names={["fosi-logo.svg", "fosi-logo.png"]} alt="Fosi Audio"
              className={`max-h-12 max-w-[220px] object-contain ${theme === "light" ? "brightness-0" : ""}`}
              fallback={<span className="text-[22px] font-semibold tracking-[.18em] text-text/90">FOSI AUDIO</span>} />
          </div>
          <div className="flex h-[320px] w-full items-center justify-center overflow-hidden rounded-2xl">
            <Brand names={["dap-neo.png", "dap-neo.jpg", "dap-neo.webp"]} alt="Fosi Audio DAP Neo" className="size-full object-cover"
              fallback={<GenericPlayer />} />
          </div>
          <div className="text-center">
            <div className="text-[15px] font-semibold">DAP Neo</div>
            <div className="mt-0.5 text-[12.5px] text-muted">Portable music player with a click wheel and microSD storage</div>
            <div className="mt-1 text-[11.5px] text-faint">Illustration is generic. Add your own photo in public/brand/.</div>
          </div>
          <button onClick={() => void openLink(LINKS.product)}
            className="w-full cursor-pointer rounded-xl bg-gradient-to-b from-accent-hi to-accent px-4 py-2.5 text-[13.5px] font-semibold text-white shadow-[0_8px_22px_-8px_rgba(34,96,208,.9)] transition hover:brightness-110">
            View on fosiaudio.com
          </button>
        </Glass>
      </div>
    </div>
  );
}
