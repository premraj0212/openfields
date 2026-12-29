import { useRef, useState } from "react";
import { api, type DocSummary, type Project, when } from "../api";
import { useAction, useLoad } from "../hooks";
import { Problem } from "../ui";

const working = (d: DocSummary) => d.status === "queued" || d.status === "processing";

function State({ d }: { d: DocSummary }) {
  if (d.status === "queued") return <span className="text-soft">Waiting</span>;
  if (d.status === "processing") return <span className="text-pen">Reading…</span>;
  if (d.status === "failed") return <span className="tag tag-check">{d.error}</span>;
  if (d.status === "approved") return <span className="text-done font-semibold">Approved</span>;
  return d.flagged ? <span className="tag tag-check">{d.flagged} to check</span> : <span>Ready to review</span>;
}

export function Documents({ project }: { project: Project }) {
  const base = `/projects/${project.slug}`;
  const { data: docs, error, load } = useLoad<DocSummary[]>(`${base}/documents`, (v) => v.some(working));
  const [over, setOver] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const act = useAction();
  const add = (files: FileList | null) => {
    if (!files?.length) return;
    const form = new FormData();
    [...files].forEach((f) => form.append("files", f));
    act.run(async () => { await api(`${base}/documents`, "POST", form); await load(); });
  };
  const next = docs?.find((d) => d.status === "review");
  return (
    <div className="flex-1 min-w-0 w-full px-5 py-8 md:px-8" onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={(e) => { if (e.currentTarget === e.target) setOver(false); }} onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}>
      <div className={`border-2 border-dashed p-6 flex flex-wrap items-center gap-4 ${over ? "border-pen bg-marker/40" : "border-desk-deep bg-sheet"} ${docs?.length === 0 ? "py-20 justify-center" : ""}`}>
        <button className="btn btn-main" disabled={act.busy} onClick={() => picker.current?.click()}>{act.busy ? "Adding…" : "Add documents"}</button>
        <span className="text-soft">or drop PDFs and images here</span>
        {next && <a className="btn md:ml-auto" href={`#/${project.slug}/documents/${next.id}`}>Start reviewing</a>}
        <input ref={picker} type="file" multiple hidden accept=".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp" onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      </div>
      <Problem>{act.error ?? error}</Problem>
      {!!docs?.length && (
        <div className="overflow-x-auto mt-6">
          <table className="table w-full">
            <thead><tr><th>Document</th><th>Status</th><th>Added</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{docs.toReversed().map((d) => (
              <tr key={d.id}>
                <td className="max-w-sm truncate">{d.status === "review" || d.status === "approved"
                  ? <a className="btn-quiet" href={`#/${project.slug}/documents/${d.id}`}>{d.filename}</a> : <b>{d.filename}</b>}</td>
                <td><State d={d} /></td>
                <td className="text-soft whitespace-nowrap">{when(d.created)}</td>
                <td className="text-right whitespace-nowrap">
                  {!working(d) && d.status !== "approved" && <button className="btn-quiet mr-4" onClick={() => act.run(async () => { await api(`/documents/${d.id}/retry`, "POST"); await load(); })}>Read again</button>}
                  <button className="btn-quiet" aria-label={`Delete ${d.filename}`} onClick={() => { if (confirm(`Delete ${d.filename}? This cannot be undone.`)) act.run(async () => { await api(`/documents/${d.id}`, "DELETE"); await load(); }); }}>Delete</button>
                </td>
              </tr>))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
