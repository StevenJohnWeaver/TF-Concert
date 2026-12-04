// Minimal interpreter for Concert Workflows (Pliant) flow JSON, for offline
// testing against tests/mock_api.py. Supports the block types the kit's
// workflows use: comment, assign, function, if, while, try, and actions
// (HashiCorp Terraform blocks -> HTTP calls; Common/Sleep -> no-op).
//
//   node tests/run_workflow.mjs <flow.json> <api base url> [input=value ...]
//
// It is a test harness, not a re-implementation of Concert: it checks the
// flow's logic and expressions, not Concert's runtime.

import { readFileSync } from "node:fs";

const [flowPath, apiBase, ...pairs] = process.argv.slice(2);
const flow = JSON.parse(readFileSync(flowPath, "utf8"));

// HashiCorp Terraform blocks used by the kit's flows: method + path template.
const TF_ENDPOINTS = {
  "Workspaces/Show Workspace by Name": ["GET", "/api/v2/organizations/{organization_name}/workspaces/{name}"],
  "Workspace Variables/List Variables": ["GET", "/api/v2/workspaces/{workspace_id}/vars"],
  "Workspace Variables/Update Variables": ["PATCH", "/api/v2/workspaces/{workspace_id}/vars/{variable_id}"],
  "Runs/Create a Run": ["POST", "/api/v2/runs"],
  "Runs/Get Run Details": ["GET", "/api/v2/runs/{run_id}"],
  "Runs/Apply a Run": ["POST", "/api/v2/runs/{run_id}/actions/apply"],
  "Runs/Discard a Run": ["POST", "/api/v2/runs/{run_id}/actions/discard"],
  "Runs/List Runs in a Workspace": ["GET", "/api/v2/workspaces/{workspace_id}/runs"],
};

const G = {};
const declared = new Set();
const scope = new Proxy(G, {
  has: (_, k) => typeof k === "string" && k.startsWith("$"),
  get: (t, k) => (k === Symbol.unscopables ? undefined : t[k]),
  set: (t, k, v) => {
    if (typeof k === "string" && k.startsWith("$") && !declared.has(k) && !k.match(/^\$[A-Z]/)) {
      console.error(`WARNING: assignment to undeclared variable ${k}`);
    }
    t[k] = v;
    return true;
  },
});
const run = (code) => new Function("scope", `with (scope) { ${code} }`)(scope);
const evalExpr = (expr) => new Function("scope", `with (scope) { return (${expr}); }`)(scope);

for (const v of flow.variables) {
  declared.add("$" + v.name);
  G["$" + v.name] = evalExpr(v.value);
}
for (const p of pairs) {
  const i = p.indexOf("=");
  const k = "$" + p.slice(0, i), raw = p.slice(i + 1);
  if (!declared.has(k)) throw new Error(`unknown input ${k}`);
  G[k] = typeof G[k] === "number" ? Number(raw) : raw;
}

const trace = [];
let steps = 0;

// GitHub blocks (mock serves them under /gh) and Concert Action Insights.
const GH_ENDPOINTS = {
  "Repos/Get Branch": ["GET", "/gh/repos/{owner}/{repo}/branches/{branch}"],
  "Git/Create Ref": ["POST", "/gh/repos/{owner}/{repo}/git/refs"],
  "Repos/Get Content": ["GET", "/gh/repos/{owner}/{repo}/contents/{path}", ["ref"]],
  "Repos/Create Or Update File Contents": ["PUT", "/gh/repos/{owner}/{repo}/contents/{path}"],
  "Pulls/Create": ["POST", "/gh/repos/{owner}/{repo}/pulls"],
  "Repos/Get Combined Status For Ref": ["GET", "/gh/repos/{owner}/{repo}/commits/{ref}/status"],
  "Pulls/Get": ["GET", "/gh/repos/{owner}/{repo}/pulls/{pull_number}"],
  "Pulls/Merge": ["PUT", "/gh/repos/{owner}/{repo}/pulls/{pull_number}/merge"],
};
const IBM_ENDPOINTS = {
  "Concert v2/Action Insights/Update Existing Action": ["PATCH", "/ingestion/api/v1/actions"],
};

