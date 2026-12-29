import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Doc, type DocSummary, type FieldDef, label, type Project, type Value } from "../api";
import { go, useAction, useLoad } from "../hooks";
import { Problem } from "../ui";

type Row = Record<string, string | number | boolean | null>;
const text = (v: unknown) => (v === null || v === undefined ? "" : String(v));

export function Review({ project, id }: { project: Project; id: string }) {
  const { data: doc, error, setData } = useLoad<Doc>(`/documents/${id}`, (d) => d.status === "queued" || d.status === "processing");
  const { data: all } = useLoad<DocSummary[]>(`/projects/${project.slug}/documents`);
  const [draft, setDraft] = useState<Record<string, Value>>({});
  const [active, setActive] = useState<string | null>(null);
  const act = useAction();
  const pages = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!doc?.data) return;
    setDraft(doc.data);
    setActive((a) => a ?? project.fields.find((f) => doc.fields[f.name]?.reasons.length)?.name ?? project.fields[0]?.name);
  }, [doc, project]);

  const changed = !!doc?.data && JSON.stringify(draft) !== JSON.stringify(doc.data);
  const others = all?.filter((d) => d.status === "review" && d.id !== id) ?? [];

  const save = (approve: boolean) => act.run(async () => {
    const updated = await api<Doc>(`/documents/${id}`, "PUT", { data: draft, approve });
    if (!approve) return setData(updated);
    if (others.length) go(project.slug, "documents", others[0].id); else go(project.slug, "documents");
  });
  const latest = useRef(save);
  latest.current = save;
  const ready = !!doc?.data && !act.busy;
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && ready) { e.preventDefault(); latest.current(true); }
    };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  }, [ready]);

  const marks = useMemo(() => {
    const f = active ? doc?.fields[active] : undefined;
    return (f?.lines ?? []).map((i) => ({ ...doc!.lines[i], check: !!f!.reasons.length }));
  }, [doc, active]);
  const [shown, setShown] = useState(0); // page images loaded so far; positions are wrong before that
  useEffect(() => { // scroll the page pane only; scrollIntoView would move the whole window
    const pane = pages.current;
    const mark = pane?.querySelector(".mark");
    if (!pane || !mark) return;
    const from = pane.getBoundingClientRect();
    const to = mark.getBoundingClientRect();
    if (to.top > from.top + 20 && to.bottom < from.bottom - 20) return;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    pane.scrollBy({ top: to.top - from.top - from.height / 2, behavior: still ? "auto" : "smooth" });
  }, [marks, shown]);

  /** Clicking text on the page puts it in the field being edited. */
  const take = (t: string) => {
    const f = project.fields.find((x) => x.name === active);
    if (f && f.type !== "list" && f.type !== "boolean") setDraft((d) => ({ ...d, [f.name]: t }));
  };

  if (error) return <div className="p-8"><Problem>{error}</Problem></div>;
  if (!doc) return null;
  return (
    <div className="flex-1 grid lg:grid-cols-[minmax(0,1.25fr)_minmax(26rem,1fr)] lg:min-h-0">
      <div ref={pages} className="bg-desk-deep overflow-auto p-4 md:p-8 max-h-[55dvh] lg:max-h-none border-4 border-paper" tabIndex={0} aria-label="Document pages">
        {Array.from({ length: Math.max(doc.pages, 1) }, (_, p) => (
          <div key={p} className="relative mx-auto max-w-3xl mb-6 bg-paper shadow-[4px_6px_0_rgb(22_34_79/0.16)]">
            <img src={`/api/documents/${id}/pages/${p}`} alt={`Page ${p + 1} of ${doc.filename}`} className="block w-full" onLoad={() => setShown((n) => n + 1)} />
            {marks.filter((m) => m.page === p).map((m, i) => (
              <span key={`${active}-${i}`} className={`mark ${m.check ? "mark-check" : ""}`} style={place(m.box, 0.005)} />
            ))}
            {doc.lines.map((l, i) => l.page === p && (
              <button key={i} tabIndex={-1} title={l.text} aria-label={`Use "${l.text}"`} onClick={() => take(l.text)}
                className="absolute hover:outline-2 hover:outline-dashed hover:outline-pen" style={place(l.box, 0.002)} />
            ))}
          </div>
        ))}
      </div>
      <div className="flex flex-col min-h-0">
        <div className="flex-1 overflow-auto px-5 md:px-8 py-6">
          <div className="flex items-baseline gap-4 mb-1">
            <h2 className="text-2xl truncate">{doc.filename}</h2>
            {doc.status === "approved" && <span className="text-done font-semibold">Approved</span>}
          </div>
          {doc.data && <p className="text-soft mb-5">{doc.flagged ? `${doc.flagged} ${doc.flagged === 1 ? "value needs" : "values need"} checking` : "Nothing flagged. Glance over it before approving."}</p>}
          {!doc.data && doc.status !== "failed" && <p className="text-pen">Reading this document…</p>}
          <Problem>{doc.error}</Problem>
          {doc.warnings.map((w) => <Problem key={w}>{w}</Problem>)}
          {doc.data && <div className="grid grid-cols-2 gap-x-6">{project.fields.map((f) => {
            const found = doc.fields[f.name];
            const reasons = JSON.stringify(draft[f.name]) === JSON.stringify(doc.data![f.name]) ? found?.reasons ?? [] : [];
            return (
              <div key={f.name} onFocusCapture={() => setActive(f.name)} className={`px-3 -mx-3 py-2 ${f.type === "list" || f.type === "text" && f.name !== "currency" ? "col-span-2" : ""} ${active === f.name ? "bg-sheet" : ""}`}>
                <label htmlFor={f.name} className="text-soft" title={f.description}>{label(f.name)}</label>
                {f.type === "list"
                  ? <Rows field={f} rows={(draft[f.name] as Row[]) ?? []} onChange={(rows) => setDraft((d) => ({ ...d, [f.name]: rows }))} />
                  : f.type === "boolean"
                    ? <select id={f.name} className="field" value={text(draft[f.name])} onChange={(e) => setDraft((d) => ({ ...d, [f.name]: e.target.value === "" ? null : e.target.value === "true" }))}>
                        <option value="">Not stated</option><option value="true">Yes</option><option value="false">No</option></select>
                    : <input id={f.name} className="field" value={text(draft[f.name])} placeholder={f.type === "date" ? "YYYY-MM-DD" : "Not found"} autoComplete="off"
                        aria-describedby={reasons.length ? `${f.name}-why` : undefined}
                        onChange={(e) => setDraft((d) => ({ ...d, [f.name]: e.target.value || null }))} />}
                {reasons.length > 0 && <p id={`${f.name}-why`} className="mt-1.5 text-sm"><span className="tag tag-check">{reasons.join(". ")}</span></p>}
              </div>
            );
          })}</div>}
        </div>
        {doc.data && (
          <div className="border-t-2 border-desk px-5 md:px-8 py-4 flex flex-wrap items-center gap-3 sticky bottom-0 bg-paper">
            <button className="btn btn-main" disabled={!ready} onClick={() => save(true)}>{others.length ? "Approve and open next" : "Approve"}</button>
            <button className="btn" disabled={!ready || !changed} onClick={() => save(false)}>Save for later</button>
            <span className="text-soft text-sm ml-auto hidden sm:inline">{navigator.platform.startsWith("Mac") ? "⌘" : "Ctrl"} + Enter approves</span>
            <Problem>{act.error}</Problem>
          </div>
        )}
      </div>
    </div>
  );
}

