# IBM Concert + HCP Terraform demo kit

Everything needed to build and run the two demos in *IBM Concert + HCP
Terraform: Demo Flow & Speaker Notes*.

> **Concert decides what should change; HCP Terraform carries out the change
> under policy, approval, state and audit.**

| Demo | What happens | Policy beat |
|---|---|---|
| **1. Concert triggers a governed run** | A Concert workflow sets `instance_type` on the workspace through the API and queues a run | `m5.2xlarge` blocked by `restrict-instance-types`; `t3.small` passes and is applied |
| **2. Finding → governed fix** | Concert Protect flags instances on a vulnerable AMI; Concert opens a PR changing `ami_id`; HCP Terraform checks the PR; merge → apply; finding closed | An unapproved AMI turns the PR check red (`approved-amis`) |

## Layout

```
terraform/          App stack the workspace manages (2 × EC2, tagged tfc_workspace/tfc_org)
bootstrap/          One-time setup: workspace, variables, AWS dynamic creds, policy set, Concert team + token
policies/sentinel/  Both policies in Sentinel, with test cases (`sentinel test`)
policies/opa/       The same policies in OPA (pick one with policy_engine in bootstrap)
scripts/            Every API call in both demos, as curl + jq. These are the "test with curl first" step,
                    a stand-in driver on stage, and the reference for the Concert workflows
  demo1.sh          scripts/demo1.sh m5.2xlarge | t3.small
  demo2.sh          scripts/demo2.sh <patched_ami> <finding_id>
  preflight.sh      read-only readiness check before going on stage
  reset.sh          back to the starting point between rehearsals
concert/            Step-by-step build specs for the two Concert workflows
docs/setup.md       From zero to a rehearsable demo
docs/runbook.md     Demo-day checklist, click-by-click script with speaker notes, recovery steps
tests/              Mock HCP Terraform + GitHub API; tests/rehearse_offline.sh runs both demos against it
```

## Quick start

```bash
tests/rehearse_offline.sh        # no accounts needed: see both demos run end to end
```

Then follow [docs/setup.md](docs/setup.md).

## Design choices worth knowing

- **Concert never runs Terraform.** It only calls the HCP Terraform and GitHub APIs.
- **Concert's identity is a team token** for a team with write access to this one workspace and nothing else.
- **No static cloud keys.** The workspace uses AWS dynamic provider credentials (OIDC), and the IAM role trusts only this workspace.
- **Auto-apply is off,** so the approval beat always happens. Concert can confirm through the API after its own approval step, or a human clicks Confirm.
- **`instance_type` is a workspace variable** (Demo 1 edits it through the API). **`ami_id` lives in `terraform.tfvars`** (Demo 2 edits it through a PR). Don't create an `ami_id` workspace variable: it would override the file. `preflight.sh` checks for this.
- **The AMI policy only checks instances whose AMI is changing,** so the running stack on the vulnerable image isn't blocked during Demo 1.
- **Run polling stops on `is-confirmable`,** not only on a list of status names, so it works with agent-based policies and cost estimation.
- **Demo 2 finds the post-merge run by commit SHA,** not by "newest run".

## Status of the guide's open questions

| Question | Status in this kit |
|---|---|
| Native vs HTTP blocks in Concert Workflows | Specs work either way; confirm against your Concert version |
| No-code provisioning API in Concert Workflows | Not used; would be a variant of Demo 1 |
| Can a Protect finding trigger a workflow? | Unverified; Demo 2's inputs are the same either way |
| HashiCorp Nov 10 remediation integration | Unverified; see the end of `concert/workflow-demo2.md` |
| Matching the post-merge run | **Solved:** match on commit SHA via ingress attributes |
| Run task calling Concert (stretch) | Not built |
