import { ImagePlus, RotateCcw, Save, Search, WandSparkles } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { Button, Empty, Glass } from "../components/ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import { TAG_FIELDS, TAG_LABELS, type TagField, type TagRow } from "../lib/types";

const LABEL: Record<string, string> = TAG_LABELS;

export function TagsPage() {
  const { roots, refreshStats, startActivity, appendLog, finishActivity } = useStore();
  const [rootId, setRootId] = useState<number | null>(null);
  const [rows, setRows] = useState<TagRow[]>([]);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [draft, setDraft] = useState<Partial<Record<TagField, string>>>({});
  const [dirty, setDirty] = useState<Set<TagField>>(new Set());
  const [cover, setCover] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);

  const root = roots.find((item) => item.id === rootId) ?? roots[0] ?? null;

  useEffect(() => {
    if (!root) return;
    let alive = true;
    setLoading(true);
    core.tags(root.path).then((result) => {
      if (alive) { setRows(result); setLoading(false); }
    }).catch((error) => {
      if (alive) { toast.error((error as Error).message); setLoading(false); }
    });
    return () => { alive = false; };
  }, [root?.path, revision]);

  useEffect(() => {
    const first = rows.find((row) => selected.has(row.path));
    setDraft(first ? Object.fromEntries(TAG_FIELDS.map((field) => [field, first.tags[field] ?? ""])) : {});
    setDirty(new Set());
    setCover(null);
  }, [rows, selected]);

  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((row) => row.path.toLowerCase().includes(needle)
      || Object.values(row.tags).some((value) => value.toLowerCase().includes(needle)));
  }, [rows, filter]);

  const columns = useMemo<Column<TagRow>[]>(() => [
    { key: "title", header: "Title", width: "1.8fr", render: (row) => row.tags.title || row.path },
    { key: "artist", header: "Artist", width: "1.2fr", render: (row) => row.tags.artist },
    { key: "album", header: "Album", width: "1.3fr", render: (row) => row.tags.album },
    { key: "genre", header: "Genre", width: "1fr", render: (row) => row.tags.genre },
    { key: "year", header: "Year", width: "70px", render: (row) => row.tags.date },
  ], []);

  const apply = async () => {
    if (!root || selected.size === 0) return;
    const changes: Record<string, Record<string, string>> = {};
    if (dirty.size) {
      const fields = Object.fromEntries([...dirty].map((field) => [field, draft[field] ?? ""]));
      for (const path of selected) changes[path] = fields;
    } else if (cover) {
      for (const path of selected) changes[path] = {};
    }
    if (!Object.keys(changes).length) return;
    const id = startActivity({ title: "Applying tag edits", detail: `${selected.size} track(s)`, root: root.path });
    try {
      const result = await core.applyEdits(root.path, changes,
        cover ? { image_b64: cover } : null, Boolean(cover), false, {},
      );
      appendLog(id, `Changed ${result.changed.length}, skipped ${Object.keys(result.skipped).length}`);
      finishActivity(id, "done", result.operation);
      await refreshStats();
      setRevision((value) => value + 1);
      toast.success(`Updated ${result.changed.length} track(s)`);
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    }
  };

  const revert = useCallback(() => {
    const first = rows.find((row) => selected.has(row.path));
    setDraft(first ? Object.fromEntries(TAG_FIELDS.map((field) => [field, first.tags[field] ?? ""])) : {});
    setDirty(new Set());
    setCover(null);
  }, [rows, selected]);

  const pickCover = (file: File | undefined) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setCover(String(reader.result));
    reader.readAsDataURL(file);
  };

  if (!root) {
    return <Glass className="grid h-full place-items-center"><Empty icon={<WandSparkles className="size-6" />}
      title="Add a library folder first" hint="Scan a folder on the Library page, then come back to edit tags." /></Glass>;
  }

  return (
    <Glass className="flex h-full flex-col gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-[18px] font-semibold"><WandSparkles className="size-5 text-accent-hi" />Tag editor</h1>
          <p className="text-[12px] text-muted">Backed up and verified before every write</p>
        </div>
        <div className="ml-auto flex gap-2">
          <select value={root.id} onChange={(event) => setRootId(Number(event.target.value))} aria-label="Library root"
            className="cursor-pointer rounded-xl border border-white/10 bg-white/[.05] px-2.5 py-2 text-[12.5px]">
            {roots.map((item) => <option key={item.id} value={item.id}>{item.label || item.path}</option>)}
          </select>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter tracks…" aria-label="Filter tracks"
              className="w-[200px] rounded-xl border border-white/10 bg-white/[.05] py-2 pl-8 pr-3 text-[12.5px] outline-none placeholder:text-faint" />
          </div>
        </div>
      </div>

      <div className="flex min-h-0 flex-1 gap-3">
        <div className="flex min-w-0 flex-1 flex-col rounded-xl border border-white/[.08]">
          <VirtualTable rows={shown} columns={columns} rowId={(row) => row.path}
            selected={selected} onSelect={setSelected}
            empty={<Empty icon={<Search className="size-6" />} title="No tracks" hint={loading ? "Reading tags…" : "Scan your library first."} />} />
        </div>

        <div className="scroll flex w-[320px] shrink-0 flex-col gap-2 overflow-y-auto rounded-xl border border-white/[.08] bg-white/[.025] p-3">
          <div className="text-[13px] font-semibold">Edit {selected.size || "no"} track{selected.size === 1 ? "" : "s"}</div>
          {TAG_FIELDS.map((field) => (
            <label key={field} className="block">
              <span className="mb-0.5 block text-[11px] text-muted">{LABEL[field]}</span>
              <input value={draft[field] ?? ""} disabled={!selected.size}
                onChange={(event) => {
                  setDraft((value) => ({ ...value, [field]: event.target.value }));
                  setDirty((value) => new Set(value).add(field));
                }}
                className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60 disabled:opacity-40" />
            </label>
          ))}
          <label className="mt-1 block cursor-pointer rounded-lg border border-dashed border-white/15 px-2.5 py-2 text-center text-[12px] text-muted hover:border-accent-hi/60 hover:text-text">
            <ImagePlus className="mr-1 inline size-3.5" />{cover ? "Cover chosen" : "Choose cover image"}
            <input type="file" accept="image/*" className="hidden" onChange={(event) => pickCover(event.target.files?.[0])} />
          </label>
          {cover && <img src={cover} alt="Selected cover" className="h-24 w-full rounded-lg object-cover" />}
          <div className="mt-2 flex gap-2">
            <Button variant="primary" icon={<Save className="size-4" />} disabled={!selected.size || (!dirty.size && !cover)} onClick={() => void apply()}>Apply</Button>
            <Button icon={<RotateCcw className="size-4" />} onClick={revert}>Reset</Button>
          </div>
        </div>
      </div>
    </Glass>
  );
}
