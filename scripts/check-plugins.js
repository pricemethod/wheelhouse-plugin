#!/usr/bin/env node
// Release check for this marketplace. Catches the problems that stop a plugin from
// installing or a skill from loading, plus cross-file drift. Node standard library only.
//
//   node scripts/check-plugins.js
//
// Exit code 1 on any ERROR; WARN lines don't fail the run. Run it before every commit
// that touches a plugin (AGENTS.md, "Releasing a change", step 3).
'use strict';
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const ROOT = path.resolve(__dirname, '..');
const PLUGINS = ['wheelhouse-skills', 'project-method'];
const DESC_MAX = 1024;   // Claude app rejects a plugin whose SKILL.md description is longer
const DESC_WARN = 1000;  // leave headroom so a small edit doesn't break the install
const NAME_MAX = 64;

let errors = 0, warns = 0;
const err = (m) => { errors++; console.log('ERROR ' + m); };
const warn = (m) => { warns++; console.log('WARN  ' + m); };
const rel = (p) => path.relative(ROOT, p).replace(/\\/g, '/');
const read = (p) => fs.readFileSync(p, 'utf8').replace(/\r\n/g, '\n');
const readJson = (p) => {
  try { return JSON.parse(read(p)); } catch (e) { err(`${rel(p)}: invalid JSON (${e.message})`); return null; }
};
const walk = (dir, out = []) => {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.name === '__pycache__' || e.name.startsWith('.git')) continue;
    const p = path.join(dir, e.name);
    e.isDirectory() ? walk(p, out) : out.push(p);
  }
  return out;
};

