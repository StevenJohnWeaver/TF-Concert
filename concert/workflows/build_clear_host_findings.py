"""Generates Concert_Clear_Host_Findings.json and .zip

    python3 concert/workflows/build_clear_host_findings.py concert/workflows/Concert_Clear_Host_Findings.json

Deletes the vulnerability findings (with their assessments and tickets) of the
given VM hosts in Concert, through IBM/Concert v2's "Delete findings,
assessment and tickets related to vulnerabilities" block
(/ingestion/api/v1/vulnerabilities/delete, type "host").

Use it when a host's latest scan has no findings (a ConcertDef scan can't say
"clean", so Concert would keep the old ones), and for demo resets. The demo
hosts have fixed private IPs and Name tags (../../terraform), so the default
list matches them.
"""
import json
import os
import sys
import time
import zipfile

CONCERT_AUTH = {"authType": "IBM/ConcertAPIKey", "subType": "authentication"}
DELETE = "system/IBM/Concert v2/Vulnerabilities/Delete Findings, Assessment and Tickets Related to Vulnerabilities"
DEMO_HOSTS = [{"resource_name": "concert-demo-app-1", "resource_ip": "172.31.80.200"},
              {"resource_name": "concert-demo-app-2", "resource_ip": "172.31.0.201"}]


def var(name, typ, value, inp=False, out=False, required=False, meta=None):
    v = {"name": name, "required": required, "isInput": inp, "isOutput": out,
         "level": "INTERMEDIATE", "type": {"type": typ}, "value": value}
    if meta:
        v["meta"] = meta
    return v


# One host per call: Concert can fail a multi-host call as a whole (HTTP 500,
# "Error fetching details for the given components").
blocks = [
    {"action": "comment", "value": "Deletes the Concert vulnerability findings of the listed VM hosts, one call per host. hosts_json: [{resource_name, resource_ip}, ...]"},
    {"name": "ParseHosts", "function":
        "const hosts = JSON.parse($hosts_json);\n"
        "if (!Array.isArray(hosts) || hosts.length === 0) {\n"
        "    throw new Error('hosts_json must be a JSON array of {resource_name, resource_ip} objects.');\n"
        "}\n"
        "$host_list = hosts.map(h => ({ resource_name: String(h.resource_name || ''), resource_ip: String(h.resource_ip || '') }));\n"
        "$host_count = hosts.length;\n"
        "$host_i = 0;"},
    {"action": "while", "name": "ForEachHost", "condition": "$host_i < $host_count", "blocks": [
        {"name": "BuildBody", "function":
            "const h = $host_list[$host_i];\n"
            "$host_name = h.resource_name;\n"
            "$delete_body = { type: 'host', prune: false, components: [h] };"},
        {"action": "try", "name": "TryDelete", "try": [
            {"action": DELETE, "name": "DeleteHostFindings",
             "inputs": [{"name": "authKey", "value": "$concert_auth"}, {"name": "Body", "value": "$delete_body"}]},
            {"name": "NoteCleared", "function": "$hosts_cleared = $hosts_cleared + ($hosts_cleared ? ', ' : '') + $host_name;"},
        ], "catch": [
            {"name": "NoteFailed", "function": "$hosts_failed = $hosts_failed + ($hosts_failed ? ', ' : '') + $host_name;"},
        ]},
        {"name": "NextHost", "function": "$host_i = $host_i + 1;"},
    ]},
    {"name": "Report", "function":
        "$message = ($hosts_cleared ? 'Deleted vulnerability findings in Concert for: ' + $hosts_cleared + '.' : 'Nothing deleted.') +\n"
        "    ($hosts_failed ? ' Failed (see the log): ' + $hosts_failed + '.' : '');"},
]

variables = [
    var("concert_auth", "string", '""', inp=True, required=True, meta=CONCERT_AUTH),
    var("hosts_json", "string", json.dumps(json.dumps(DEMO_HOSTS)), inp=True, required=True),
    var("delete_body", "object", "{}"),
    var("host_list", "any", "[]"),
    var("host_count", "number", "0"),
    var("host_i", "number", "0"),
    var("host_name", "string", '""'),
    var("hosts_cleared", "string", '""', out=True),
    var("hosts_failed", "string", '""', out=True),
    var("message", "string", '""', out=True),
]

out = sys.argv[1]
now = int(time.time() * 1000)
flow = {
    "name": os.path.splitext(os.path.basename(out))[0],
    "platform": "node",
    "blocks": blocks,
    "variables": variables,
    "meta": {"workerGroup": "default", "created": now, "lastUpdated": now, "layout": "flow",
             "updatedByUsername": "concert-demo-kit", "numberOfBlocks": 10, "version": 5,
             "description": "Deletes the Concert vulnerability findings of the listed VM hosts (default: the two demo hosts)."},
    "finally": None,
}
with open(out, "w") as f:
    json.dump(flow, f, indent=2)
    f.write("\n")
zpath = os.path.splitext(out)[0] + ".zip"
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
    z.write(out, arcname=os.path.basename(out))
print("wrote", zpath)
