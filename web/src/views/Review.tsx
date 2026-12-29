import { ArrowLeft, Check, ChevronDown, ChevronUp, CircleAlert, CircleCheck, Eye, EyeOff, Plus, X, ZoomIn, ZoomOut } from "lucide-react";
import { type KeyboardEvent as Key, useEffect, useMemo, useRef, useState } from "react";
import { api, type Doc, type DocSummary, type FieldDef, label, type Project, type Value } from "../api";
import { go, useAction, useLoad } from "../hooks";
import { colour, Problem, Status, working } from "../ui";

type Row = Record<string, string | number | boolean | null>;
const text = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Bring something into view inside its own pane. scrollIntoView would move the whole window. */
function reveal(pane: HTMLElement | null, target: Element | null | undefined) {
  if (!pane || !target) return;
  const a = pane.getBoundingClientRect(), b = target.getBoundingClientRect();
  if (b.top > a.top + 20 && b.bottom < a.bottom - 20) return;
  pane.scrollBy({ top: b.top - a.top - Math.max(40, (a.height - b.height) / 2), behavior: still() ? "auto" : "smooth" });
}

export function Review({ project, id }: { project: Project; id: string }) {
  const { data: doc, error, setData } = useLoad<Doc>(`/documents/${id}`, working);
  const { data: all } = useLoad<DocSummary[]>(`/projects/${project.slug}/documents`, (v) => v.some(working));
  const [draft, setDraft] = useState<Record<string, Value>>({});
  const [active, setActive] = useState<string | null>(null);
  const [popped, setPopped] = useState(false); // the editor on the page itself
  const [checked, setChecked] = useState<string[]>([]);
  const [onlyFlagged, setOnlyFlagged] = useState(false);
  const [showAll, setShowAll] = useState(true);
  const [zoom, setZoom] = useState(1);
  const [page, setPage] = useState(0);
  const act = useAction();
  const pages = useRef<HTMLDivElement>(null);
  const values = useRef<HTMLDivElement>(null);
  const fields = project.fields;

  useEffect(() => {
    if (!doc?.data) return;
    setDraft(doc.data);
    setActive((a) => a ?? fields.find((f) => doc.fields[f.name]?.reasons.length)?.name ?? null);
  }, [doc, fields]);

  const reasons = (name: string) => (doc?.data && same(draft[name], doc.data[name]) ? doc.fields[name]?.reasons ?? [] : []);
  const open = (name: string) => reasons(name).length > 0 && !checked.includes(name);
  const left = fields.filter((f) => open(f.name)).map((f) => f.name);
  const changed = !!doc?.data && !same(draft, doc.data);
  const list = all?.toReversed().filter((d) => d.status === "review" || d.status === "approved") ?? [];
  const at = list.findIndex((d) => d.id === id);
  const others = list.filter((d) => d.status === "review" && d.id !== id);

  const set = (name: string, v: Value) => setDraft((d) => ({ ...d, [name]: v }));
  const pick = (name: string, onPage = false) => { setActive(name); setPopped(onPage); };
  const focusValue = (name: string) => { pick(name); setTimeout(() => document.getElementById(name)?.focus(), 0); };
  /** Mark a value as right, then move to the next one that needs a look. */
  const accept = (name: string) => {
    setChecked((c) => (c.includes(name) ? c : [...c, name]));
    setPopped(false);
    const rest = left.filter((n) => n !== name);
    const after = rest.find((n) => fields.findIndex((f) => f.name === n) > fields.findIndex((f) => f.name === name)) ?? rest[0];
    if (after) focusValue(after);
  };

  const save = (approve: boolean) => act.run(async () => {
    const updated = await api<Doc>(`/documents/${id}`, "PUT", { data: draft, approve });
    if (!approve) { setChecked([]); return setData(updated); }
    if (others.length) go(project.slug, "documents", (others.find((d) => d.flagged) ?? others[0]).id); else go(project.slug, "documents");
  });
  const latest = useRef(save);
  latest.current = save;
  const ready = !!doc?.data && !act.busy;
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && ready) { e.preventDefault(); latest.current(true); }
      if (e.key === "Escape") setPopped(false);
    };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  }, [ready]);

  /** Where each value came from. A value the person has changed no longer has a known source. */
  const marks = useMemo(() => !doc?.data ? [] : fields.flatMap((f, i) => same(draft[f.name], doc.data![f.name])
    ? (doc.fields[f.name]?.lines ?? []).map((n) => ({ ...doc.lines[n], n, i, name: f.name })) : []), [doc, draft, fields]);
  const owner = useMemo(() => {
    const m = new Map<number, string>();
    marks.forEach((k) => { if (!m.has(k.n) || k.name === active) m.set(k.n, k.name); });
    return m;
  }, [marks, active]);
  const first = marks.find((m) => m.name === active);

  const [loaded, setLoaded] = useState(0); // page images loaded so far; positions are wrong before that
  useEffect(() => reveal(pages.current, pages.current?.querySelector(".mark-on")), [active, loaded]);
  useEffect(() => { if (active) reveal(values.current, document.getElementById(`card-${active}`)); }, [active]);

  /** A coloured value opens its editor. Any other text goes into the value being edited. */
  const click = (n: number, t: string) => {
    const mine = owner.get(n);
    if (mine) return pick(mine, true);
    const f = fields.find((x) => x.name === active);
    if (f && f.type !== "list" && f.type !== "boolean") set(f.name, t);
  };
  const jump = (by: number) => {
    const to = Math.min(Math.max(page + by, 0), (doc?.pages ?? 1) - 1);
    const pane = pages.current, el = pane?.querySelectorAll("[data-page]")[to];
    if (pane && el) pane.scrollBy({ top: el.getBoundingClientRect().top - pane.getBoundingClientRect().top - 16, behavior: still() ? "auto" : "smooth" });
  };
  const seen = () => {
    const pane = pages.current;
    if (!pane) return;
    const middle = pane.getBoundingClientRect().top + pane.clientHeight / 2;
    setPage(Math.max(0, [...pane.querySelectorAll("[data-page]")].findLastIndex((el) => el.getBoundingClientRect().top < middle)));
  };

  const back = `#/${project.slug}/documents`;
  if (error) return <div className="p-8"><Problem>{error}</Problem><a className="link" href={back}>All documents</a></div>;
  if (!doc) return null;
  const visible = fields.map((f, i) => ({ f, i })).filter(({ f }) => !onlyFlagged || doc.fields[f.name]?.reasons.length);
  const flagged = fields.filter((f) => doc.fields[f.name]?.reasons.length).length;
  const activeField = fields.find((f) => f.name === active);

  return (
    <div className="lg:h-dvh flex flex-col">
      <header className="bg-panel border-b border-line px-3 sm:px-4 py-2.5 flex flex-wrap items-center gap-x-3 gap-y-2">
        <a className="btn-icon" href={back} aria-label="All documents" title="All documents"><ArrowLeft size={18} aria-hidden /></a>
        <div className="min-w-0 max-sm:flex-1"><h1 className="truncate text-base leading-tight">{doc.filename}</h1><p className="text-sm text-soft leading-tight truncate">{project.name}</p></div>
        <Status d={doc} />
        <div className="flex items-center gap-1 text-soft whitespace-nowrap xl:hidden">
          <a className={`btn-icon ${at > 0 ? "" : "invisible"}`} aria-label="Previous document" href={at > 0 ? `${back}/${list[at - 1].id}` : undefined}><ChevronUp size={18} aria-hidden /></a>
          {at >= 0 && <span>{at + 1} of {list.length}</span>}
          <a className={`btn-icon ${at >= 0 && at < list.length - 1 ? "" : "invisible"}`} aria-label="Next document" href={at < list.length - 1 ? `${back}/${list[at + 1]?.id}` : undefined}><ChevronDown size={18} aria-hidden /></a>
        </div>
        {doc.data && (
          <div className="flex flex-wrap items-center gap-2 sm:ml-auto max-sm:w-full">
            {changed && <button className="btn" disabled={!ready} onClick={() => save(false)}>Save for later</button>}
            {left.length > 0 && <button className="btn btn-main max-sm:flex-1" onClick={() => focusValue(left[(left.indexOf(active ?? "") + 1) % left.length])}>Check next value<span className="font-normal opacity-85">{left.length} left</span></button>}
            <button className={`btn max-sm:flex-1 ${left.length ? "" : "btn-main"}`} disabled={!ready} onClick={() => save(true)} title={`${navigator.platform.startsWith("Mac") ? "⌘" : "Ctrl"} + Enter`}><Check size={18} aria-hidden />{others.length ? "Approve and open next" : "Approve"}</button>
          </div>
        )}
      </header>

      <div className="flex-1 grid lg:grid-cols-[minmax(0,1fr)_minmax(25rem,30rem)] xl:grid-cols-[14rem_minmax(0,1fr)_30rem] lg:min-h-0">
        <nav className="hidden xl:flex flex-col min-h-0 bg-panel border-r border-line" aria-label="Documents to review">
          <h2 className="px-4 pt-4 pb-2 text-soft font-medium">Documents</h2>
          <ul className="overflow-auto px-2 pb-3">{list.map((d) => (
            <li key={d.id}><a href={`${back}/${d.id}`} aria-current={d.id === id ? "page" : undefined} className={`flex items-center gap-2 rounded-md px-2.5 py-2 mb-0.5 ${d.id === id ? "bg-raised" : "hover:bg-raised/60"}`}>
              {d.status === "approved" ? <CircleCheck size={16} className="text-done shrink-0" aria-label="Approved" /> : d.flagged ? <CircleAlert size={16} className="text-check shrink-0" aria-label={`${d.flagged} to check`} /> : <span className="size-4 grid place-items-center shrink-0" role="img" aria-label="Ready to approve"><span className="size-2 rounded-full bg-soft" /></span>}
              <span className="truncate" title={d.filename}>{d.filename}</span></a></li>))}
          </ul>
        </nav>

        <div className="flex flex-col min-w-0 lg:min-h-0 max-lg:h-[58dvh]">
          <div className="flex items-center gap-1 px-3 py-1.5 border-b border-line text-soft">
            {doc.pages > 1 && <><button className="btn-icon" aria-label="Previous page" disabled={page === 0} onClick={() => jump(-1)}><ChevronUp size={18} aria-hidden /></button>
              <span className="whitespace-nowrap">Page {page + 1} of {doc.pages}</span>
              <button className="btn-icon" aria-label="Next page" disabled={page >= doc.pages - 1} onClick={() => jump(1)}><ChevronDown size={18} aria-hidden /></button></>}
            <p className="hidden sm:block truncate px-1 text-sm">{activeField && !["list", "boolean"].includes(activeField.type) ? <>Click any text to use it for <b className="text-ink font-medium">{label(activeField.name)}</b></> : "Click a coloured value to edit it"}</p>
            <button className="btn-icon ml-auto" aria-pressed={showAll} title={showAll ? "Show only the selected value" : "Show all values"} aria-label="Show all values" onClick={() => setShowAll(!showAll)}>{showAll ? <Eye size={18} aria-hidden /> : <EyeOff size={18} aria-hidden />}</button>
            <button className="btn-icon" aria-label="Zoom out" disabled={zoom <= 0.6} onClick={() => setZoom((z) => z - 0.2)}><ZoomOut size={18} aria-hidden /></button>
            <button className="btn-icon w-12!" title="Fit to width" onClick={() => setZoom(1)}>{Math.round(zoom * 100)}%</button>
            <button className="btn-icon" aria-label="Zoom in" disabled={zoom >= 2.4} onClick={() => setZoom((z) => z + 0.2)}><ZoomIn size={18} aria-hidden /></button>
          </div>
          <div ref={pages} onScroll={seen} className="flex-1 overflow-auto p-4 md:p-6" tabIndex={0} aria-label="Document pages">
            {Array.from({ length: Math.max(doc.pages, 1) }, (_, p) => (
              <div key={p} data-page className="relative mx-auto mb-6 bg-white rounded-sm" style={{ width: `calc(min(100%, 54rem) * ${zoom})` }}>
                <img src={`/api/documents/${id}/pages/${p}`} alt={`Page ${p + 1} of ${doc.filename}`} className="block w-full rounded-sm" onLoad={() => setLoaded((n) => n + 1)} />
                {marks.filter((m) => m.page === p && (showAll || m.name === active)).map((m) => (
                  <span key={`${m.name}-${m.n}`} className={`mark ${m.name === active ? "mark-on" : ""}`} style={{ ...colour(m.i), ...place(m.box, 0.004) }} />))}
                {marks.filter((m) => m.page === p && open(m.name)).map((m) => <span key={`ring-${m.name}-${m.n}`} className="ring-mark" style={place(m.box, 0.007)} />)}
                {doc.lines.map((l, n) => l.page === p && (
                  <button key={n} tabIndex={-1} title={owner.has(n) ? label(owner.get(n)!) : l.text} aria-label={owner.has(n) ? `Edit ${label(owner.get(n)!)}` : `Use “${l.text}”`} onClick={() => click(n, l.text)}
                    className="absolute rounded-sm hover:outline-2 hover:outline-act" style={place(l.box, 0.003)} />))}
                {popped && first?.page === p && activeField && (
                  <Editor key={active} field={activeField} i={first.i} box={first.box} value={draft[active!]} reasons={reasons(active!)}
                    onChange={(v) => set(active!, v)} onAccept={() => accept(active!)} onClose={() => setPopped(false)} onOpenTable={() => focusValue(active!)} />)}
              </div>
            ))}
          </div>
        </div>

        <aside className="flex flex-col min-w-0 lg:min-h-0 bg-panel lg:border-l max-lg:border-t border-line" aria-label="Values">
          <div className="flex items-center gap-1 px-4 py-2 border-b border-line">
            <h2 className="mr-auto text-base">Values</h2>
            {flagged > 0 && ([["All", false, fields.length], ["To check", true, flagged]] as const).map(([name, v, n]) => (
              <button key={name} aria-pressed={onlyFlagged === v} onClick={() => setOnlyFlagged(v)} className={`px-2.5 py-1 rounded-md font-medium ${onlyFlagged === v ? "bg-raised" : "text-soft hover:text-ink"}`}>{name} <span className="text-soft font-normal">{n}</span></button>))}
          </div>
          <div ref={values} className="flex-1 overflow-auto p-3">
            {!doc.data && doc.status !== "failed" && <p className="p-2 text-link">Reading this document…</p>}
            <Problem>{doc.error}</Problem>
            {doc.warnings.map((w) => <Problem key={w}>{w}</Problem>)}
            <Problem>{act.error}</Problem>
            {doc.data && <ul className="grid gap-1.5">{visible.map(({ f, i }) => {
              const why = reasons(f.name), ok = checked.includes(f.name), done = ok || !same(draft[f.name], doc.data![f.name]);
              return (
                <li key={f.name} id={`card-${f.name}`} style={colour(i)} onFocusCapture={() => active !== f.name && pick(f.name)} onClick={() => active !== f.name && pick(f.name)}
                  className={`rounded-md border px-2.5 py-1.5 min-w-0 ${active === f.name ? "bg-raised border-(--field)" : open(f.name) ? "border-check" : "border-line"}`}>
                  <div className={f.type === "list" ? "" : "grid grid-cols-[8.5rem_minmax(0,1fr)_auto] items-center gap-2"}>
                    <span className="min-w-0 flex"><label htmlFor={f.name} className="chip truncate" title={f.description}>{label(f.name)}</label></span>
                    {f.type === "list" ? <Rows field={f} rows={(draft[f.name] as Row[]) ?? []} onChange={(rows) => set(f.name, rows)} />
                      : <Input id={f.name} field={f} value={draft[f.name]} onChange={(v) => set(f.name, v)} onEnter={() => accept(f.name)} describedBy={why.length ? `${f.name}-why` : undefined} className="cell text-base" />}
                    {done && f.type !== "list" && <CircleCheck size={16} className="text-done" aria-label="Checked" />}
                  </div>
                  {why.length > 0 && !ok && (
                    <div className="flex items-start gap-2 mt-1 pt-1.5 pb-0.5 border-t border-line">
                      <p id={`${f.name}-why`} className="flex gap-1.5 text-sm text-check mr-auto"><CircleAlert size={15} className="shrink-0 mt-0.5" aria-hidden />{why.join(". ")}</p>
                      <button className="btn px-2! py-0.5! text-sm" onClick={(e) => { e.stopPropagation(); accept(f.name); }}><Check size={14} aria-hidden />Looks right</button>
                    </div>)}
                </li>
              );
            })}</ul>}
          </div>
        </aside>
      </div>
    </div>
  );
}

