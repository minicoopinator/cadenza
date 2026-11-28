import * as RSwitch from "@radix-ui/react-switch";
import * as Dialog from "@radix-ui/react-dialog";
import * as Tooltip from "@radix-ui/react-tooltip";
import { motion } from "framer-motion";
import { LayoutGrid, List, Loader2 } from "lucide-react";
import clsx from "clsx";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { GridColumns, ViewMode } from "../lib/view";

export function Glass({ className, children, ...rest }: { className?: string; children: ReactNode } & React.HTMLAttributes<HTMLDivElement>) {
  return <div className={clsx("glass", className)} {...rest}>{children}</div>;
}

type Variant = "primary" | "ghost" | "danger" | "subtle";
interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  loading?: boolean;
  icon?: ReactNode;
  size?: "sm" | "md" | "lg";
}

export function Button({ variant = "ghost", loading, icon, size = "md", className, children, disabled, ...rest }: ButtonProps) {
  const base = "inline-flex items-center justify-center gap-2 font-medium rounded-xl select-none cursor-pointer transition " +
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-hi/60 disabled:cursor-not-allowed active:scale-[0.98]";
  const sizes = { sm: "px-3 py-1.5 text-[12px]", md: "px-4 py-2.5 text-[13px]", lg: "px-6 py-3.5 text-[14px]" }[size];
  const variants: Record<Variant, string> = {
    primary: "text-white bg-gradient-to-b from-accent-hi to-accent shadow-[0_8px_24px_-8px_rgba(34,96,208,.8),inset_0_1px_0_rgba(255,255,255,.28)] " +
      "hover:brightness-110 disabled:from-white/10 disabled:to-white/10 disabled:text-faint disabled:shadow-none",
    ghost: "bg-white/[.06] border border-white/[.11] hover:bg-white/[.12] disabled:text-faint disabled:hover:bg-white/[.06]",
    subtle: "text-muted hover:text-text hover:bg-white/[.08] disabled:text-faint",
    danger: "bg-bad/15 text-bad border border-bad/30 hover:bg-bad/25",
  };
  return (
    <button className={clsx(base, sizes, variants[variant], className)} disabled={disabled || loading} {...rest}>
      {loading ? <Loader2 className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
}

export function Switch({ checked, onChange, title, detail, disabled }: {
  checked: boolean; onChange: (v: boolean) => void; title: string; detail?: string; disabled?: boolean;
}) {
  return (
    <label className={clsx("flex items-center gap-4 py-2.5", disabled ? "opacity-50" : "cursor-pointer")}>
      <span className="flex-1 min-w-0">
        <span className="block text-[13.5px] font-semibold">{title}</span>
        {detail && <span className="block text-muted text-[12px] leading-snug">{detail}</span>}
      </span>
      <RSwitch.Root
        checked={checked} onCheckedChange={onChange} disabled={disabled}
        className="switch-track relative h-[26px] w-[46px] shrink-0 rounded-full transition-colors data-[state=checked]:bg-accent
                   focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-hi/60"
      >
        <RSwitch.Thumb asChild>
          <motion.span
            layout transition={{ type: "spring", stiffness: 600, damping: 34 }}
            className="block size-[20px] rounded-full bg-white shadow-md"
            style={{ marginLeft: checked ? 23 : 3 }}
          />
        </RSwitch.Thumb>
      </RSwitch.Root>
    </label>
  );
}

export function ViewToggle({ value, columns, onChange, onCycleColumns }: {
  value: ViewMode;
  columns: GridColumns;
  onChange: (mode: ViewMode) => void;
  onCycleColumns: () => void;
}) {
  const gridActive = value === "grid";
  return (
    <div className="flex gap-1 rounded-xl bg-white/[.04] p-1" role="group" aria-label="View mode">
      <button type="button" aria-label="List view" aria-pressed={!gridActive}
        onClick={() => onChange("list")}
        className={clsx("flex cursor-pointer items-center gap-1.5 rounded-lg px-2 py-1 text-[11.5px] transition",
          !gridActive ? "bg-accent/30 text-text" : "text-muted hover:text-text")}>
        <List className="size-3.5" />List
      </button>
      <button type="button" aria-label={`Grid view, ${columns} columns`}
        title={gridActive ? "Click to switch between 3 and 4 columns" : "Grid view"}
        aria-pressed={gridActive}
        onClick={() => gridActive ? onCycleColumns() : onChange("grid")}
        className={clsx("flex cursor-pointer items-center gap-1.5 rounded-lg px-2 py-1 text-[11.5px] transition",
          gridActive ? "bg-accent/30 text-text" : "text-muted hover:text-text")}>
        <LayoutGrid className="size-3.5" />Grid
        {gridActive && <span className="rounded bg-white/15 px-1 text-[10px] tabular-nums">{columns}</span>}
      </button>
    </div>
  );
}

export function Chip({ label, value, tone }: { label: string; value: ReactNode; tone?: "good" | "warn" | "bad" }) {
  const color = { good: "text-good", warn: "text-warn", bad: "text-bad" }[tone ?? "good"];
  return (
    <div className="flex min-w-0 items-baseline gap-1.5 rounded-lg border border-white/[.08] bg-white/[.04] px-2.5 py-1">
      <span className="shrink-0 text-[10px] uppercase tracking-wide text-faint">{label}</span>
      <span className={clsx("truncate text-[12.5px] font-semibold tabular-nums", tone ? color : "text-text")}>{value}</span>
    </div>
  );
}

export function Tip({ text, children }: { text: string; children: ReactNode }) {
  return (
    <Tooltip.Root delayDuration={350}>
      <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content sideOffset={8} className="tooltip-panel z-50 rounded-lg px-2.5 py-1.5 text-[12px] shadow-xl">
          {text}
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

export function ConfirmDialog({ open, onOpenChange, title, body, confirm, onConfirm, danger }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; body: ReactNode; confirm: string;
  onConfirm: () => void; danger?: boolean;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm" />
        <Dialog.Content className="glass modal-panel fixed left-1/2 top-1/2 z-50 w-[420px] -translate-x-1/2 -translate-y-1/2 p-6 focus:outline-none">
          <Dialog.Title className="text-[17px] font-semibold mb-2">{title}</Dialog.Title>
          <Dialog.Description asChild><div className="text-muted leading-relaxed mb-5">{body}</div></Dialog.Description>
          <div className="flex justify-end gap-2">
            <Button onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button variant={danger ? "danger" : "primary"} onClick={() => { onOpenChange(false); onConfirm(); }}>{confirm}</Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Empty({ icon, title, hint, action }: { icon: ReactNode; title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 text-center px-8 py-10">
      <div className="grid size-14 place-items-center rounded-2xl bg-white/[.06] border border-white/10 text-muted">{icon}</div>
      <div className="text-[15px] font-semibold">{title}</div>
      {hint && <div className="text-muted max-w-xs leading-relaxed">{hint}</div>}
      {action}
    </div>
  );
}

export const TooltipProvider = Tooltip.Provider;

export function formatBytes(n: number | null | undefined): string {
  if (n == null) return "—";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let v = n, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${i === 0 ? v : v.toFixed(1)} ${units[i]}`;
}

export function formatDuration(ms: number): string {
  const total = Math.round(ms / 1000);
  const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}
