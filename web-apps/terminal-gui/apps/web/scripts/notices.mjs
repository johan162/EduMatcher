// Writes dist/third-party-notices.txt: name, version and licence text of every
// production dependency of this application. Runs after `vite build`.
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const web = join(dirname(fileURLToPath(import.meta.url)), "..");
const root = join(web, "../..");

// The attribution notice of the library's NOTICE file, which its npm package leaves out.
const EXTRA = {
  "lightweight-charts":
    "TradingView Lightweight Charts™\nCopyright (c) 2025 TradingView, Inc. https://www.tradingview.com/",
};

const dirs = execFileSync("npm", ["ls", "--omit=dev", "--all", "--parseable"], { cwd: root, encoding: "utf8" })
  .split("\n")
  .filter((dir) => dir.includes("node_modules"));

const entries = new Map();
for (const dir of dirs) {
  const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
  if (!pkg.name || pkg.name.startsWith("@edumatcher/")) continue;
  const texts = readdirSync(dir)
    .filter((file) => /^(licen[sc]e|notice|copying)/i.test(file) && statSync(join(dir, file)).isFile())
    .sort()
    .map((file) => readFileSync(join(dir, file), "utf8").trim());
  if (EXTRA[pkg.name]) texts.unshift(EXTRA[pkg.name]);
  if (texts.length === 0) texts.push("The package contains no licence file.");
  const licence = typeof pkg.license === "string" ? pkg.license : "see below";
  entries.set(`${pkg.name} ${pkg.version}`, `${pkg.name} ${pkg.version}\nLicence: ${licence}\n\n${texts.join("\n\n")}`);
}
if (entries.size === 0) throw new Error("no production dependencies found: is npm ci done?");

const rule = `\n\n${"-".repeat(78)}\n\n`;
const body = [...entries].sort(([a], [b]) => a.localeCompare(b)).map(([, text]) => text);
writeFileSync(
  join(web, "dist/third-party-notices.txt"),
  `This MarketSim web application contains the following open-source software.${rule}${body.join(rule)}\n`,
);
console.log(`third-party-notices.txt: ${entries.size} packages`);