// ---- frontmatter: a small YAML subset, strict enough to catch what breaks loading ----
function parseScalar(raw, where) {
  const v = raw.trim();
  if (v.startsWith('"')) {
    try { return JSON.parse(v); } catch { err(`${where}: double-quoted value does not parse (check escapes and the closing quote)`); return null; }
  }
  if (v.startsWith("'")) {
    if (!/^'(?:[^']|'')*'$/.test(v)) { err(`${where}: single-quoted value does not parse`); return null; }
    return v.slice(1, -1).replace(/''/g, "'");
  }
  if (/^[\[{&*!%@`|>]/.test(v)) { err(`${where}: plain value starts with a YAML indicator; quote it`); return null; }
  if (/: /.test(v) || / #/.test(v)) { err(`${where}: plain value contains ": " or " #", which YAML misreads; quote it`); return null; }
  return v;
}
function frontmatter(file) {
  const t = read(file);
  const m = t.match(/^---\n([\s\S]*?)\n---(\n|$)/);
  if (!m) { err(`${rel(file)}: no YAML frontmatter (--- ... ---) at the top`); return null; }
  const fm = {}; const lines = m[1].split('\n');
  for (let i = 0; i < lines.length; i++) {
    const km = lines[i].match(/^([A-Za-z0-9_-]+):(.*)$/);
    if (!km) continue;
    const [, key, rest] = km;
    if (/^\s*[>|][-+]?\s*$/.test(rest)) {           // block scalar
      const body = [];
      while (i + 1 < lines.length && (/^\s+\S/.test(lines[i + 1]) || lines[i + 1] === '')) body.push(lines[++i].trim());
      fm[key] = rest.includes('|') ? body.join('\n') : body.join(' ').trim();
    } else if (rest.trim() === '') {
      fm[key] = {};                                     // nested mapping (e.g. metadata:)
      while (i + 1 < lines.length && /^\s+/.test(lines[i + 1])) i++;
    } else {
      fm[key] = parseScalar(rest, `${rel(file)} ${key}`);
    }
  }
  return fm;
}

// ---- 1. skills ----
const skillNames = new Set();
for (const plugin of PLUGINS) {
  const dir = path.join(ROOT, plugin, 'skills');
  if (!fs.existsSync(dir)) { err(`${plugin}: no skills/ folder`); continue; }
  for (const name of fs.readdirSync(dir)) {
    const sd = path.join(dir, name);
    if (!fs.statSync(sd).isDirectory()) continue;
    const f = path.join(sd, 'SKILL.md');
    if (!fs.existsSync(f)) { err(`${rel(sd)}: missing SKILL.md`); continue; }
    skillNames.add(name);
    const fm = frontmatter(f); if (!fm) continue;
    if (typeof fm.name !== 'string' || !fm.name) err(`${rel(f)}: missing name`);
    else {
      if (fm.name !== name) err(`${rel(f)}: name "${fm.name}" does not match folder "${name}"`);
      if (fm.name.length > NAME_MAX) err(`${rel(f)}: name is ${fm.name.length} characters (max ${NAME_MAX})`);
    }
    if (typeof fm.description !== 'string' || !fm.description) { err(`${rel(f)}: missing description`); continue; }
    const n = [...fm.description].length;
    if (n > DESC_MAX) err(`${rel(f)}: description is ${n} characters (max ${DESC_MAX}; the Claude app refuses the plugin)`);
    else if (n > DESC_WARN) warn(`${rel(f)}: description is ${n} characters (aim for under ${DESC_WARN})`);
  }
}

// ---- 2. manifests: valid JSON, versions in step ----
const versions = {};
const note = (plugin, where, v) => { (versions[plugin] = versions[plugin] || []).push([where, v]); };
for (const mp of ['.claude-plugin/marketplace.json', '.agents/plugins/marketplace.json', '.cursor-plugin/marketplace.json']) {
  const j = readJson(path.join(ROOT, mp)); if (!j) continue;
  for (const p of j.plugins || []) if (PLUGINS.includes(p.name)) note(p.name, mp, p.version);
}
for (const plugin of PLUGINS) {
  for (const k of ['.claude-plugin', '.codex-plugin', '.cursor-plugin']) {
    const f = path.join(ROOT, plugin, k, 'plugin.json');
    if (!fs.existsSync(f)) continue;
    const j = readJson(f); if (j) note(plugin, rel(f), j.version);
  }
  const top = path.join(ROOT, plugin, 'SKILL.md');
  if (fs.existsSync(top)) {
    const m = read(top).match(/^\s+version:\s*"?([0-9][^"\s]*)"?/m);
    if (m) note(plugin, rel(top), m[1]);
  }
  if (plugin === 'project-method') {
    const m = read(path.join(ROOT, plugin, 'README.md')).match(/(\d+\.\d+\.\d+)\s*\.?\s*$/);
    if (m) note(plugin, `${plugin}/README.md`, m[1]);
  }
  for (const f of walk(path.join(ROOT, plugin)).filter((p) => p.endsWith('.json'))) readJson(f);
  const vs = versions[plugin] || [];
  const distinct = [...new Set(vs.map(([, v]) => v))];
  if (distinct.length > 1) err(`${plugin}: versions differ: ${vs.map(([w, v]) => `${w}=${v}`).join(', ')}`);
  else console.log(`ok    ${plugin} ${distinct[0]} (${vs.length} places)`);
}

// ---- 3. hand-offs name real skills; tool names exist in the API ----
const wsFiles = walk(path.join(ROOT, 'wheelhouse-skills')).filter((p) => /\.(md|py|js|html)$/.test(p));
for (const f of wsFiles) {
  const t = read(f);
  for (const m of t.matchAll(/\b((?:MCP|xContext)-[a-z0-9]+(?:-[a-z0-9]+)+)\b/g)) {
    if (!skillNames.has(m[1])) err(`${rel(f)}: refers to skill "${m[1]}", which does not exist`);
  }
}
const snapDir = path.join(ROOT, 'maintenance', 'api-snapshots');
if (fs.existsSync(snapDir)) {
  const latest = fs.readdirSync(snapDir).filter((x) => /^\d{4}-\d{2}-\d{2}\.json$/.test(x)).sort().pop();
  if (latest) {
    const ops = new Set(Object.keys(JSON.parse(read(path.join(snapDir, latest))).operations || {}));
    const seen = new Set();
    for (const f of wsFiles) for (const m of read(f).matchAll(/\bwheelhouse_(rm[A-Za-z]+)\b/g)) {
      if (!ops.has(m[1]) && !seen.has(m[1])) { seen.add(m[1]); err(`${rel(f)}: tool wheelhouse_${m[1]} is not an operation in ${latest}`); }
    }
  }
} else warn('no maintenance/api-snapshots folder: tool names not checked against the API');

// ---- 4. shared blocks stay identical ----
const blocks = {};
for (const f of wsFiles) {
  const m = read(f).match(/# --- HOLIDAYS START[\s\S]*?# --- HOLIDAYS END ---/);
  if (m) (blocks[m[0]] = blocks[m[0]] || []).push(rel(f));
}
const variants = Object.values(blocks);
if (variants.length > 1) err(`holiday table copies differ:\n  ${variants.map((v) => v.join(', ')).join('\n  ')}`);
else if (variants.length) console.log(`ok    holiday table identical in ${variants[0].length} files`);

// ---- 5. scripts compile ----
const py = ['py', 'python3', 'python'].find((c) => { try { execFileSync(c, ['--version'], { stdio: 'ignore' }); return true; } catch { return false; } });
const pyFiles = walk(path.join(ROOT, 'wheelhouse-skills')).filter((p) => p.endsWith('.py'));
if (!py) warn('no Python found: .py files not compiled');
else for (const f of pyFiles) {
  const src = read(f);
  // Sandbox blocks use top-level await; compile those inside an async function.
  const code = /\bawait\b|^return\b/m.test(src)
    ? 'async def __block__():\n' + src.split('\n').map((l) => '    ' + l).join('\n') + '\n'
    : src;
  try {
    execFileSync(py, ['-I', '-c', 'import sys;compile(sys.stdin.buffer.read().decode("utf-8"),sys.argv[1],"exec")', rel(f)], { input: code, stdio: ['pipe', 'ignore', 'pipe'] });
  } catch (e) { err(`${rel(f)}: does not compile: ${String(e.stderr).trim().split('\n').pop()}`); }
}

console.log(`\n${errors} error(s), ${warns} warning(s)`);
process.exit(errors ? 1 : 0);
