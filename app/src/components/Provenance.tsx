import { ExternalLink, ShieldCheck } from "lucide-react";
import { formatWhen } from "./LibraryCards";
import type { MetadataImage, MetadataSource } from "../lib/types";

/** Source chips with the licence, attribution and fetch time always visible on hover. */
export function SourceChips({ sources }: { sources: MetadataSource[] }) {
  if (!sources.length) {
    return <p className="text-[11px] text-faint">No external facts cached yet. Lookups are opt-in.</p>;
  }
  return (
    <div className="flex flex-wrap gap-1.5">
      {sources.map((source) => {
        const detail = [source.attribution, source.license,
          source.fetched_ns ? `Fetched ${formatWhen(source.fetched_ns)}` : "",
          source.url].filter(Boolean).join(" · ");
        return (
          <span key={`${source.source}:${source.url}`} title={detail}
            className="inline-flex items-center gap-1 rounded-full border border-white/10 bg-white/[.05] px-2 py-0.5 text-[10px] text-muted">
            <ShieldCheck className="size-3 shrink-0 text-accent-hi" />
            {source.url.startsWith("http") ? (
              <a href={source.url} target="_blank" rel="noreferrer"
                className="inline-flex items-center gap-1 hover:text-text">{source.source}<ExternalLink className="size-2.5" /></a>
            ) : source.source}
          </span>
        );
      })}
    </div>
  );
}

/** Full attribution block for profile pages, including every cached image credit. */
export function Attribution({ sources, images, fetched_ns, cached }: {
  sources: MetadataSource[];
  images: MetadataImage[];
  fetched_ns?: number;
  cached?: boolean;
}) {
  return (
    <section className="space-y-2 rounded-xl border border-white/[.08] bg-white/[.02] p-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[11px] font-semibold uppercase tracking-wide text-faint">Sources &amp; attribution</h3>
        <span className="text-[10px] text-faint">
          {cached ? `Cached ${formatWhen(fetched_ns)}` : "Local library only"}
        </span>
      </div>
      <SourceChips sources={sources} />
      {images.map((image, index) => (
        <div key={`${image.url}:${index}`} className="flex flex-wrap items-center gap-2 text-[10.5px] text-muted">
          <span className="font-medium text-text">Image {index + 1}</span>
          <span>{image.attribution || "Unknown contributor"}</span>
          {image.license && <span className="rounded bg-white/[.07] px-1.5 py-0.5">{image.license}</span>}
          {image.url.startsWith("http") && (
            <a href={image.url} target="_blank" rel="noreferrer"
              className="inline-flex items-center gap-1 text-accent-hi hover:underline">
              Source <ExternalLink className="size-2.5" />
            </a>
          )}
        </div>
      ))}
      <p className="text-[10px] leading-relaxed text-faint">
        External facts are cached locally, never copied into tags automatically, and remain available offline.
      </p>
    </section>
  );
}