function Input({ id, field, value, onChange, onEnter, className, describedBy, autoFocus }: {
  id?: string; field: FieldDef; value: Value; onChange: (v: Value) => void; onEnter: () => void; className: string; describedBy?: string; autoFocus?: boolean;
}) {
  if (field.type === "boolean") return (
    <select id={id} autoFocus={autoFocus} aria-label={id ? undefined : label(field.name)} className={className} value={text(value)} onChange={(e) => onChange(e.target.value === "" ? null : e.target.value === "true")}>
      <option value="">Not stated</option><option value="true">Yes</option><option value="false">No</option></select>
  );
  return <input id={id} autoFocus={autoFocus} aria-label={id ? undefined : label(field.name)} aria-describedby={describedBy} className={className} value={text(value)} autoComplete="off"
    placeholder={field.type === "date" ? "Not found (YYYY-MM-DD)" : "Not found"} onChange={(e) => onChange(e.target.value || null)}
    onKeyDown={(e: Key) => { if (e.key === "Enter" && !e.metaKey && !e.ctrlKey) { e.preventDefault(); onEnter(); } }} />;
}

/** Small editor beside the value on the page, above it where there is room. */
function Editor({ field, i, box, value, reasons, onChange, onAccept, onClose, onOpenTable }: {
  field: FieldDef; i: number; box: number[]; value: Value; reasons: string[]; onChange: (v: Value) => void; onAccept: () => void; onClose: () => void; onOpenTable: () => void;
}) {
  const side = box[0] > 0.55 ? { right: `${(1 - box[2]) * 100}%` } : { left: `${box[0] * 100}%` };
  const end = box[1] > 0.22 ? { bottom: `calc(${(1 - box[1]) * 100}% + 10px)` } : { top: `calc(${box[3] * 100}% + 10px)` };
  return (
    <div role="dialog" aria-label={`Edit ${label(field.name)}`} className="absolute z-10 w-72 max-w-[90%] rounded-md bg-panel shadow-[0_10px_30px_rgb(10_16_34/0.45)] overflow-hidden" style={{ ...colour(i), ...side, ...end }}>
      <div className="flex items-center bg-(--field) text-[#10182b] font-semibold pl-3 pr-1 py-1">{label(field.name)}<button className="ml-auto p-1.5" aria-label="Close" onClick={onClose}><X size={16} aria-hidden /></button></div>
      <div className="p-3">
        {field.type === "list" ? <button className="btn w-full" onClick={onOpenTable}>Edit rows on the right</button> : <Input field={field} value={value} onChange={onChange} onEnter={onAccept} className="input" autoFocus />}
        {reasons.length > 0 && <p className="text-sm text-check mt-2">{reasons.join(". ")}</p>}
        {field.type !== "list" && <div className="flex gap-2 mt-3"><button className="btn flex-1" onClick={() => onChange(null)}>Clear</button><button className="btn btn-main flex-1" onClick={onAccept}><Check size={16} aria-hidden />Looks right</button></div>}
      </div>
    </div>
  );
}

