#!/usr/bin/env node
// team.mjs — 四档角色加载器与索引校验器（Node 18+，零依赖）。与 team.py 同构。
// 用法:
//   node team.mjs --list
//   node team.mjs --tier standard --format md
//   node team.mjs --tier release --format prompt --out team-prompt.md
//   node team.mjs --tier full --emit out/
//   node team.mjs --lint
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const MINIMAL = ["orchestrator", "req-analyst", "qt-engineer", "qa-engineer", "auditor", "archivist"];
export const STANDARD = [...MINIMAL, "interface-owner", "debugger"];
export const PACKS = {
  release: ["build-release", "security-auditor", "i18n-l10n", "ui-a11y"],
  perf: ["perf-engineer", "debugger"],
  ui: ["ui-a11y", "i18n-l10n"],
  docs: ["technical-writer", "archivist"],
  research: ["research-analyst", "req-analyst"],
  security: ["security-auditor", "auditor"],
  legacy: ["build-release", "qa-engineer", "auditor"],
};
const ALIAS = { "发布包": "release", "性能包": "perf", "界面包": "ui", "文档包": "docs", "调研包": "research", "安全包": "security", "迁移包": "legacy" };

const HEAD = /^(#{2,3})\s+(\d+(?:\.\d+)*)\.?\s+([a-z0-9][a-z0-9-]*)\s*(.*)$/;
const ROW = /^\|\s*(\d+)\s*\|\s*([a-z0-9-]+)\s*\|\s*([^|]+?)\s*\|.*?\|\s*(§[0-9.]+)\s*\|\s*$/;

function defaultRoot() {
  return path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
}
function readText(p) { return fs.readFileSync(p, "utf8"); }

export function parseRoles(text) {
  const out = {};
  let cur = null, buf = [];
  for (const line of text.split(/\r?\n/)) {
    const m = line.match(HEAD);
    if (m) {
      if (cur) cur.prompt = buf.join("\n").replace(/^\n+|\n+$/g, "");
      cur = { num: m[2], section: "§" + m[2], title: (m[4] || "").trim(), prompt: "" };
      out[m[3]] = cur;
      buf = [];
      continue;
    }
    if (cur) {
      if (!line.startsWith("    ") && line.trim() === "---") { cur.prompt = buf.join("\n").replace(/^\n+|\n+$/g, ""); cur = null; buf = []; continue; }
      if (line.startsWith("    ")) buf.push(line.slice(4));
      else if (!line.trim() && buf.length) buf.push("");
    }
  }
  if (cur) cur.prompt = buf.join("\n").replace(/^\n+|\n+$/g, "");
  return out;
}
export function parseIndex(rolesText) {
  const body = rolesText.split("## 10. 角色索引").slice(-1)[0] || "";
  const rows = [];
  for (const line of body.split(/\r?\n/)) {
    const m = line.match(ROW);
    if (m) rows.push({ n: Number(m[1]), id: m[2], tier: m[3].trim(), section: m[4] });
  }
  return rows;
}
export function resolveTier(name, roles) {
  const key = ALIAS[name.trim().toLowerCase()] || name.trim().toLowerCase();
  if (key === "minimal") return [...MINIMAL];
  if (key === "standard") return [...STANDARD];
  if (key === "full") return Object.keys(roles);
  if (PACKS[key]) return [...MINIMAL, ...PACKS[key].filter((r) => !MINIMAL.includes(r))];
  throw new Error("未知档位: " + name);
}

export function lint(rootArg) {
  const root = rootArg || defaultRoot();
  const rolesText = readText(path.join(root, "references", "roles.md"));
  const roles = parseRoles(rolesText);
  const rows = parseIndex(rolesText);
  const errs = [];
  if (rows.length !== 15) errs.push("索引应有 15 行，实际 " + rows.length + " 行");
  const seen = new Set();
  for (const r of rows) {
    if (seen.has(r.id)) errs.push("索引重复 id: " + r.id);
    seen.add(r.id);
    const got = roles[r.id];
    if (!got) { errs.push("索引里的 " + r.id + " 在 roles.md 找不到对应节"); continue; }
    if (got.section !== r.section) errs.push(r.id + ": 索引写 " + r.section + "，正文是 " + got.section);
    if (!got.prompt) errs.push(r.id + ": 正文没有可提取的 prompt 块（需 4 空格缩进）");
  }
  for (const [pid, members] of Object.entries(PACKS)) {
    for (const mid of members) if (!roles[mid]) errs.push("pack " + pid + " 引用了不存在的角色 " + mid);
  }
  for (const mid of STANDARD) if (!roles[mid]) errs.push("标准档引用了不存在的角色 " + mid);
  if (errs.length) return { code: 1, text: "LINT FAILED\n" + errs.map((e) => " - " + e).join("\n") };
  return { code: 0, text: "LINT OK: " + Object.keys(roles).length + " 个身份, " + Object.keys(PACKS).length + " 个 pack, 索引与正文一致" };
}

export function run(argv) {
  const args = [...argv];
  const opt = { format: "ids" };
  while (args.length) {
    const a = args.shift();
    if (a === "--list") opt.list = true;
    else if (a === "--lint") opt.lint = true;
    else if (a === "--root") opt.root = args.shift();
    else if (a === "--tier") opt.tier = args.shift();
    else if (a === "--format") opt.format = args.shift();
    else if (a === "--out") opt.out = args.shift();
    else if (a === "--emit") opt.emit = args.shift();
    else if (a === "--brief") opt.brief = args.shift();
    else if (a === "--help" || a === "-h") opt.help = true;
  }
  const root = opt.root || defaultRoot();
  if (opt.lint) return lint(root);
  const rolesText = readText(path.join(root, "references", "roles.md"));
  const roles = parseRoles(rolesText);
  if (opt.help || (!opt.tier && !opt.list)) {
    return { code: 1, text: "用法: node team.mjs [--list | --lint | --tier <minimal|standard|full|pack>] [--format ids|md|json|prompt] [--out FILE] [--emit DIR] [--brief FILE] [--root DIR]" };
  }
  if (opt.list) {
    const lines = ["档位:", "  minimal  = " + MINIMAL.join(", "), "  standard = minimal + " + STANDARD.slice(MINIMAL.length).join(", "), "  full     = " + Object.keys(roles).length + " 个身份", "pack:"];
    for (const [k, v] of Object.entries(PACKS)) lines.push("  " + k.padEnd(9) + "= " + v.join(", "));
    return { code: 0, text: lines.join("\n") };
  }
  let ids;
  try { ids = resolveTier(opt.tier, roles); }
  catch (e) { return { code: 1, text: e.message + "（用 --list 看可用值）" }; }
  const brief = opt.brief ? readText(opt.brief) : "";
  let text = "";
  if (opt.format === "ids") text = ids.join(",");
  else if (opt.format === "md") {
    const lines = ["| # | id | 节 | 触发/职责 |", "|---|---|---|---|"];
    ids.forEach((rid, i) => lines.push("| " + (i + 1) + " | " + rid + " | " + (roles[rid]?.section || "?") + " | " + (roles[rid]?.title || "(缺)") + " |"));
    text = lines.join("\n");
  } else if (opt.format === "json") {
    text = JSON.stringify({ tier: opt.tier, count: ids.length, roles: ids.map((r) => ({ id: r, section: roles[r]?.section, chars: (roles[r]?.prompt || "").length })) }, null, 2);
  } else {
    const parts = ids.map((rid) => {
      const pr = roles[rid]?.prompt || "";
      if (!pr) throw new Error("角色 " + rid + " 没有 prompt 块");
      return "<!-- role: " + rid + " -->\n" + pr;
    });
    text = parts.join("\n\n---\n\n");
    if (brief) text += "\n\n---\n\n## 本次任务 brief\n\n" + brief;
    if (opt.out) { fs.writeFileSync(opt.out, text + "\n", "utf8"); text = "written " + opt.out + " (" + text.length + " chars, " + ids.length + " roles)"; }
  }
  if (opt.emit) {
    fs.mkdirSync(opt.emit, { recursive: true });
    for (const rid of ids) fs.writeFileSync(path.join(opt.emit, rid + ".md"), (roles[rid]?.prompt || "") + "\n", "utf8");
    fs.writeFileSync(path.join(opt.emit, "TEAM.md"), "# 本档角色\n\n" + ids.map((r) => "- " + r).join("\n") + "\n", "utf8");
    text += "\nemitted " + ids.length + " files to " + opt.emit;
  }
  return { code: 0, text };
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  const r = run(process.argv.slice(2));
  process.stdout.write(r.text + "\n");
  process.exit(r.code);
}
