import { Eye, EyeOff, LogOut } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { api, SIGNED_OUT } from "../api";
import { useAction, useLoad } from "../hooks";
import { Logo, Problem } from "../ui";

type Session = { required: boolean; signed_in: boolean };

/** Shows the app once we know who is asking. If a session ends midway, the form covers the app, so unsaved work stays. */
export function Gate({ children }: { children: ReactNode }) {
  const { data, error, load } = useLoad<Session>("/session");
  const [ended, setEnded] = useState(false);
  useEffect(() => {
    const on = () => setEnded(true);
    addEventListener(SIGNED_OUT, on);
    return () => removeEventListener(SIGNED_OUT, on);
  }, []);
  if (error) return <div className="p-8 max-w-xl"><Problem>{error}</Problem><button className="btn" onClick={load}>Try again</button></div>;
  if (!data) return null;
  if (!data.signed_in) return <SignIn onDone={load} />;
  return (
    <>
      <div inert={ended}>{children}</div>
      {ended && <div className="fixed inset-0 z-50 overflow-auto bg-ground"><SignIn again onDone={() => setEnded(false)} /></div>}
    </>
  );
}

function SignIn({ onDone, again }: { onDone: () => void; again?: boolean }) {
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const act = useAction();
  return (
    <main className="min-h-dvh grid place-items-center px-4 py-10">
      <div className="w-full max-w-sm">
        <Logo />
        <form className="panel p-6 mt-6" onSubmit={(e) => { e.preventDefault(); act.run(async () => { await api("/session", "POST", { password }); onDone(); }); }}>
          <h1 className="text-xl">{again ? "Sign in again" : "Sign in"}</h1>
          {again && <p className="text-soft mt-1">Your session ended. Anything you had not saved is still here.</p>}
          <input type="text" name="username" autoComplete="username" value="openfields" readOnly hidden />
          <label className="block text-soft mt-5 mb-1" htmlFor="password">Password</label>
          <div className="relative">
            <input id="password" className="input pr-11!" type={show ? "text" : "password"} autoComplete="current-password" autoFocus required value={password}
              aria-invalid={!!act.error} onChange={(e) => setPassword(e.target.value)} />
            <button type="button" className="btn-icon absolute right-1 top-1" aria-label={show ? "Hide password" : "Show password"} title={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)}>
              {show ? <EyeOff size={18} aria-hidden /> : <Eye size={18} aria-hidden />}</button>
          </div>
          <Problem>{act.error}</Problem>
          <button className="btn btn-main w-full mt-5" disabled={act.busy || !password}>{act.busy ? "Signing in…" : "Sign in"}</button>
        </form>
        <p className="text-sm text-soft mt-4">The password is the value of <code className="font-mono text-ink">OPENFIELDS_PASSWORD</code>. If you run OpenFields with Docker, it is in the <code className="font-mono text-ink">.env</code> file beside <code className="font-mono text-ink">compose.yaml</code>.</p>
      </div>
    </main>
  );
}

/** Only there when a password is in use. */
export function SignOut({ className = "" }: { className?: string }) {
  const { data } = useLoad<Session>("/session");
  const act = useAction();
  if (!data?.required) return null;
  return (
    <button className={`inline-flex items-center gap-2 rounded-md px-3 py-2 font-medium text-soft hover:text-ink hover:bg-raised ${className}`} disabled={act.busy}
      onClick={() => act.run(async () => { await api("/session", "DELETE"); location.reload(); })}><LogOut size={18} aria-hidden />Sign out</button>
  );
}
