import { FileText, PenLine, ReceiptText } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type FieldDef, label, type Models, type Project } from "../api";
import { go, useAction, useLoad } from "../hooks";
import { Logo, ModelPicker, Problem } from "../ui";
import { SignOut } from "./SignIn";

const PREFERRED = ["ollama/qwen3.5:4b", "ollama/qwen3.5:2b"];
const ICONS: Record<string, typeof FileText> = { invoice: FileText, receipt: ReceiptText, own: PenLine };

export function Home() {
  const { data: projects, error } = useLoad<Project[]>("/projects");
  const { data: templates } = useLoad<Record<string, FieldDef[]>>("/templates");
  const { data: models } = useLoad<Models>("/models");
  const [name, setName] = useState("");
  const [start, setStart] = useState("invoice");
  const [model, setModel] = useState("");
  const act = useAction();
  useEffect(() => {
    const names = models?.models.map((m) => m.id) ?? [];
    if (!model && names.length) setModel(PREFERRED.find((p) => names.includes(p)) ?? names[0]);
  }, [models, model]);

  const create = () => act.run(async () => {
    const own = start === "own";
    const p = await api<Project>("/projects", "POST", {
      name: name.trim() || (own ? "New project" : `${label(start)}s`), model,
      ...(own ? { fields: [{ name: "title", description: "Title of the document" }] } : { template: start }),
    });
    go(p.slug, own ? "fields" : "documents");
  });
  const some = !!projects?.length;

  return (
    <div className="min-h-dvh">
      <header className="bg-panel border-b border-line px-4 sm:px-8 py-3 flex items-center justify-between min-h-16"><Logo /><SignOut /></header>
      <main className={`mx-auto px-4 sm:px-8 py-8 md:py-12 grid gap-10 ${some ? "max-w-7xl lg:grid-cols-[minmax(0,1fr)_23rem]" : "max-w-5xl lg:grid-cols-[minmax(0,1fr)_25rem] lg:gap-16 lg:items-center"}`}>
        <section className="min-w-0">
          {some ? <h1 className="text-2xl mb-5">Projects</h1> : <>
            <h1 className="text-4xl md:text-5xl leading-[1.1]!">Turn documents into a private API</h1>
            <p className="mt-5 text-lg text-soft max-w-lg">Upload a few files, correct what the model gets wrong, then call it from your own software. Everything stays on your own machines.</p></>}
          <Problem>{error}</Problem>
          {some && (
            <ul className="grid gap-3 sm:grid-cols-2">{projects.map((p) => {
              const total = p.documents ?? 0, done = p.approved ?? 0;
              return (
                <li key={p.id}><a href={`#/${p.slug}`} className="panel block p-5 h-full hover:border-link">
                  <span className="flex items-start gap-3"><span className="text-lg font-semibold min-w-0 break-words mr-auto">{p.name}</span>
                    {!!p.waiting && <span className="pill bg-act text-white">{p.waiting} to review</span>}</span>
                  <span className="block text-soft mt-1">{p.fields.length} fields, {p.model.replace(/^\w+\//, "")}</span>
                  <span className="block h-1.5 rounded-full bg-raised mt-5 overflow-hidden" aria-hidden><span className="block h-full bg-done" style={{ width: `${total ? (100 * done) / total : 0}%` }} /></span>
                  <span className="block text-sm text-soft mt-2">{total ? `${done} of ${total} documents approved` : "No documents yet"}</span>
                </a></li>
              );
            })}</ul>
          )}
        </section>
        <form className="panel p-5 self-start" onSubmit={(e) => { e.preventDefault(); create(); }}>
          <h2 className="text-lg mb-4">New project</h2>
          <fieldset className="grid gap-2 mb-5">
            <legend className="text-soft mb-2">What are you reading?</legend>
            {[...Object.keys(templates ?? { invoice: 0, receipt: 0 }), "own"].map((t) => {
              const Icon = ICONS[t] ?? FileText;
              return (
                <label key={t} className={`flex gap-3 rounded-md border px-3 py-2.5 cursor-pointer has-focus-visible:outline-2 outline-link outline-offset-2 ${start === t ? "border-act-up bg-raised" : "border-line hover:border-soft"}`}>
                  <input type="radio" name="start" className="sr-only" checked={start === t} onChange={() => setStart(t)} />
                  <Icon size={20} className={`mt-0.5 shrink-0 ${start === t ? "text-link" : "text-soft"}`} aria-hidden />
                  <span><span className="font-medium">{t === "own" ? "Something else" : `${label(t)}s`}</span>
                    <span className="block text-soft text-sm">{t === "own" ? "You choose the fields" : templates?.[t].slice(0, 4).map((f) => label(f.name)).join(", ") + " and more"}</span></span>
                </label>
              );
            })}
          </fieldset>
          <label className="block text-soft mb-1" htmlFor="name">Name</label>
          <input id="name" className="input mb-4" value={name} maxLength={100} placeholder={start === "own" ? "New project" : `${label(start)}s`} onChange={(e) => setName(e.target.value)} />
          <label className="block text-soft mb-1" htmlFor="model">Model</label>
          <ModelPicker id="model" value={model} onChange={setModel} />
          <Problem>{act.error}</Problem>
          <button className="btn btn-main w-full mt-5" disabled={act.busy || !model}>Create project</button>
        </form>
      </main>
    </div>
  );
}
