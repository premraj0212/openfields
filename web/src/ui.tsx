import { Check, CircleAlert, CircleX, Clock, LoaderCircle } from "lucide-react";
import { type CSSProperties, type ReactNode } from "react";
import { type DocSummary, type Models } from "./api";
import { useLoad } from "./hooks";

/** One colour per field, kept in the order people first see them so neighbours differ. */
const COLOURS = ["#6db3ff", "#f6b04a", "#5fd3a2", "#c49bff", "#ff9180", "#4fd0d6", "#f58fc4", "#b8d056", "#ffd84d", "#a3b4ff", "#d9a27e", "#9fe3c4"];
export const colour = (i: number) => ({ "--field": COLOURS[i % COLOURS.length] }) as CSSProperties;

export const Problem = ({ children }: { children: ReactNode }) =>
  children ? (
    <p role="alert" className="my-3 flex gap-2 items-start rounded-md bg-check-soft px-3 py-2">
      <CircleAlert size={18} className="text-check shrink-0 mt-0.5" aria-hidden /><span className="min-w-0 break-words">{children}</span>
    </p>
  ) : null;

export const working = (d: DocSummary) => d.status === "queued" || d.status === "processing";

export function Status({ d }: { d: DocSummary }) {
  if (d.status === "queued") return <span className="pill bg-raised text-soft"><Clock size={14} aria-hidden />Waiting</span>;
  if (d.status === "processing") return <span className="pill bg-raised text-link"><LoaderCircle size={14} className="motion-safe:animate-spin" aria-hidden />Reading</span>;
  if (d.status === "failed") return <span className="pill bg-check-soft text-check"><CircleX size={14} aria-hidden />Failed</span>;
  if (d.status === "approved") return <span className="pill bg-done-soft text-done"><Check size={14} aria-hidden />Approved</span>;
  return d.flagged
    ? <span className="pill bg-check-soft text-check"><CircleAlert size={14} aria-hidden />{d.flagged} to check</span>
    : <span className="pill bg-raised text-ink">Ready to approve</span>;
}

/** Three highlighted lines on a page. */
export const Logo = () => (
  <span className="inline-flex items-center gap-2.5 font-semibold text-lg">
    <svg width="24" height="26" viewBox="0 0 24 26" aria-hidden>
      <rect x="1" y="1" width="22" height="24" rx="4" fill="#fff" />
      <rect x="5" y="6" width="14" height="3.4" rx="1" fill="#3b6ff2" /><rect x="5" y="11.3" width="9" height="3.4" rx="1" fill="#f6b04a" /><rect x="5" y="16.6" width="12" height="3.4" rx="1" fill="#2fb383" />
    </svg>OpenFields
  </span>
);

export function Page({ title, intro, actions, children }: { title: ReactNode; intro?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="px-4 py-6 sm:px-8 sm:py-8 max-w-7xl w-full min-w-0">
      <div className="flex flex-wrap items-start gap-x-6 gap-y-4 mb-6">
        <div className="mr-auto max-w-2xl"><h1 className="text-2xl">{title}</h1>{intro && <p className="text-soft mt-1">{intro}</p>}</div>
        {actions}
      </div>
      {children}
    </div>
  );
}

export function ModelPicker({ value, onChange, id }: { value: string; onChange: (v: string) => void; id: string }) {
  const { data } = useLoad<Models>("/models");
  const names = data?.models.map((m) => m.id) ?? [];
  const all = value && !names.includes(value) ? [value, ...names] : names;
  return (
    <>
      <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        {!value && <option value="">Choose a model</option>}
        {all.map((m) => <option key={m} value={m}>{m.replace(/^\w+\//, "")}{data && !names.includes(m) ? " (not installed)" : ""}</option>)}
      </select>
      {data?.problems.map((p) => <Problem key={p}>{p}. Start it, then reload this page.</Problem>)}
      {data && !names.length && !data.problems.length && <Problem>No models installed. Run: ollama pull qwen3.5:4b</Problem>}
    </>
  );
}