function Rows({ field, rows, onChange }: { field: FieldDef; rows: Row[]; onChange: (r: Row[]) => void }) {
  const wide = (c: FieldDef) => c.type === "text";
  const set = (i: number, k: string, v: string) => onChange(rows.map((r, j) => (j === i ? { ...r, [k]: v || null } : r)));
  return (
    <div className="overflow-x-auto">
      <table className="w-full mt-1" id={field.name}>
        <thead><tr>{field.columns.map((c) => <th key={c.name} className={`font-normal text-sm text-soft pr-2 ${wide(c) ? "text-left w-1/2" : "text-right"}`}>{label(c.name)}</th>)}<th><span className="sr-only">Remove</span></th></tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={i}>
            {field.columns.map((c) => <td key={c.name} className="pr-2"><input className={`field text-base! ${wide(c) ? "" : "text-right min-w-16"}`} aria-label={`${label(c.name)}, row ${i + 1}`} value={text(r[c.name])} onChange={(e) => set(i, c.name, e.target.value)} /></td>)}
            <td><button className="px-1.5 text-soft hover:text-check-ink" aria-label={`Remove row ${i + 1}`} onClick={() => onChange(rows.filter((_, j) => j !== i))}>×</button></td>
          </tr>))}
        </tbody>
      </table>
      <button className="btn-quiet mt-2" onClick={() => onChange([...rows, Object.fromEntries(field.columns.map((c) => [c.name, null]))])}>Add a row</button>
    </div>
  );
}

const place = ([x0, y0, x1, y1]: number[], pad: number) => ({
  left: `${(x0 - pad) * 100}%`, top: `${(y0 - pad * 0.6) * 100}%`, width: `${(x1 - x0 + 2 * pad) * 100}%`, height: `${(y1 - y0 + 1.2 * pad) * 100}%`,
});
