// Open a web link in the user's default browser (Tauri) or a new tab (plain browser).
export async function openLink(url: string) {
  if ("__TAURI_INTERNALS__" in window) {
    const { open } = await import("@tauri-apps/plugin-shell");
    await open(url);
  } else {
    window.open(url, "_blank", "noopener,noreferrer");
  }
}
