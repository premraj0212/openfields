import { useState } from "react";
import { api, type DocSummary, type Key, type Project, type Version, when } from "../api";
import { useAction, useLoad } from "../hooks";
import { Problem } from "../ui";

function Code({ children }: { children: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="relative bg-ink text-white my-3">
      <pre className="overflow-x-auto p-4 pt-12 font-mono text-[0.9rem] leading-relaxed">{children}</pre>
      <button className="absolute top-3 right-3 bg-white text-ink px-2.5 py-1 font-semibold text-sm" onClick={async () => { await navigator.clipboard.writeText(children); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>{copied ? "Copied" : "Copy"}</button>
    </div>
  );
}

export function Publish({ project }: { project: Project }) {
  const base = `/projects/${project.slug}`;
  const versions = useLoad<Version[]>(`${base}/versions`);
  const keys = useLoad<Key[]>(`${base}/keys`);
  const { data: docs } = useLoad<DocSummary[]>(`${base}/documents`);
  const [examples, setExamples] = useState(true);
  const [name, setName] = useState("");
  const [fresh, setFresh] = useState<string | null>(null);
  const [lang, setLang] = useState<"curl" | "python">("curl");
  const act = useAction();
  const approved = docs?.filter((d) => d.status === "approved").length ?? 0;
  const live = versions.data?.find((v) => v.active);
  const url = `${location.origin}/v1/projects/${project.slug}/extract`;
  const key = fresh ?? "YOUR_KEY";
  const code = lang === "curl"
    ? `curl -F file=@document.pdf \\\n  -H "Authorization: Bearer ${key}" \\\n  ${url}`
    : `import httpx\n\nwith open("document.pdf", "rb") as f:\n    reply = httpx.post(\n        "${url}",\n        headers={"Authorization": "Bearer ${key}"},\n        files={"file": f},\n        timeout=180,\n    )\nprint(reply.json()["data"])`;
  return (
    <div className="px-5 py-8 md:px-8 grid grid-cols-1 gap-x-16 gap-y-12 lg:grid-cols-2 max-w-7xl w-full">
      <section className="min-w-0">
        <h2 className="text-2xl">{live ? `Version ${live.number} is live` : "Not published yet"}</h2>
        <p className="text-soft mt-1 max-w-xl">Publishing freezes the fields, the instructions and the choice of model. You can keep editing without changing what your software gets back.</p>
        <label className={`flex gap-3 items-baseline mt-5 max-w-xl ${approved ? "" : "opacity-50"}`}>
          <input type="checkbox" className="accent-pen" checked={examples && approved > 0} disabled={!approved} onChange={(e) => setExamples(e.target.checked)} />
          <span><b>Learn from {approved || "your"} approved {approved === 1 ? "document" : "documents"}</b><span className="block text-soft">Copies of them are stored in the version. To keep them private, callers only get values found in their own document.</span></span>
        </label>
        <button className="btn btn-main mt-5" disabled={act.busy} onClick={() => act.run(async () => { await api(`${base}/versions`, "POST", { examples }); await versions.load(); })}>{live ? "Publish a new version" : "Publish"}</button>
        <Problem>{act.error ?? versions.error}</Problem>
        {!!versions.data?.length && (
          <div className="overflow-x-auto mt-8"><table className="table w-full"><thead><tr><th>Version</th><th>Published</th><th>Model</th><th>Examples</th><th /></tr></thead>
            <tbody>{versions.data.map((v) => (
              <tr key={v.number}><td><b>{v.number}</b></td><td>{when(v.created)}</td><td>{v.model.replace(/^\w+\//, "")}</td><td>{v.examples}</td>
                <td className="text-right">{v.active ? <span className="text-done font-semibold">Live</span> : <button className="btn-quiet" onClick={() => act.run(async () => { await api(`${base}/versions/${v.number}/activate`, "POST"); await versions.load(); })}>Make live</button>}</td></tr>))}
            </tbody></table></div>
        )}
        <div className="mt-12 border-t border-desk pt-6">
          <h2 className="text-2xl">Fine-tune your own model</h2>
          <p className="text-soft mt-1 max-w-xl">Download approved documents as chat-format training data for a fine-tuning tool. Serve the tuned model with any OpenAI-compatible server and choose it under Fields.</p>
          {approved ? <p className="mt-4"><a className="btn" href={`/api${base}/export`} download>Download training data</a><span className="block mt-3"><span className="tag tag-mark">The file contains the full text of your documents.</span></span></p>
            : <p className="mt-3">Approve a document to create some.</p>}
        </div>
      </section>
      <section className="min-w-0">
        <h2 className="text-2xl">Call it from your software</h2>
        <div className="flex gap-5 mt-3" role="group" aria-label="Language">
          {(["curl", "python"] as const).map((l) => <button key={l} aria-pressed={lang === l} className={lang === l ? "font-bold tag-mark px-1" : "btn-quiet"} onClick={() => setLang(l)}>{l === "curl" ? "curl" : "Python"}</button>)}
        </div>
        <Code>{code}</Code>
        <p className="text-soft">The reply has the values in <code className="font-mono">data</code>, and says in <code className="font-mono">review</code> which ones a person should check. <a className="btn-quiet" href="/docs" target="_blank" rel="noreferrer">API reference</a></p>
        <h2 className="text-2xl mt-10">API keys</h2>
        {fresh && <div className="mt-3"><p><span className="tag tag-mark">Copy this key now. It will not be shown again.</span></p><Code>{fresh}</Code></div>}
        <form className="flex gap-3 mt-3" onSubmit={(e) => { e.preventDefault(); act.run(async () => { const k = await api<{ key: string }>(`${base}/keys`, "POST", { name: name.trim() }); setFresh(k.key); setName(""); await keys.load(); }); }}>
          <input className="input" aria-label="What will use this key?" placeholder="What will use it? For example: accounting" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
          <button className="btn" disabled={!name.trim() || act.busy}>Create key</button>
        </form>
        {!!keys.data?.length && <ul className="mt-4">{keys.data.map((k) => (
          <li key={k.id} className="border-t border-desk py-2.5 flex flex-wrap gap-x-4"><b>{k.name}</b><code className="font-mono text-soft">{k.hint}…</code>
            <span className="text-soft ml-auto">{k.last_used ? `Used ${when(k.last_used)}` : "Never used"}</span>
            <button className="btn-quiet" aria-label={`Delete key ${k.name}`} onClick={() => { if (confirm(`Delete the key “${k.name}”? Software using it will stop working.`)) act.run(async () => { await api(`${base}/keys/${k.id}`, "DELETE"); await keys.load(); }); }}>Delete</button></li>))}</ul>}
      </section>
    </div>
  );
}
