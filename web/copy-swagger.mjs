// The API reference must work without internet access, so ship its files with the app.
import { copyFileSync, mkdirSync } from "node:fs";

const to = "../src/openfields/static/swagger/";
mkdirSync(to, { recursive: true });
for (const f of ["swagger-ui-bundle.js", "swagger-ui.css"]) copyFileSync(`node_modules/swagger-ui-dist/${f}`, to + f);
