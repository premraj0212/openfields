import { useEffect, useState } from "react";
import { api, type FieldDef, label, type Models, type Project } from "../api";
import { go, useAction, useLoad } from "../hooks";
import { ModelPicker, Problem } from "../ui";

const PREFERRED = ["ollama/qwen3.5:4b", "ollama/qwen3.5:2b"];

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

  return (
    <main className="mx-auto max-w-6xl px-5 py-10 md:px-8 md:py-16 grid gap-x-16 gap-y-12 lg:grid-cols-[1fr_24rem]">
      <section>
        <h1 className="text-4xl md:text-5xl leading-[1.08] max-w-xl">Turn documents into a private API</h1>
        <p className="mt-4 text-lg max-w-lg">Upload a few files, correct what the model gets wrong, then call it from your own software. Everything stays on this computer.</p>
        <Problem>{error}</Problem>
        {projects && projects.length > 0 && (
          <ul className="mt-10 border-t-2 border-ink">
            {projects.map((p) => (
              <li key={p.id} className="border-b border-ink/25">
                <a href={`#/${p.slug}`} className="flex flex-wrap items-baseline gap-x-6 py-4 hover:bg-desk-deep/50 px-2 -mx-2">
                  <span className="text-xl font-bold mr-auto">{p.name}</span>
                  {!!p.waiting && <span>{p.waiting} to review</span>}
                  <span className="text-soft">{p.approved} of {p.documents} approved</span>
                </a>
              </li>
            ))}
          </ul>
        )}
      </section>
      <form className="sheet p-6 self-start shadow-[6px_8px_0_var(--color-desk-deep)]" onSubmit={(e) => { e.preventDefault(); create(); }}>
        <h2 className="text-2xl mb-5">New project</h2>
        <fieldset className="mb-5">
          <legend className="font-semibold mb-2">What are you reading?</legend>
          {[...Object.keys(templates ?? { invoice: 0, receipt: 0 }), "own"].map((t) => (
            <label key={t} className="flex gap-3 py-1.5 items-baseline">
              <input type="radio" name="start" className="accent-pen" checked={start === t} onChange={() => setStart(t)} />
              <span><b>{t === "own" ? "Something else" : `${label(t)}s`}</b>
                <span className="block text-soft text-sm">{t === "own" ? "You choose the fields" : templates?.[t].slice(0, 4).map((f) => label(f.name).toLowerCase()).join(", ") + " and more"}</span></span>
            </label>
          ))}
        </fieldset>
        <label className="block font-semibold mb-1" htmlFor="name">Name</label>
        <input id="name" className="input mb-5" value={name} maxLength={100} placeholder={start === "own" ? "New project" : `${label(start)}s`} onChange={(e) => setName(e.target.value)} />
        <label className="block font-semibold mb-1" htmlFor="model">Model</label>
        <ModelPicker id="model" value={model} onChange={setModel} />
        <Problem>{act.error}</Problem>
        <button className="btn btn-main w-full mt-6" disabled={act.busy || !model}>Create project</button>
      </form>
    </main>
  );
}
