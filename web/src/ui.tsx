import { type ReactNode } from "react";
import { type Models } from "./api";
import { useLoad } from "./hooks";

export const Problem = ({ children }: { children: ReactNode }) =>
  children ? <p role="alert" className="my-3"><span className="tag tag-check">{children}</span></p> : null;

export function ModelPicker({ value, onChange, id }: { value: string; onChange: (v: string) => void; id: string }) {
  const { data } = useLoad<Models>("/models");
  const names = data?.models.map((m) => m.id) ?? [];
  const all = value && !names.includes(value) ? [value, ...names] : names;
  return (
    <>
      <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        {!value && <option value="">Choose a model</option>}
        {all.map((m) => <option key={m} value={m}>{m.replace(/^\w+\//, "")}{data && !names.includes(m) ? " (not installed)" : ""}</option>)}
      </select>
      {data?.problems.map((p) => <Problem key={p}>{p}. Start it, then reload this page.</Problem>)}
      {data && !names.length && !data.problems.length && <Problem>No models installed. Run: ollama pull qwen3.5:4b</Problem>}
    </>
  );
}
