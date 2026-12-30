// PDF.js loads its worker, fonts and image decoders while it runs, so the website must offer them as files.
// Runs before "npm run dev" and "npm run build", so they always match the installed version.
import { cpSync, rmSync } from "node:fs";

const from = "node_modules/pdfjs-dist";
const to = "public/pdfjs";

rmSync(to, { recursive: true, force: true });
cpSync(`${from}/build/pdf.worker.min.mjs`, `${to}/pdf.worker.min.mjs`);
for (const folder of ["cmaps", "standard_fonts", "wasm", "iccs"]) {
  cpSync(`${from}/${folder}`, `${to}/${folder}`, { recursive: true });
}
