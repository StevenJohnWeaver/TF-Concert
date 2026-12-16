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


blocks = [
    {"action": "comment", "value": "Deletes the Concert vulnerability findings of the listed VM hosts. hosts_json: [{resource_name, resource_ip}, ...]"},
    {"name": "BuildBody", "function":
        "const hosts = JSON.parse($hosts_json);\n"
        "if (!Array.isArray(hosts) || hosts.length === 0 || hosts.length > 100) {\n"
        "    throw new Error('hosts_json must be a JSON array of 1 to 100 {resource_name, resource_ip} objects.');\n"
        "}\n"
        "const comps = hosts.map(h => ({ resource_name: String(h.resource_name || ''), resource_ip: String(h.resource_ip || '') }));\n"
        "$delete_body = { type: 'host', prune: false, components: comps };\n"
        "$hosts_cleared = comps.map(c => c.resource_name + ' (' + c.resource_ip + ')').join(', ');"},
    {"action": DELETE, "name": "DeleteHostFindings",
     "inputs": [{"name": "authKey", "value": "$concert_auth"}, {"name": "Body", "value": "$delete_body"}]},
    {"name": "Report", "function":
        "const r = $DeleteHostFindings.result;\n"
        "$response = ((typeof r === 'string' ? r : JSON.stringify(r)) || '').slice(0, 2000);\n"
        "$message = 'Deleted vulnerability findings in Concert for: ' + $hosts_cleared;"},
]

variables = [
    var("concert_auth", "string", '""', inp=True, required=True, meta=CONCERT_AUTH),
    var("hosts_json", "string", json.dumps(json.dumps(DEMO_HOSTS)), inp=True, required=True),
    var("delete_body", "object", "{}"),
    var("hosts_cleared", "string", '""', out=True),
    var("message", "string", '""', out=True),
    var("response", "string", '""', out=True),
]

out = sys.argv[1]
now = int(time.time() * 1000)
flow = {
    "name": os.path.splitext(os.path.basename(out))[0],
    "platform": "node",
    "blocks": blocks,
    "variables": variables,
    "meta": {"workerGroup": "default", "created": now, "lastUpdated": now, "layout": "flow",
             "updatedByUsername": "concert-demo-kit", "numberOfBlocks": 4, "version": 5,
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
