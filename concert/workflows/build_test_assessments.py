"""Generates Test_Concert_Vulnerability_Assessments.json and .zip

    python3 concert/workflows/build_test_assessments.py concert/workflows/Test_Concert_Vulnerability_Assessments.json

A probe: runs Environment Definitions/Get All Runtimes of an Environment and
Get CVEs for the Runtime and returns what they give, so we can see the fields the Demo 2
"close the finding" step will use. Read-only: it changes nothing in Concert.
"""
import json
import os
import sys
import time
import zipfile

CONCERT_AUTH = {"authType": "IBM/ConcertAPIKey", "subType": "authentication"}


def var(name, typ, value, inp=False, out=False, required=False, meta=None):
    v = {"name": name, "required": required, "isInput": inp, "isOutput": out,
         "level": "INTERMEDIATE", "type": {"type": typ}, "value": value}
    if meta:
        v["meta"] = meta
    return v


ENV = "system/IBM/Concert v2/Environment Definitions"


def dump(expr):
    return "(function (x) { return (typeof x === 'string' ? x : JSON.stringify(x)).slice(0, 3000); })(" + expr + ")"


blocks = [
    {"action": "comment", "value": "Read-only probe for the Demo 2 close step: lists an environment's runtimes (hosts) and one runtime's CVEs."},
    {"action": "if", "name": "IfEnvironment", "condition": "$environment_id !== ''", "then": [
        {"action": f"{ENV}/Get All Runtimes of an Environment", "name": "GetRuntimes",
         "inputs": [{"name": "authKey", "value": "$concert_auth"}, {"name": "environment_id", "value": "$environment_id"}]},
        {"name": "DumpRuntimes", "function": "$raw_runtimes = " + dump("$GetRuntimes") + ";"},
    ], "else": []},
    {"action": f"{ENV}/Get CVEs for the Runtime", "name": "GetRuntimeCves",
     "inputs": [{"name": "authKey", "value": "$concert_auth"}, {"name": "runtime_id", "value": "$runtime_id"}]},
    {"name": "Summarize", "function":
        "$raw_cves = " + dump("$GetRuntimeCves") + ";\n"
        "let r = $GetRuntimeCves && $GetRuntimeCves.result;\n"
        "if (typeof r === 'string') { try { r = JSON.parse(r); } catch (e) { r = null; } }\n"
        "let items = [];\n"
        "if (Array.isArray(r)) items = r;\n"
        "else if (r) { for (let k in r) { if (Array.isArray(r[k])) { items = r[k]; $list_field = k; break; } } }\n"
        "$item_count = items.length;\n"
        "$first_item = JSON.stringify(items[0] || null, null, 1);\n"
        "$matching_cve = JSON.stringify(items.filter(function (a) { return JSON.stringify(a).indexOf($cve) >= 0; }).slice(0, 2), null, 1);"},
]

variables = [
    var("concert_auth", "string", '""', inp=True, required=True, meta=CONCERT_AUTH),
    var("runtime_id", "string", json.dumps("41d034bc-a74a-4a9f-94a0-d39a0694d964"), inp=True, required=True),
    var("environment_id", "string", '""', inp=True),
    var("cve", "string", json.dumps("CVE-2026-138854"), inp=True),
    var("raw_runtimes", "string", '""', out=True),
    var("raw_cves", "string", '""', out=True),
    var("list_field", "string", '""', out=True),
    var("item_count", "number", "0", out=True),
    var("first_item", "string", '""', out=True),
    var("matching_cve", "string", '""', out=True),
]

out = sys.argv[1]
now = int(time.time() * 1000)
flow = {
    "name": os.path.splitext(os.path.basename(out))[0],
    "platform": "node",
    "blocks": blocks,
    "variables": variables,
    "meta": {"workerGroup": "default", "created": now, "lastUpdated": now, "layout": "flow",
             "updatedByUsername": "concert-demo-kit", "numberOfBlocks": 6, "version": 5,
             "description": "Read-only probe: lists an environment's runtimes and one runtime's CVEs."},
    "finally": None,
}
with open(out, "w") as f:
    json.dump(flow, f, indent=2)
    f.write("\n")
zpath = os.path.splitext(out)[0] + ".zip"
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
    z.write(out, arcname=os.path.basename(out))
print("wrote", zpath)
