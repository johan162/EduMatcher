// Copies the shared frame from web-apps/shared into every web application.
//
//   node web-apps/shared/sync.mjs           copy
//   node web-apps/shared/sync.mjs --check   fail if a copy differs
//
// Each application is built into its image from its own directory, so it needs
// its own copy. Edit the master here, never a copy.
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const shared = dirname(fileURLToPath(import.meta.url));
const APPS = ["audit", "book", "clearing", "config", "dash", "log", "terminal", "trader"];
const FOLDERS = { shell: "src/shell", test: "test", public: "public", scripts: "scripts" };
/** Files only some applications use. */
const ONLY = { "LoginCard.tsx": ["audit", "clearing", "trader"] };

const check = process.argv.includes("--check");
const problems = [];
for (const app of APPS) {
  const web = join(shared, "..", `${app}-gui`, "apps/web");
  for (const [from, to] of Object.entries(FOLDERS)) {
    const wanted = readdirSync(join(shared, from)).filter((file) => ONLY[file]?.includes(app) ?? true);
    mkdirSync(join(web, to), { recursive: true });
    for (const file of wanted) {
      const target = join(web, to, file);
      const text = readFileSync(join(shared, from, file), "utf8");
      if (existsSync(target) && readFileSync(target, "utf8") === text) continue;
      if (check) problems.push(`${app}-gui: ${to}/${file} differs from web-apps/shared/${from}/${file}`);
      else writeFileSync(target, text);
    }
    // src/shell holds nothing but copies, so anything else there is a stray edit.
    if (from === "shell") {
      for (const file of readdirSync(join(web, to))) {
        if (!wanted.includes(file)) problems.push(`${app}-gui: ${to}/${file} is not in web-apps/shared/${from}`);
      }
    }
  }
}
if (problems.length > 0) {
  console.error(problems.join("\n"));
  if (check) console.error("Edit web-apps/shared and run: make -C web-apps shell-sync");
  process.exit(1);
}
console.log(check ? "shared frame: all copies match" : "shared frame: copied");
