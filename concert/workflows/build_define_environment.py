"""Generates Concert_Define_Demo_Environment.zip: a one-block workflow that creates
the Concert environment the demo's host findings are filed under.

    python3 concert/workflows/build_define_environment.py

Concert's "Upload vulnerability scan" needs an environment, and a new instance
has none. Uses IBM -> Concert v2 -> Environment Definitions -> Define an
Environment (POST /core/api/v1/environments) with the IBM Concert API Key
authentication. The block documents {"name", "type": "<cloud>", "region", ...},
but Concert 3.1.0 rejects any "type" other than "environment" ("expected type
'environment' with a name"), and rejects fields outside the documented list
("unknown field \"bom-ref\"").
"""
import json, os, sys, time, zipfile

NAME = "Concert_Define_Demo_Environment"
out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))


def var(name, typ, value, inp=False, out=False, required=False, meta=None):
    v = {"name": name, "required": required, "isInput": inp, "isOutput": out,
         "level": "INTERMEDIATE", "type": {"type": typ}, "value": value}
    if meta:
        v["meta"] = meta
    return v


blocks = [
    {"action": "comment", "value": "Creates the environment the Concert + HCP Terraform demo files its host findings under."},
    {"action": "system/IBM/Concert v2/Environment Definitions/Define an Environment", "name": "DefineEnvironment",
     "inputs": [
         {"name": "authKey", "value": "$concert_auth"},
         {"name": "Body", "value": '{\n    "type": "environment",\n'
                                   '    "name": $environment_name,\n'
                                   '    "description": "Concert and HCP Terraform demo sandbox, AWS us-east-1",\n'
                                   '    "tags": [ { "name": "concert-demo" } ]\n}'},
     ]},
    {"action": "assign", "name": "SetResult", "variable": "$result", "value": "$DefineEnvironment.result"},
]
variables = [
    var("concert_auth", "string", '""', inp=True, required=True,
        meta={"authType": "IBM/ConcertAPIKey", "subType": "authentication"}),
    var("environment_name", "string", json.dumps("aws-sandbox-us-east-1"), inp=True, required=True),
    var("result", "any", '""', out=True),
]
now = int(time.time() * 1000)
flow = {"name": NAME, "platform": "node", "blocks": blocks, "variables": variables,
        "meta": {"workerGroup": "default", "created": now, "lastUpdated": now, "layout": "flow",
                 "updatedByUsername": "concert-demo-kit", "numberOfBlocks": len(blocks), "version": 5,
                 "description": "Creates the Concert environment for the demo's host findings (aws-sandbox-us-east-1)."},
        "finally": None}
path = os.path.join(out_dir, NAME + ".zip")
with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr(NAME + ".json", json.dumps(flow, indent=2))
print("wrote", path)