async function action(b) {
  const inputs = {};
  for (const i of b.inputs || []) inputs[i.name] = evalExpr(i.value);
  if (b.action === "system/Common/Sleep") return null;
  if (b.action === "system/Common/String/Base64 Decode") return Buffer.from(String(inputs.str), "base64").toString("utf8");
  if (b.action === "system/Common/String/Base64 Encode") return Buffer.from(String(inputs.str), "utf8").toString("base64");
  let spec, m;
  if ((m = b.action.match(/^system\/HashiCorp\/Terraform\/(.+)$/))) spec = TF_ENDPOINTS[m[1]];
  else if ((m = b.action.match(/^system\/Github\/(.+)$/))) spec = GH_ENDPOINTS[m[1]];
  else if ((m = b.action.match(/^system\/IBM\/(.+)$/))) spec = IBM_ENDPOINTS[m[1]];
  if (!spec) throw new Error(`unsupported action ${b.action}`);
  const [method, tmpl, queryKeys = []] = spec;
  const used = new Set(["authKey", "body", "Body"]);
  let path = tmpl.replace(/\{(\w+)\}/g, (_, k) => {
    used.add(k);
    if (inputs[k] === undefined || inputs[k] === "") throw new Error(`${b.name}: missing input ${k}`);
    return k === "path" ? encodeURI(String(inputs[k])) : encodeURIComponent(inputs[k]);
  });
  // query parameters: explicit ones, and HashiCorp-style "search_commit_" -> search[commit]
  const q = [];
  for (const [k, v] of Object.entries(inputs)) {
    if (used.has(k) || v === undefined || v === "") continue;
    if (queryKeys.includes(k)) q.push(`${k}=${encodeURI(String(v))}`);
    else if (k.endsWith("_")) { const s = k.slice(0, -1); const i = s.indexOf("_"); q.push(encodeURIComponent(`${s.slice(0, i)}[${s.slice(i + 1)}]`) + "=" + encodeURIComponent(v)); }
  }
  if (q.length) path += "?" + q.join("&");
  if (inputs.authKey === undefined || inputs.authKey === "") throw new Error(`${b.name}: authKey is empty`);
  const res = await fetch(apiBase + path, {
    method,
    headers: { Authorization: "Bearer mock", "Content-Type": "application/vnd.api+json" },
    body: (inputs.body || inputs.Body) ? JSON.stringify(inputs.body || inputs.Body) : undefined,
  });
  const text = await res.text();
  trace.push(`${b.name}: ${method} ${path} -> ${res.status}`);
  if (res.status >= 400) throw new Error(`${b.name}: HTTP ${res.status} ${text.slice(0, 120)}`);
  return text ? JSON.parse(text) : {};
}

async function exec(blocks) {
  for (const b of blocks) {
    if (++steps > 20000) throw new Error("too many steps (infinite loop?)");
    if (b.action === "comment") continue;
    if (b.action === "assign") { G[b.variable] = evalExpr(b.value); continue; }
    if (b.function !== undefined) { run(b.function); continue; }
    if (b.action === "if") { await exec(evalExpr(b.condition) ? b.then : b.else || []); continue; }
    if (b.action === "while") { while (evalExpr(b.condition)) { await exec(b.blocks); if (++steps > 20000) throw new Error("loop never ends"); } continue; }
    if (b.action === "try") {
      try { await exec(b.try); } catch (e) { trace.push(`${b.name}: caught ${e.message.slice(0, 60)}`); await exec(b.catch || []); }
      continue;
    }
    if (b.action) { G["$" + b.name] = { result: await action(b) }; continue; }
    throw new Error(`unknown block ${JSON.stringify(b).slice(0, 80)}`);
  }
}

try {
  await exec(flow.blocks);
  const out = {};
  for (const v of flow.variables) if (v.isOutput) out[v.name] = G["$" + v.name];
  console.log(JSON.stringify({ ok: true, outputs: out, calls: trace }, null, 2));
} catch (e) {
  console.log(JSON.stringify({ ok: false, error: e.message, calls: trace }, null, 2));
  process.exitCode = 1;
}
