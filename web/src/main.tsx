import { ChevronsUpDown, Files, ListChecks, Rocket, Target } from "lucide-react";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { type Project } from "./api";
import { useLoad, useRoute } from "./hooks";
import "./styles.css";
import { Logo } from "./ui";
import { Accuracy } from "./views/Accuracy";
import { Documents } from "./views/Documents";
import { Fields } from "./views/Fields";
import { Home } from "./views/Home";
import { Publish } from "./views/Publish";
import { Review } from "./views/Review";
import { Gate, SignOut } from "./views/SignIn";

const TABS = [["documents", "Documents", Files], ["fields", "Fields", ListChecks], ["accuracy", "Accuracy", Target], ["publish", "Publish", Rocket]] as const;

function App() {
  const [slug, tab = "documents", doc] = useRoute();
  const { data: project, error, load } = useLoad<Project>(slug ? `/projects/${slug}` : null);
  if (!slug) return <Home />;
  if (project && doc && tab === "documents") return <Review key={doc} project={project} id={doc} />;
  return (
    <div className="min-h-dvh flex flex-col lg:flex-row">
      <header className="bg-panel border-line max-lg:border-b lg:border-r lg:w-60 shrink-0 lg:h-dvh lg:sticky top-0 flex lg:flex-col flex-wrap items-center lg:items-stretch gap-x-4 px-4 pt-4 lg:pb-4">
        <a href="#/" className="lg:px-2" aria-label="OpenFields, all projects"><Logo /></a>
        <a href="#/" className="flex items-center gap-2 min-w-0 lg:mt-6 lg:border border-line rounded-md px-3 py-2 hover:bg-raised max-lg:ml-auto max-w-[55%] lg:max-w-none" title="Switch project">
          <span className="truncate font-medium">{project?.name ?? "…"}</span><ChevronsUpDown size={16} className="ml-auto text-soft shrink-0" aria-hidden />
        </a>
        <nav className="flex lg:flex-col gap-1 lg:mt-4 max-lg:w-full max-lg:mt-2 overflow-x-auto" aria-label="Project">
          {TABS.map(([id, name, Icon]) => (
            <a key={id} href={`#/${slug}/${id}`} aria-current={tab === id ? "page" : undefined}
              className={`flex items-center gap-3 px-3 py-2 font-medium lg:rounded-md max-lg:border-b-2 ${tab === id ? "lg:bg-raised text-ink border-act-up lg:shadow-[inset_3px_0_0_var(--color-act-up)]" : "text-soft border-transparent hover:text-ink lg:hover:bg-raised"}`}>
              <Icon size={18} aria-hidden className="max-sm:hidden" />{name}</a>
          ))}
        </nav>
        <SignOut className="max-lg:hidden mt-auto" />
        {project && <p className="hidden lg:block mt-4 [&:nth-child(4)]:mt-auto px-2 text-sm text-soft">Reads with <span className="text-ink break-all">{project.model.replace(/^\w+\//, "")}</span>, on your own machines</p>}
      </header>
      <main className="flex-1 min-w-0">
        {error && <p className="p-8">{error === "Not found" ? "This project does not exist." : error} <a className="link" href="#/">See all projects</a></p>}
        {project && (tab === "fields" ? <Fields project={project} reload={load} />
          : tab === "accuracy" ? <Accuracy project={project} />
          : tab === "publish" ? <Publish project={project} />
          : <Documents project={project} />)}
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><Gate><App /></Gate></StrictMode>);
