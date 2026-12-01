"""In-memory mock of the HCP Terraform and GitHub endpoints the demo uses.

Lets you rehearse scripts/demo1.sh and scripts/demo2.sh with no accounts:

    python3 tests/mock_api.py 8765 &
    TFC_ADDR=http://localhost:8765 GITHUB_API=http://localhost:8765/gh ...

It is deliberately simple: runs advance one status per poll, and the two
demo policies are applied to the values the run would use. It is not a
faithful model of either API beyond the fields the scripts read.
"""

import base64
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ORG, WS, WS_ID = "demo-org", "concert-demo-app", "ws-demo1234"
REPO, BRANCH = "acme/concert-hcp-terraform-demo", "main"
ALLOWED_TYPES = {"t3.micro", "t3.small", "t3.medium"}
APPROVED_AMIS = {"ami-patched"}

S = {
    "vars": {"var-it": {"key": "instance_type", "value": "t3.micro"},
             "var-auth": {"key": "TFC_AWS_PROVIDER_AUTH", "value": "true"}},
    "runs": {},  # id -> dict
    "order": [],
    "n": 0,
    "applied": {"instance_type": "t3.micro", "ami": "ami-vulnerable"},
    "refs": {BRANCH: "sha-base"},
    "files": {("sha-base", "terraform/terraform.tfvars"): '# demo\nami_id = "ami-vulnerable"\n'},
    "commits": {"sha-base": {"parent": None}},
    "pulls": {},
    "statuses": {},
}


def tfvars_ami(sha):
    text = S["files"][(sha, "terraform/terraform.tfvars")]
    for line in text.splitlines():
        if line.strip().startswith("ami_id"):
            return line.split('"')[1]


def new_id(prefix):
    S["n"] += 1
    return f"{prefix}-{S['n']:04d}"


def make_run(message, commit_sha):
    rid = new_id("run")
    itype = S["vars"]["var-it"]["value"]
    ami = tfvars_ami(commit_sha)
    failures = []
    if itype not in ALLOWED_TYPES:
        failures.append(("restrict-instance-types", f"aws_instance.app requests {itype}"))
    if ami != S["applied"]["ami"] and ami not in APPROVED_AMIS:
        failures.append(("approved-amis", f"aws_instance.app would use unapproved {ami}"))
    changes = itype != S["applied"]["instance_type"] or ami != S["applied"]["ami"]
    S["runs"][rid] = dict(id=rid, message=message, sha=commit_sha, itype=itype, ami=ami,
                          failures=failures, changes=changes, step=0, status="pending",
                          confirmed=False, discarded=False)
    S["order"].insert(0, rid)
    return rid


def advance(r):
    """Move a run one status forward per poll."""
    if r["status"] in ("applied", "errored", "discarded", "planned_and_finished"):
        return
    seq = ["pending", "planning", "planned", "post_plan_running"]
    if r["status"] in seq[:-1]:
        r["status"] = seq[seq.index(r["status"]) + 1]
    elif r["status"] == "post_plan_running":
        if r["failures"]:
            r["status"] = "errored"
        elif not r["changes"]:
            r["status"] = "planned_and_finished"
        else:
            r["status"] = "post_plan_completed"
    elif r["status"] == "post_plan_completed" and r["confirmed"]:
        r["status"] = "applying"
    elif r["status"] == "applying":
        r["status"] = "applied"
        S["applied"].update(instance_type=r["itype"], ami=r["ami"])


