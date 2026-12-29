// Runs after the build. Adds what the app must carry with it.
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";

const to = "../src/openfields/static/";
const read = (path) => readFileSync(`node_modules/${path}`, "utf8").trim();

// The API reference must work without internet access, so ship its files with the app.
mkdirSync(to + "swagger", { recursive: true });
for (const f of ["swagger-ui-bundle.js", "swagger-ui.css"]) copyFileSync(`node_modules/swagger-ui-dist/${f}`, `${to}swagger/${f}`);

// Licences of everything bundled into the web app. A missing file stops the build.
const bundled = {
  "@fontsource-variable/ibm-plex-sans": ["LICENSE"],
  "@fontsource/ibm-plex-mono": ["LICENSE"],
  "lucide-react": ["LICENSE"],
  react: ["LICENSE"],
  "react-dom": ["LICENSE"],
  scheduler: ["LICENSE"],
  "swagger-ui-dist": ["LICENSE", "NOTICE", "swagger-ui-bundle.js.LICENSE.txt"],
  tailwindcss: ["LICENSE"],
};
const parts = Object.entries(bundled).map(([name, files]) => {
  const { version } = JSON.parse(read(`${name}/package.json`));
  return `${"=".repeat(80)}\n${name} ${version}\n${"=".repeat(80)}\n\n${files.map((f) => read(`${name}/${f}`)).join("\n\n")}\n`;
});
writeFileSync(to + "third-party-licenses.txt", `The OpenFields web app includes the following software and fonts.\n\n${parts.join("\n")}`);
