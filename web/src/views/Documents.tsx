import { FileUp, RotateCw, Search, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { api, type DocSummary, label, type Project, when } from "../api";
import { useAction, useLoad } from "../hooks";
import { colour, Page, Problem, Status, working } from "../ui";

const FILTERS: [string, (d: DocSummary) => boolean][] = [
  ["All", () => true],
  ["To review", (d) => d.status === "review"],
  ["Approved", (d) => d.status === "approved"],
  ["Failed", (d) => d.status === "failed"],
];

export function Documents({ project }: { project: Project }) {
  const base = `/projects/${project.slug}`;
  const { data: docs, error, load } = useLoad<DocSummary[]>(`${base}/documents`, (v) => v.some(working));
  const [over, setOver] = useState(false);
  const [filter, setFilter] = useState(0);
  const [find, setFind] = useState("");
  const picker = useRef<HTMLInputElement>(null);
  const act = useAction();
  const add = (files: FileList | null) => {
    if (!files?.length) return;
    const form = new FormData();
    [...files].forEach((f) => form.append("files", f));
    act.run(async () => { await api(`${base}/documents`, "POST", form); await load(); });
  };
  const waiting = docs?.filter((d) => d.status === "review") ?? [];
  const next = waiting.find((d) => d.flagged) ?? waiting[0];
  // Required fields matter most, so they fill the table first. They stay in the project's order.
  const plain = project.fields.map((f, i) => ({ f, i })).filter(({ f }) => f.type !== "list");
  const columns = plain.toSorted((a, b) => Number(b.f.required) - Number(a.f.required)).slice(0, 4).sort((a, b) => a.i - b.i);
  const text = find.trim().toLowerCase();
  const shown = docs?.toReversed().filter((d) => FILTERS[filter][1](d))
    .filter((d) => !text || [d.filename, ...Object.values(d.values)].some((v) => String(v ?? "").toLowerCase().includes(text))) ?? [];

  return (
    <div className="min-h-dvh lg:min-h-full relative" onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false); }}
      onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}>
      {over && <div className="absolute inset-2 z-10 rounded-lg border-2 border-dashed border-link bg-ground/85 grid place-items-center text-xl font-semibold pointer-events-none">Drop to add</div>}
      <input ref={picker} type="file" multiple hidden accept=".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp" onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      <Page title="Documents" actions={!!docs?.length && <>
        <button className="btn" disabled={act.busy} onClick={() => picker.current?.click()}><FileUp size={18} aria-hidden />{act.busy ? "Adding…" : "Add documents"}</button>
        {next && <a className="btn btn-main" href={`#/${project.slug}/documents/${next.id}`}>Review {waiting.length} {waiting.length === 1 ? "document" : "documents"}</a>}
      </>}>
        <Problem>{act.error ?? error}</Problem>
        {docs?.length === 0 && (
          <div className="border-2 border-dashed border-line rounded-lg px-6 py-20 text-center">
            <FileUp size={40} className="mx-auto text-link" aria-hidden />
            <h2 className="text-xl mt-4">Drop PDFs, scans or photos here</h2>
            <p className="text-soft mt-1 mb-6">OpenFields reads them on your own machines and fills in {project.fields.length} {project.fields.length === 1 ? "field" : "fields"}.</p>
            <button className="btn btn-main" disabled={act.busy} onClick={() => picker.current?.click()}>{act.busy ? "Adding…" : "Choose files"}</button>
          </div>
        )}
        {!!docs?.length && (
          <div className="panel">
            <div className="flex flex-wrap items-center gap-3 p-3 border-b border-line">
              <div className="flex gap-1 overflow-x-auto" role="group" aria-label="Show">
                {FILTERS.map(([name, test], i) => {
                  const n = docs.filter(test).length;
                  return (i < 3 || n > 0) && <button key={name} aria-pressed={filter === i} onClick={() => setFilter(i)}
                    className={`px-3 py-1.5 rounded-md whitespace-nowrap font-medium ${filter === i ? "bg-raised text-ink" : "text-soft hover:text-ink"}`}>{name} <span className="text-soft font-normal">{n}</span></button>;
                })}
              </div>
              <label className="relative sm:ml-auto w-full sm:w-64"><Search size={16} className="absolute left-3 top-3 text-soft" aria-hidden />
                <input className="input pl-9!" type="search" aria-label="Search names and values" placeholder="Search names and values" value={find} onChange={(e) => setFind(e.target.value)} /></label>
            </div>
            <div className="overflow-x-auto relative">
              <table className="table">
                <thead><tr><th>File</th><th>Status</th>
                  {columns.map(({ f, i }) => <th key={f.name} style={colour(i)} className={f.type === "number" ? "text-right!" : ""}><span className="inline-block size-2.5 rounded-sm mr-2 bg-(--field)" aria-hidden />{label(f.name)}</th>)}
                  <th><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>{shown.map((d) => (
                  <tr key={d.id} className="hover:bg-raised/50">
                    <td className="max-w-56 truncate font-medium py-2!" title={d.filename}>{d.status === "review" || d.status === "approved"
                      ? <a className="link text-ink!" href={`#/${project.slug}/documents/${d.id}`}>{d.filename}</a> : d.filename}<span className="block text-sm font-normal text-soft">{when(d.created)}</span></td>
                    <td><Status d={d} /></td>
                    {d.status === "failed" ? <td colSpan={columns.length} className="text-soft">{d.error}</td>
                      : columns.map(({ f }) => <td key={f.name} className={`max-w-44 truncate ${f.type === "number" ? "text-right" : ""}`} title={String(d.values[f.name] ?? "")}>{d.values[f.name] === null || d.values[f.name] === undefined ? <span className="text-line">–</span> : String(d.values[f.name])}</td>)}
                    <td className="whitespace-nowrap text-right py-1.5!">
                      {!working(d) && d.status !== "approved" && <button className="btn-icon" title="Read again" aria-label={`Read ${d.filename} again`} onClick={() => act.run(async () => { await api(`/documents/${d.id}/retry`, "POST"); await load(); })}><RotateCw size={16} aria-hidden /></button>}
                      <button className="btn-icon" title="Delete" aria-label={`Delete ${d.filename}`} onClick={() => { if (confirm(`Delete ${d.filename}? This cannot be undone.`)) act.run(async () => { await api(`/documents/${d.id}`, "DELETE"); await load(); }); }}><Trash2 size={16} aria-hidden /></button>
                    </td>
                  </tr>))}
                </tbody>
              </table>
              {!shown.length && <p className="p-8 text-center text-soft">{text ? `Nothing matches “${find.trim()}”.` : "Nothing here yet."}</p>}
            </div>
          </div>
        )}
      </Page>
    </div>
  );
}
