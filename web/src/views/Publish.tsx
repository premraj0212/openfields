import { Check, Copy, Download, Trash2 } from "lucide-react";
import { useState } from "react";
import { api, type DocSummary, type Key, type Project, type Version, when } from "../api";
import { useAction, useLoad } from "../hooks";
import { Page, Problem } from "../ui";

function Code({ children }: { children: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="relative bg-ground border border-line rounded-md my-3">
      <pre className="whitespace-pre-wrap break-words p-4 pt-12 font-mono text-[0.85rem] leading-relaxed">{children}</pre>
      <button className="btn absolute top-2 right-2 px-2.5! py-1! text-sm" onClick={async () => { await navigator.clipboard.writeText(children); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>{copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}{copied ? "Copied" : "Copy"}</button>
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
    <Page title="Publish" intro="Publishing freezes the fields, the instructions and the choice of model. You can keep editing without changing what your software gets back.">
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2 items-start">
      <div className="grid gap-6 min-w-0">
      <section className="panel p-5 min-w-0">
        <h2 className="text-lg flex items-center gap-2.5">{live ? <><span className="size-2.5 rounded-full bg-done" aria-hidden />{`Version ${live.number} is live`}</> : "Not published yet"}</h2>
        <label className={`flex gap-3 items-start mt-4 ${approved ? "" : "opacity-50"}`}>
          <input type="checkbox" className="accent-act-up size-4 mt-1 shrink-0" checked={examples && approved > 0} disabled={!approved} onChange={(e) => setExamples(e.target.checked)} />
          <span><span className="font-medium">Learn from {approved || "your"} approved {approved === 1 ? "document" : "documents"}</span><span className="block text-soft">Copies of them are stored in the version. To keep them private, callers only get values found in their own document.</span></span>
        </label>
        <button className="btn btn-main mt-5" disabled={act.busy} onClick={() => act.run(async () => { await api(`${base}/versions`, "POST", { examples }); await versions.load(); })}>{live ? "Publish a new version" : "Publish"}</button>
        <Problem>{act.error ?? versions.error}</Problem>
        {!!versions.data?.length && (
          <div className="overflow-x-auto mt-5 -mx-5 -mb-5 border-t border-line"><table className="table"><thead><tr><th>Version</th><th>Published</th><th>Examples</th><th /></tr></thead>
            <tbody>{versions.data.map((v) => (
              <tr key={v.number}><td><b>{v.number}</b></td><td><span className="whitespace-nowrap">{when(v.created)}</span><span className="block text-sm text-soft break-all">{v.model.replace(/^\w+\//, "")}</span></td><td>{v.examples}</td>
                <td className="text-right">{v.active ? <span className="pill bg-done-soft text-done">Live</span> : <button className="link" onClick={() => act.run(async () => { await api(`${base}/versions/${v.number}/activate`, "POST"); await versions.load(); })}>Make live</button>}</td></tr>))}
            </tbody></table></div>
        )}
      </section>
      <section className="panel p-5 min-w-0">
          <h2 className="text-lg">Fine-tune your own model</h2>
          <p className="text-soft mt-1">Download approved documents as chat-format training data for a fine-tuning tool. Serve the tuned model with any OpenAI-compatible server and choose it under Fields.</p>
          {approved ? <p className="mt-4"><a className="btn" href={`/api${base}/export`} download><Download size={16} aria-hidden />Download training data</a><span className="block mt-2 text-sm text-wait">The file contains the full text of your documents.</span></p>
            : <p className="mt-3">Approve a document to create some.</p>}
      </section>
      </div>
      <div className="grid gap-6 min-w-0">
      <section className="panel p-5 min-w-0">
        <h2 className="text-lg">Call it from your software</h2>
        <div className="flex gap-1 mt-3" role="group" aria-label="Language">
          {(["curl", "python"] as const).map((l) => <button key={l} aria-pressed={lang === l} className={`px-3 py-1 rounded-md font-medium ${lang === l ? "bg-raised" : "text-soft hover:text-ink"}`} onClick={() => setLang(l)}>{l === "curl" ? "curl" : "Python"}</button>)}
        </div>
        <Code>{code}</Code>
        <p className="text-soft">The reply has the values in <code className="font-mono">data</code>, and says in <code className="font-mono">review</code> which ones a person should check. <a className="link" href="/docs" target="_blank" rel="noreferrer">API reference</a></p>
        </section>
      <section className="panel p-5 min-w-0">
        <h2 className="text-lg">API keys</h2>
        {fresh && <div className="mt-3"><p className="text-wait font-medium">Copy this key now. It will not be shown again.</p><Code>{fresh}</Code></div>}
        <form className="flex gap-3 mt-3" onSubmit={(e) => { e.preventDefault(); act.run(async () => { const k = await api<{ key: string }>(`${base}/keys`, "POST", { name: name.trim() }); setFresh(k.key); setName(""); await keys.load(); }); }}>
          <input className="input" aria-label="What will use this key?" placeholder="What will use it? For example: accounting" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
          <button className="btn" disabled={!name.trim() || act.busy}>Create key</button>
        </form>
        {!!keys.data?.length && <ul className="mt-4">{keys.data.map((k) => (
          <li key={k.id} className="border-t border-line py-2 flex flex-wrap items-center gap-x-4"><span className="font-medium">{k.name}</span><code className="font-mono text-soft">{k.hint}…</code>
            <span className="text-soft ml-auto">{k.last_used ? `Used ${when(k.last_used)}` : "Never used"}</span>
            <button className="btn-icon" title="Delete" aria-label={`Delete key ${k.name}`} onClick={() => { if (confirm(`Delete the key “${k.name}”? Software using it will stop working.`)) act.run(async () => { await api(`${base}/keys/${k.id}`, "DELETE"); await keys.load(); }); }}><Trash2 size={16} aria-hidden /></button></li>))}</ul>}
      </section>
      </div>
      </div>
    </Page>
  );
}
