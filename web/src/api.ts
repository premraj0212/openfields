export type FieldType = "text" | "number" | "date" | "boolean" | "list";
export type FieldDef = { name: string; type: FieldType; description: string; required: boolean; columns: FieldDef[] };
export type Project = { id: string; slug: string; name: string; model: string; fields: FieldDef[]; documents?: number; approved?: number; waiting?: number };
export type Status = "queued" | "processing" | "review" | "approved" | "failed";
export type DocSummary = { id: string; filename: string; status: Status; error: string | null; created: string; flagged: number; values: Record<string, Value> };
export type Line = { text: string; box: [number, number, number, number]; page: number };
export type Value = string | number | boolean | null | Record<string, string | number | boolean | null>[];
export type Doc = DocSummary & {
  data: Record<string, Value> | null; predicted: Record<string, Value> | null;
  fields: Record<string, { value: Value; lines: number[]; reasons: string[] }>;
  warnings: string[]; lines: Line[]; pages: number;
};
export type Tally = { right: number; of: number };
export type Score = Tally & { fields: Record<string, Tally> };
export type Evaluation = { id: string; model: string; status: string; error: string | null; created: string; done: number; of: number; result: null | { documents: number; plain: Score; with_examples: Score } };
export type Version = { number: number; active: boolean; created: string; model: string; fields: string[]; examples: number };
export type Key = { id: string; name: string; hint: string; created: string; last_used: string | null };
export type Models = { models: { id: string }[]; problems: string[] };

/** Sent to the window when the server no longer knows us. */
export const SIGNED_OUT = "openfields:signed-out";

export async function api<T = void>(path: string, method = "GET", body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  const r = await fetch(`/api${path}`, {
    method,
    headers: { "X-OpenFields": "1", ...(body && !form ? { "Content-Type": "application/json" } : {}) },
    body: form ? body : body ? JSON.stringify(body) : undefined,
  }).catch(() => { throw new Error("OpenFields is not answering. Check that it is still running."); });
  if (!r.ok) {
    if (r.status === 401 && path !== "/session") dispatchEvent(new Event(SIGNED_OUT));
    const detail = (await r.json().catch(() => null))?.detail;
    const first = Array.isArray(detail) ? `${detail[0].loc?.slice(1).join(" ")}: ${detail[0].msg}` : detail;
    throw new Error(first || `Something went wrong (${r.status})`);
  }
  return r.status === 204 || r.headers.get("content-length") === "0" ? (undefined as T) : r.json().catch(() => undefined);
}

export const label = (name: string) => { const s = name.replaceAll("_", " "); return s[0].toUpperCase() + s.slice(1); };
export const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