def run_json(r):
    return {"id": r["id"], "type": "runs",
            "attributes": {"status": r["status"], "message": r["message"],
                           "actions": {"is-confirmable": r["status"] == "post_plan_completed",
                                       "is-discardable": r["status"] == "post_plan_completed"}},
            "relationships": {"configuration-version": {"data": {"id": "cv-" + r["id"], "type": "configuration-versions"}}}}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PATCH(self):
        self.route("PATCH")

    def do_PUT(self):
        self.route("PUT")

    def route(self, m):
        u = urlparse(self.path)
        p, q = u.path, u.query
        if not self.headers.get("Authorization", "").startswith("Bearer "):
            return self.send(401, {"errors": [{"title": "unauthorized"}]})
        # ---------------- HCP Terraform ----------------
        if p == f"/api/v2/organizations/{ORG}/workspaces/{WS}" and m == "GET":
            return self.send(200, {"data": {"id": WS_ID, "type": "workspaces", "attributes": {
                "name": WS, "auto-apply": False, "locked": False, "working-directory": "terraform",
                "vcs-repo": {"identifier": REPO, "branch": BRANCH}}}})
        if p == f"/api/v2/workspaces/{WS_ID}/vars" and m == "GET":
            return self.send(200, {"data": [{"id": k, "type": "vars", "attributes": v} for k, v in S["vars"].items()]})
        if p.startswith(f"/api/v2/workspaces/{WS_ID}/vars/") and m == "PATCH":
            vid = p.rsplit("/", 1)[1]
            S["vars"][vid]["value"] = self.body()["data"]["attributes"]["value"]
            return self.send(200, {"data": {"id": vid}})
        if p == "/api/v2/runs" and m == "POST":
            rid = make_run(self.body()["data"]["attributes"]["message"], S["refs"][BRANCH])
            return self.send(201, {"data": run_json(S["runs"][rid])})
        if p == f"/api/v2/workspaces/{WS_ID}/runs" and m == "GET":
            data = [run_json(S["runs"][i]) for i in S["order"]]
            inc = []
            if "ingress_attributes" in q:
                for i in S["order"]:
                    inc.append({"id": "cv-" + i, "type": "configuration-versions",
                                "relationships": {"ingress-attributes": {"data": {"id": "ia-" + i}}}})
                    inc.append({"id": "ia-" + i, "type": "ingress-attributes", "attributes": {"commit-sha": S["runs"][i]["sha"]}})
            return self.send(200, {"data": data, "included": inc})
        parts = p.split("/")
        if p.startswith("/api/v2/runs/") and len(parts) == 5 and m == "GET":
            r = S["runs"][parts[4]]
            advance(r)
            return self.send(200, {"data": run_json(r)})
        if p.startswith("/api/v2/runs/") and p.endswith("/actions/apply"):
            S["runs"][parts[4]]["confirmed"] = True
            return self.send(202, {})
        if p.startswith("/api/v2/runs/") and p.endswith("/actions/discard"):
            S["runs"][parts[4]]["status"] = "discarded"
            return self.send(202, {})
        if p.startswith("/api/v2/runs/") and p.endswith("/policy-checks"):
            return self.send(200, {"data": []})
        if p.startswith("/api/v2/runs/") and p.endswith("/task-stages"):
            return self.send(200, {"data": [{"id": "ts-" + parts[4]}],
                                   "included": [{"id": "poleval-" + parts[4], "type": "policy-evaluations"}]})
        if p.startswith("/api/v2/policy-evaluations/") and p.endswith("/policy-set-outcomes"):
            r = S["runs"][parts[4].replace("poleval-", "")]
            failed = {n for n, _ in r["failures"]}
            outcomes = [{"policy_name": n, "status": "failed" if n in failed else "passed",
                         "description": next((d for f, d in r["failures"] if f == n), "")}
                        for n in ("restrict-instance-types", "approved-amis")]
            return self.send(200, {"data": [{"attributes": {"policy-set-name": "concert-demo-guardrails", "outcomes": outcomes}}]})
        # ---------------- GitHub ----------------
        g = f"/gh/repos/{REPO}"
        if p == g and m == "GET":
            return self.send(200, {"default_branch": BRANCH, "permissions": {"push": True}})
        if p.startswith(g + "/git/ref/heads/"):
            return self.send(200, {"object": {"sha": S["refs"][p.rsplit("/", 1)[1]]}})
        if p == g + "/git/refs" and m == "POST":
            b = self.body()
            S["refs"][b["ref"].replace("refs/heads/", "")] = b["sha"]
            return self.send(201, {})
        if p.startswith(g + "/contents/"):
            path = p[len(g + "/contents/"):]
            if m == "GET":
                ref = q.split("ref=")[1] if "ref=" in q else BRANCH
                sha = S["refs"][ref]
                return self.send(200, {"sha": "blob-" + sha, "content": base64.b64encode(S["files"][(sha, path)].encode()).decode()})
            b = self.body()
            new = new_id("sha")
            S["files"][(new, path)] = base64.b64decode(b["content"]).decode()
            S["refs"][b["branch"]] = new
            if b["branch"] == BRANCH:
                make_run(b["message"], new)
            return self.send(200, {})
        if p == g + "/pulls" and m == "POST":
            b = self.body()
            n = len(S["pulls"]) + 1
            head = S["refs"][b["head"]]
            S["pulls"][n] = dict(head=b["head"], merged=False, state="open", sha=head, polls=0)
            # speculative plan result, posted after a couple of polls
            ami = tfvars_ami(head)
            ok = ami in APPROVED_AMIS
            S["statuses"][head] = {"state": "success" if ok else "failure", "polls": 0}
            return self.send(201, {"number": n, "html_url": f"https://github.com/{REPO}/pull/{n}", "head": {"sha": head}})
        if p == g + "/pulls" and m == "GET":
            return self.send(200, [{"number": n, "head": {"ref": v["head"]}} for n, v in S["pulls"].items() if v["state"] == "open"])
        if p.startswith(g + "/commits/") and p.endswith("/status"):
            sha = parts[-2]
            st = S["statuses"].get(sha)
            if not st:
                return self.send(200, {"statuses": []})
            st["polls"] += 1
            if st["polls"] < 3:
                return self.send(200, {"statuses": [{"context": f"Terraform Cloud/{ORG}/{WS}", "state": "pending", "description": "Plan running"}]})
            return self.send(200, {"statuses": [{"context": f"Terraform Cloud/{ORG}/{WS}", "state": st["state"],
                                                 "description": "Plan: 2 to add, 0 to change, 2 to destroy" if st["state"] == "success" else "Policy check hard failed",
                                                 "target_url": f"https://app.terraform.io/app/{ORG}/workspaces/{WS}/runs/run-spec"}]})
        if p.startswith(g + "/pulls/") and p.endswith("/merge") and m == "PUT":
            n = int(parts[-2])
            pr = S["pulls"][n]
            new = new_id("sha")
            S["files"][(new, "terraform/terraform.tfvars")] = S["files"][(pr["sha"], "terraform/terraform.tfvars")]
            S["refs"][BRANCH] = new
            pr.update(merged=True, state="closed", merge_sha=new)
            make_run("Merge pull request", new)
            return self.send(200, {"merged": True})
        if p.startswith(g + "/pulls/"):
            n = int(parts[-1])
            pr = S["pulls"][n]
            if m == "PATCH":
                pr["state"] = "closed"
            return self.send(200, {"merged": pr["merged"], "state": pr["state"], "merge_commit_sha": pr.get("merge_sha")})
        return self.send(404, {"errors": [{"title": "mock: not implemented", "detail": f"{m} {p}"}], "message": f"mock 404 {m} {p}"})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8765), H).serve_forever()
