import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { type Project } from "./api";
import { useLoad, useRoute } from "./hooks";
import "./styles.css";
import { Accuracy } from "./views/Accuracy";
import { Documents } from "./views/Documents";
import { Fields } from "./views/Fields";
import { Home } from "./views/Home";
import { Publish } from "./views/Publish";
import { Review } from "./views/Review";

const TABS = [["documents", "Documents"], ["fields", "Fields"], ["accuracy", "Accuracy"], ["publish", "Publish"]] as const;

function App() {
  const [slug, tab = "documents", doc] = useRoute();
  const { data: project, error, load } = useLoad<Project>(slug ? `/projects/${slug}` : null);
  if (!slug) return <Home />;
  return (
    <div className={`min-h-dvh flex flex-col ${doc ? "lg:h-dvh" : ""}`}>
      <header className="flex flex-wrap items-end gap-x-8 gap-y-1 px-5 pt-3 md:px-8">
        <a href="#/" className="font-bold text-lg pb-2 tag-mark px-2 self-center" aria-label="DocLoop, all projects">DocLoop</a>
        <h1 className="text-lg pb-2.5 truncate max-w-xs">{project?.name}</h1>
        <nav className="flex gap-1 md:ml-auto overflow-x-auto" aria-label="Project">
          {TABS.map(([id, name]) => (
            <a key={id} href={`#/${slug}/${id}`} aria-current={tab === id ? "page" : undefined}
              className={`px-2.5 sm:px-4 py-2.5 rounded-t-lg font-semibold ${tab === id ? "bg-paper" : "text-soft hover:text-ink"}`}>{name}</a>
          ))}
        </nav>
      </header>
      <main className="sheet flex-1 min-h-0 flex flex-col">
        {error && <p className="p-8">{error === "Not found" ? "This project does not exist." : error} <a className="btn-quiet" href="#/">See all projects</a></p>}
        {project && (doc && tab === "documents" ? <Review key={doc} project={project} id={doc} />
          : tab === "fields" ? <Fields project={project} reload={load} />
          : tab === "accuracy" ? <Accuracy project={project} />
          : tab === "publish" ? <Publish project={project} />
          : <Documents project={project} />)}
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
