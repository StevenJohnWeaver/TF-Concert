"""Generates Test_Concert_Vulnerability_Assessments.json and .zip

    python3 concert/workflows/build_test_assessments.py concert/workflows/Test_Concert_Vulnerability_Assessments.json

A one-block probe: runs IBM/Concert v2/Vulnerabilities/List Vulnerability
Assessments and returns the first items, so we can see the fields the Demo 2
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


blocks = [
    {"action": "comment", "value": "Read-only probe for the Demo 2 close step: lists vulnerability assessments and returns the first few."},
    {"name": "BuildBody", "function": "$list_body = JSON.parse($body_json);"},
    {"action": "system/IBM/Concert v2/Vulnerabilities/List Vulnerability Assessments", "name": "ListAssessments",
     "inputs": [{"name": "authKey", "value": "$concert_auth"}, {"name": "Body", "value": "$list_body"}]},
    {"name": "Summarize", "function":
        "let raw = $ListAssessments;\n"
        "$raw_output = (typeof raw === 'string' ? raw : JSON.stringify(raw)).slice(0, 3000);\n"
        "let r = (raw && raw.result) || {};\n"
        "if (typeof r === 'string') { try { r = JSON.parse(r); } catch (e) { r = {}; } }\n"
        "let items = r.vulnerability_assessments || [];\n"
        "$result_keys = Object.keys(r).join(', ');\n"
        "$item_count = items.length;\n"
        "$pagination = JSON.stringify(r.pagination == null ? null : r.pagination);\n"
        "$first_items = JSON.stringify(items.slice(0, 3), null, 1);\n"
        "let match = items.filter(function (a) { return String(a.cve || '') === $cve; });\n"
        "$matching_cve = JSON.stringify(match.slice(0, 3), null, 1);"},
]

variables = [
    var("concert_auth", "string", '""', inp=True, required=True, meta=CONCERT_AUTH),
    var("body_json", "string", json.dumps('{}'), inp=True, required=True),
    var("cve", "string", '""', inp=True),
    var("list_body", "object", "{}"),
    var("raw_output", "string", '""', out=True),
    var("result_keys", "string", '""', out=True),
    var("item_count", "number", "0", out=True),
    var("pagination", "string", '""', out=True),
    var("first_items", "string", '""', out=True),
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
             "updatedByUsername": "concert-demo-kit", "numberOfBlocks": 3, "version": 5,
             "description": "Read-only probe: lists Concert vulnerability assessments and returns the first items."},
    "finally": None,
}
with open(out, "w") as f:
    json.dump(flow, f, indent=2)
    f.write("\n")
zpath = os.path.splitext(out)[0] + ".zip"
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
    z.write(out, arcname=os.path.basename(out))
print("wrote", zpath)
