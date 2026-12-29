import { api, type DocSummary, type Evaluation, label, type Project, type Tally, when } from "../api";
import { useAction, useLoad } from "../hooks";
import { Page, Problem } from "../ui";

function Bar({ t, strong }: { t: Tally; strong?: boolean }) {
  return (
    <span className="flex items-center gap-3">
      <span className="h-2.5 flex-1 min-w-24 max-w-64 rounded-full overflow-hidden bg-raised" aria-hidden><span className={`block h-full ${strong ? "bg-done" : "bg-soft"}`} style={{ width: `${(100 * t.right) / Math.max(t.of, 1)}%` }} /></span>
      <span className="tabular-nums whitespace-nowrap">{t.right} of {t.of}</span>
    </span>
  );
}

export function Accuracy({ project }: { project: Project }) {
  const base = `/projects/${project.slug}`;
  const { data: runs, load, error } = useLoad<Evaluation[]>(`${base}/evaluations`, (v) => v.some((e) => e.status === "running"));
  const { data: docs } = useLoad<DocSummary[]>(`${base}/documents`);
  const act = useAction();
  const approved = docs?.filter((d) => d.status === "approved").length ?? 0;
  const running = runs?.find((r) => r.status === "running");
  const last = runs?.find((r) => r.result);
  const failed = runs?.[0]?.status === "failed" ? runs[0] : null;
  const gain = last?.result ? last.result.with_examples.right - last.result.plain.right : 0;
  return (
    <Page title="Accuracy" intro="Every document you approve becomes an answer key. This reads up to 30 of them again, once without help and once with your other approved documents as examples. A document never gets to see its own answers.">
      <div className="flex flex-wrap items-center gap-4">
        <button className="btn btn-main" disabled={!approved || !!running || act.busy} onClick={() => act.run(async () => { await api(`${base}/evaluations`, "POST"); await load(); })}>Measure accuracy</button>
        {running ? <span role="status" className="text-link">Reading {Math.min(running.done + 1, running.of)} of {running.of}…</span>
          : docs && <span className="text-soft">{approved ? `${approved} approved ${approved === 1 ? "document" : "documents"} to measure with` : "Approve a document first. There is nothing to compare with yet."}</span>}
      </div>
      <Problem>{act.error ?? error ?? failed?.error}</Problem>
      {last?.result && (
        <section className="mt-8">
          <p className="text-2xl font-semibold max-w-2xl leading-tight">
            {gain > 0 ? `Your corrections fixed ${gain} more ${gain === 1 ? "value" : "values"}.` : gain < 0 ? `Your corrections made ${-gain} ${gain === -1 ? "value" : "values"} worse.` : "Your corrections made no difference yet."}
          </p>
          <p className="text-soft mt-2">{last.result.documents} {last.result.documents === 1 ? "document" : "documents"}, {last.model.replace(/^\w+\//, "")}, {when(last.created)}</p>
          {last.result.documents < 10 && <p className="mt-2">With so few documents, treat this as a hint rather than a measurement.</p>}
          <div className="panel overflow-x-auto mt-5">
            <table className="table min-w-xl">
              <thead><tr><th>Field</th><th>Without examples</th><th>With your examples</th></tr></thead>
              <tbody>
                {Object.entries(last.result.plain.fields).map(([n, t]) => <tr key={n}><td>{label(n)}</td><td><Bar t={t} /></td><td><Bar strong t={last.result!.with_examples.fields[n]} /></td></tr>)}
                <tr className="font-semibold bg-raised/50"><td>All fields</td><td><Bar t={last.result.plain} /></td><td><Bar strong t={last.result.with_examples} /></td></tr>
              </tbody>
            </table>
          </div>
        </section>
      )}
    </Page>
  );
}