function Rows({ field, rows, onChange }: { field: FieldDef; rows: Row[]; onChange: (r: Row[]) => void }) {
  const wide = (c: FieldDef) => c.type === "text";
  const set = (i: number, k: string, v: string) => onChange(rows.map((r, j) => (j === i ? { ...r, [k]: v || null } : r)));
  return (
    <div className="overflow-x-auto">
      <table className="w-full mt-1.5" id={field.name} tabIndex={-1}>
        <thead><tr>{field.columns.map((c) => <th key={c.name} className={`font-normal text-sm text-soft px-1.5 ${wide(c) ? "text-left w-2/5" : "text-right whitespace-nowrap"}`}>{label(c.name)}</th>)}<th><span className="sr-only">Remove</span></th></tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={i} className="border-t border-line/60">
            {field.columns.map((c) => <td key={c.name}><input className={`cell ${wide(c) ? "" : "text-right min-w-20 px-1!"}`} aria-label={`${label(c.name)}, row ${i + 1}`} title={text(r[c.name])} value={text(r[c.name])} onChange={(e) => set(i, c.name, e.target.value)} /></td>)}
            <td><button className="btn-icon size-7!" aria-label={`Remove row ${i + 1}`} onClick={() => onChange(rows.filter((_, j) => j !== i))}><X size={14} aria-hidden /></button></td>
          </tr>))}
        </tbody>
      </table>
      <button className="link inline-flex items-center gap-1 my-2 px-1.5" onClick={() => onChange([...rows, Object.fromEntries(field.columns.map((c) => [c.name, null]))])}><Plus size={16} aria-hidden />Add a row</button>
    </div>
  );
}

const place = ([x0, y0, x1, y1]: number[], pad: number) => ({
  left: `${(x0 - pad) * 100}%`, top: `${(y0 - pad * 0.6) * 100}%`, width: `${(x1 - x0 + 2 * pad) * 100}%`, height: `${(y1 - y0 + 1.2 * pad) * 100}%`,
});
