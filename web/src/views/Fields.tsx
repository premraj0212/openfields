import { ArrowUp, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { api, type FieldDef, type FieldType, type Project } from "../api";
import { go, useAction } from "../hooks";
import { colour, ModelPicker, Page, Problem } from "../ui";

const TYPES: [FieldType, string][] = [["text", "Text"], ["number", "Number"], ["date", "Date"], ["boolean", "Yes or no"], ["list", "Table"]];
const blank = (): FieldDef => ({ name: "", type: "text", description: "", required: false, columns: [] });
const tidy = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[_0-9]+/, "").slice(0, 64);

function Editor({ fields, onChange, nested }: { fields: FieldDef[]; onChange: (f: FieldDef[]) => void; nested?: boolean }) {
  const set = (i: number, v: Partial<FieldDef>) => onChange(fields.map((f, j) => (j === i ? { ...f, ...v } : f)));
  const move = (i: number, by: number) => { const c = [...fields]; [c[i], c[i + by]] = [c[i + by], c[i]]; onChange(c); };
  return (
    <>
      <ul>{fields.map((f, i) => (
        <li key={i} style={nested ? undefined : colour(i)} className={nested ? "py-1.5" : "border-t border-line first:border-t-0 border-l-4 border-l-(--field) px-4 py-3"}>
          <div className="grid gap-2 md:grid-cols-[12rem_8rem_minmax(0,1fr)_auto] items-start">
            <input className="input" aria-label="Field name" placeholder="field_name" value={f.name} onChange={(e) => set(i, { name: e.target.value.replace(/\s/g, "_") })} onBlur={(e) => set(i, { name: tidy(e.target.value) })} />
            <select className="input" aria-label="Type" value={f.type} onChange={(e) => { const type = e.target.value as FieldType; set(i, { type, columns: type === "list" ? (f.columns.length ? f.columns : [blank()]) : [] }); }}>
              {TYPES.filter(([t]) => !nested || t !== "list").map(([t, n]) => <option key={t} value={t}>{n}</option>)}
            </select>
            <textarea className="input field-sizing-content" rows={1} aria-label="What to look for" placeholder="Describe it as you would to a new colleague" value={f.description} onChange={(e) => set(i, { description: e.target.value })} />
            <span className="flex items-center gap-1 py-1">
              {!nested && <label className="flex gap-1.5 items-center mr-2 text-soft"><input type="checkbox" className="accent-act-up size-4" checked={f.required} onChange={(e) => set(i, { required: e.target.checked })} />Required</label>}
              <button type="button" className="btn-icon" title="Move up" disabled={i === 0} aria-label={`Move ${f.name} up`} onClick={() => move(i, -1)}><ArrowUp size={16} aria-hidden /></button>
              <button type="button" className="btn-icon" title="Remove" aria-label={`Remove ${f.name}`} onClick={() => onChange(fields.filter((_, j) => j !== i))}><Trash2 size={16} aria-hidden /></button>
            </span>
          </div>
          {f.type === "list" && <div className="mt-3 md:ml-8"><p className="text-soft mb-1">Columns</p><Editor nested fields={f.columns} onChange={(columns) => set(i, { columns })} /></div>}
        </li>))}
      </ul>
      <button className={`link inline-flex items-center gap-1.5 font-medium ${nested ? "my-1" : "px-4 py-3 border-t border-line w-full"}`} onClick={() => onChange([...fields, blank()])}><Plus size={16} aria-hidden />{nested ? "Add a column" : "Add a field"}</button>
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
    <Page title="Fields" intro="A clear description helps the model more than anything else. Say what the value is, what it is often labelled, and what it should not be confused with."
      actions={<button className="btn btn-main" disabled={!changed || act.busy} onClick={save}>Save changes</button>}>
      <Problem>{act.error}</Problem>
      {saved && !changed && <p role="status" className="mb-4 rounded-md bg-done-soft px-3 py-2">Changes saved. Documents you add from now on will use them. To redo an older one, choose “Read again” in the document list.</p>}
      <div className="panel overflow-hidden"><Editor fields={fields} onChange={(f) => { setFields(f); setSaved(false); }} /></div>
      <section className="panel p-5 mt-6 max-w-xl">
        <h2 className="text-lg"><label htmlFor="model">Model</label></h2>
        <p className="text-soft mb-3">Used for every document you add from now on.</p>
        <ModelPicker id="model" value={model} onChange={(m) => { setModel(m); setSaved(false); }} />
      </section>
      <button className="btn mt-10 text-check!" onClick={() => { if (confirm(`Delete “${project.name}” with all its documents, versions and keys? This cannot be undone.`)) act.run(async () => { await api(`/projects/${project.slug}`, "DELETE"); go(); }); }}><Trash2 size={16} aria-hidden />Delete this project</button>
    </Page>
  );
}
