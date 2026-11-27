import { useEffect, useState } from "react";
import { core } from "./core";

/** Fetch one cover per album once, keyed by the representative track path. */
export function useAlbumCovers(card: string, representatives: string[], enabled = true) {
  const [covers, setCovers] = useState<Record<string, string | null>>({});
  const signature = representatives.join("\u0000");

  useEffect(() => {
    if (!card || !enabled || !signature) { setCovers({}); return; }
    let alive = true;
    core.coversGrid(card, signature.split("\u0000"))
      .then((result) => { if (alive) setCovers(result); })
      .catch(() => { if (alive) setCovers({}); });
    return () => { alive = false; };
  }, [card, enabled, signature]);

  return covers;
}
