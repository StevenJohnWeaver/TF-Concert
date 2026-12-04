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
import re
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


BOOT_OUTPUTS = {  # name -> (value, sensitive)
    "concert_team_token": ("mock-team-token.atlasv1.xyz", True),
    "workspace_url": ("https://app.terraform.io/app/demo-org/workspaces/concert-demo-app", False),
    "bootstrap_aws_run_role_arn": ("arn:aws:iam::123456789012:role/concert-demo-bootstrap-tfc-run", False),
    "concert_aws_access_key_id": ("AKIAMOCK", False),
    "concert_aws_secret_access_key": ("mock-secret", True),
    "inspector_workflow_inputs": ({"BUCKET_NAME": "concert-demo-app-inspector-x", "BUCKET_ARN": "arn:aws:kms:us-east-1:123456789012:key/mock"}, False),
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
        failures.append(("restrict-instance-types", f"Instance type {itype} is not allowed. Allowed types: t3.micro, t3.small, t3.medium."))
    if ami != S["applied"]["ami"] and ami not in APPROVED_AMIS:
        failures.append(("approved-amis", f"AMI {ami} is not on the approved image list."))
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
    seq = ["pending", "planning", "planned", "post_plan_running"]  # last = "policy evaluating"
    if r["status"] in seq[:-1]:
        r["status"] = seq[seq.index(r["status"]) + 1]
    elif r["status"] == "post_plan_running":
        # Terraform policy runs after the plan; a mandatory failure errors the run
        if r["failures"]:
            r["status"] = "errored"
        elif not r["changes"]:
            r["status"] = "planned_and_finished"
        else:
            r["status"] = "tf_policy_checked"
    elif r["status"] == "tf_policy_checked" and r["confirmed"]:
        r["status"] = "applying"
    elif r["status"] == "applying":
        r["status"] = "applied"
        S["applied"].update(instance_type=r["itype"], ami=r["ami"])


def run_json(r):
    return {"id": r["id"], "type": "runs",
            "attributes": {"status": r["status"], "message": r["message"],
                           "actions": {"is-confirmable": r["status"] in ("planned", "tf_policy_checked"),
                                       "is-discardable": r["status"] == "tf_policy_checked"}},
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
        if not p.startswith(("/archivist/", "/debug/")) and not self.headers.get("Authorization", "").startswith("Bearer "):
            return self.send(401, {"errors": [{"title": "unauthorized"}]})
        # ---------------- HCP Terraform ----------------
        if p == f"/api/v2/organizations/{ORG}/workspaces/concert-demo-bootstrap" and m == "GET":
            return self.send(200, {"data": {"id": "ws-boot", "type": "workspaces", "attributes": {"name": "concert-demo-bootstrap"}}})
        if p == "/api/v2/workspaces/ws-boot/current-state-version-outputs":
            outs = [(k, v, sens) for k, (v, sens) in BOOT_OUTPUTS.items()]
            return self.send(200, {"data": [{"id": "wsout-" + k, "type": "state-version-outputs",
                                             "attributes": {"name": k, "sensitive": sens, "value": None if sens else v}}
                                            for k, v, sens in outs]})
        if p.startswith("/api/v2/state-version-outputs/wsout-"):
            k = p.rsplit("wsout-", 1)[1]
            return self.send(200, {"data": {"id": "wsout-" + k, "attributes": {"name": k, "value": BOOT_OUTPUTS[k][0]}}})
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
            ids = S["order"]
            m_ = re.search(r"search%5Bcommit%5D=([^&]+)", q)
            if m_:
                ids = [i for i in ids if S["runs"][i]["sha"] == m_.group(1)]
            return self.send(200, {"data": [run_json(S["runs"][i]) for i in ids]})
        parts = p.split("/")
        if p.startswith("/api/v2/runs/") and len(parts) == 5 and m == "GET":
            r = S["runs"][parts[4]]
            advance(r)
            return self.send(200, {"data": run_json(r)})
        if p.startswith("/api/v2/runs/") and p.endswith("/actions/apply"):
            r = S["runs"][parts[4]]
            if r["status"] != "tf_policy_checked":
                advance(r)  # time passes between retries
                return self.send(409, {"errors": [{"status": "409", "title": "transition not allowed"}]})
            r["confirmed"] = True
            return self.send(202, {})
        if p.startswith("/api/v2/runs/") and p.endswith("/actions/discard"):
            S["runs"][parts[4]]["status"] = "discarded"
            return self.send(202, {})
        if p.startswith("/api/v2/runs/") and p.endswith("/tf-policy-evaluations"):
            r = S["runs"][parts[4]]
            st = "running" if r["status"] in ("pending", "planning", "planned") else ("failed" if r["failures"] else "passed")
            # Like HCP Terraform: a Plan-stage evaluation, plus an Apply-stage one
            # that stays pending until the apply runs.
            apply_st = "passed" if r["status"] in ("applying", "applied") else "pending"
            return self.send(200, {"data": [
                {"id": "tfpeval-" + r["id"], "type": "tf-policy-evaluations",
                 "attributes": {"status": st, "stage-type": "Plan"}},
                {"id": "tfpevalapply-" + r["id"], "type": "tf-policy-evaluations",
                 "attributes": {"status": apply_st, "stage-type": "Apply"}}]})
        if p.startswith("/api/v2/tf-policy-evaluations/") and p.endswith("/tf-policy-set-outcomes"):
            r = S["runs"][parts[4].replace("tfpevalapply-", "").replace("tfpeval-", "")]
            n = len(r["failures"])
            host = self.headers.get("Host")
            return self.send(200, {"data": [{"id": "tfpsout-" + r["id"], "type": "tf-policy-set-outcomes", "attributes": {
                "policy-set-name": "concert-demo-guardrails",
                "result-count": {"passed": 2 - n, "mandatory-failed": n, "mandatory-overridable-failed": 0,
                                 "advisory-failed": 0, "errored": 0, "unknown": 0},
                "policy-set-result-url": f"http://{host}/archivist/{r['id']}"}}]})
        if p.startswith("/archivist/"):
            r = S["runs"][parts[2]]
            failed = dict(r["failures"])
            return self.send(200, [{"policy_name": n, "enforcement_level": "mandatory", "file_name": n + ".policy.hcl",
                                    "status": "failed" if n in failed else "passed",
                                    "diagnostics": [{"summary": "Policy failed", "error_message": failed[n]}] if n in failed else []}
                                   for n in ("restrict-instance-types", "approved-amis")])
        # ---------------- GitHub ----------------
        g = f"/gh/repos/{REPO}"
        if p == g and m == "GET":
            return self.send(200, {"default_branch": BRANCH, "permissions": {"push": True}})
        if p.startswith(g + "/branches/"):
            return self.send(200, {"name": p.rsplit("/", 1)[1], "commit": {"sha": S["refs"][p.rsplit("/", 1)[1]]}})
        if p == "/ingestion/api/v1/actions" and m == "PATCH":
            b = self.body()
            S.setdefault("actions", []).extend(b.get("actions", []))
            return self.send(200, {"actions": b.get("actions", [])})
        if p == "/debug/actions":
            return self.send(200, S.get("actions", []))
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
        if p.startswith(g + "/git/matching-refs/heads/"):
            prefix = p[len(g + "/git/matching-refs/heads/"):]
            return self.send(200, [{"ref": "refs/heads/" + b} for b in S["refs"] if b.startswith(prefix)])
        if p == g + "/pulls" and m == "GET":
            return self.send(200, [{"number": n, "head": {"ref": v["head"]}} for n, v in S["pulls"].items() if v["state"] == "open"])
        if p.startswith(g + "/commits/") and p.endswith("/check-runs"):
            sha = parts[-2]
            return self.send(200, {"total_count": 0, "check_runs": []})  # real HCP Terraform posts a status here
            st = S["statuses"].get(sha)
            name = f"Terraform Cloud/{ORG}/{WS}"
            if st["polls"] < 3:
                return self.send(200, {"total_count": 1, "check_runs": [{"name": name, "status": "in_progress", "conclusion": None, "output": {"title": "Plan running"}}]})
            return self.send(200, {"total_count": 1, "check_runs": [{"name": name, "status": "completed",
                "conclusion": "success" if st["state"] == "success" else "failure",
                "output": {"title": "Plan: 2 to add, 0 to change, 2 to destroy" if st["state"] == "success" else "Policy check hard failed"},
                "details_url": f"https://app.terraform.io/app/{ORG}/workspaces/{WS}/runs/run-spec"}]})
        if p.startswith(g + "/commits/") and p.endswith("/status"):
            sha = parts[-2]
            st = S["statuses"].get(sha)
            if not st:
                return self.send(200, {"statuses": []})
            st["polls"] += 1
            if st["polls"] < 3:
                return self.send(200, {"statuses": [{"context": f"Terraform Cloud/{ORG}/repo-id-mock1234", "state": "pending", "description": "Plan running"}]})
            return self.send(200, {"statuses": [{"context": f"Terraform Cloud/{ORG}/repo-id-mock1234", "state": st["state"],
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
