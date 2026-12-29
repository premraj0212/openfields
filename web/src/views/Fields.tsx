import { useState } from "react";
import { api, type FieldDef, type FieldType, type Project } from "../api";
import { go, useAction } from "../hooks";
import { ModelPicker, Problem } from "../ui";

const TYPES: [FieldType, string][] = [["text", "Text"], ["number", "Number"], ["date", "Date"], ["boolean", "Yes or no"], ["list", "Table"]];
const blank = (): FieldDef => ({ name: "", type: "text", description: "", required: false, columns: [] });
const tidy = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[_0-9]+/, "").slice(0, 64);

function Editor({ fields, onChange, nested }: { fields: FieldDef[]; onChange: (f: FieldDef[]) => void; nested?: boolean }) {
  const set = (i: number, v: Partial<FieldDef>) => onChange(fields.map((f, j) => (j === i ? { ...f, ...v } : f)));
  const move = (i: number, by: number) => { const c = [...fields]; [c[i], c[i + by]] = [c[i + by], c[i]]; onChange(c); };
  return (
    <>
      <ul>{fields.map((f, i) => (
        <li key={i} className={`border-t border-desk py-4 ${nested ? "" : "first:border-t-0"}`}>
          <div className="grid gap-2 sm:grid-cols-[13rem_8rem_1fr_auto] items-start">
            <input className="input" aria-label="Field name" placeholder="field_name" value={f.name} onChange={(e) => set(i, { name: e.target.value.replace(/\s/g, "_") })} onBlur={(e) => set(i, { name: tidy(e.target.value) })} />
            <select className="input" aria-label="Type" value={f.type} onChange={(e) => { const type = e.target.value as FieldType; set(i, { type, columns: type === "list" ? (f.columns.length ? f.columns : [blank()]) : [] }); }}>
              {TYPES.filter(([t]) => !nested || t !== "list").map(([t, n]) => <option key={t} value={t}>{n}</option>)}
            </select>
            <textarea className="input field-sizing-content" rows={1} aria-label="What to look for" placeholder="Describe it as you would to a new colleague" value={f.description} onChange={(e) => set(i, { description: e.target.value })} />
            <span className="flex items-center gap-3 py-2">
              {!nested && <label className="flex gap-1.5 items-center"><input type="checkbox" className="accent-pen" checked={f.required} onChange={(e) => set(i, { required: e.target.checked })} />Required</label>}
              <button className="btn-quiet disabled:opacity-30" disabled={i === 0} aria-label={`Move ${f.name} up`} onClick={() => move(i, -1)}>Up</button>
              <button className="btn-quiet" aria-label={`Remove ${f.name}`} onClick={() => onChange(fields.filter((_, j) => j !== i))}>Remove</button>
            </span>
          </div>
          {f.type === "list" && <div className="ml-4 sm:ml-10 mt-3 border-l-4 border-desk pl-4"><p className="text-soft mb-1">Columns</p><Editor nested fields={f.columns} onChange={(columns) => set(i, { columns })} /></div>}
        </li>))}
      </ul>
      <button className="btn-quiet mt-1" onClick={() => onChange([...fields, blank()])}>{nested ? "Add a column" : "Add a field"}</button>
    </>
  );
}

export function Fields({ project, reload }: { project: Project; reload: () => Promise<void> }) {
  const [fields, setFields] = useState(project.fields);
  const [model, setModel] = useState(project.model);
  const [saved, setSaved] = useState(false);
  const act = useAction();
  const changed = JSON.stringify([fields, model]) !== JSON.stringify([project.fields, project.model]);
  const save = () => act.run(async () => { await api(`/projects/${project.slug}`, "PATCH", { fields, model }); await reload(); setSaved(true); });
  return (
    <div className="px-5 py-8 md:px-8 max-w-6xl">
      <h2 className="text-2xl">Fields to extract</h2>
      <p className="text-soft mt-1 mb-4 max-w-2xl">A clear description helps the model more than anything else. Say what the value is, what it is often labelled, and what it should not be confused with.</p>
      <Editor fields={fields} onChange={(f) => { setFields(f); setSaved(false); }} />
      <div className="mt-10 max-w-md">
        <label htmlFor="model" className="text-2xl font-bold block mb-2">Model</label>
        <ModelPicker id="model" value={model} onChange={(m) => { setModel(m); setSaved(false); }} />
      </div>
      <Problem>{act.error}</Problem>
      <div className="mt-6 flex flex-wrap items-center gap-4">
        <button className="btn btn-main" disabled={!changed || act.busy} onClick={save}>Save changes</button>
        {saved && !changed && <span role="status">Changes saved. Documents you add from now on will use them. To redo an older one, choose “Read again”.</span>}
      </div>
      <div className="mt-16 border-t border-desk pt-5">
        <button className="btn-quiet text-check-ink!" onClick={() => { if (confirm(`Delete “${project.name}” with all its documents, versions and keys? This cannot be undone.`)) act.run(async () => { await api(`/projects/${project.slug}`, "DELETE"); go(); }); }}>Delete this project</button>
      </div>
    </div>
  );
}
