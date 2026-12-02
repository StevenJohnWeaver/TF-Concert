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
bootstrap/          One-time setup, run in its own HCP Terraform workspace (settings in demo.auto.tfvars): workspace, variables, AWS dynamic creds, policy set, Concert team + token,
                    and Amazon Inspector (scanning, report bucket + KMS key, Concert's AWS key) for Demo 2's finding
policies/           Both guardrails in Terraform policy (*.policy.hcl), read by a VCS-backed tfpolicy policy set
policy-tests/       Test cases for them (`tfpolicy test --policies=policies --tests=policy-tests`)
scripts/            Every API call in both demos, as curl + jq. These are the "test with curl first" step,
                    a stand-in driver on stage, and the reference for the Concert workflows
  demo1.sh          scripts/demo1.sh m5.2xlarge | t3.small
  demo2.sh          scripts/demo2.sh <patched_ami> <finding_id>
  preflight.sh      read-only readiness check before going on stage
  bootstrap-outputs.sh  reads the bootstrap's sensitive outputs (team token, Concert's AWS key) via the API
  reset.sh          back to the starting point between rehearsals
concert/            Build specs for the two Concert workflows, using the native HashiCorp/Github blocks
docs/setup.md       From zero to a rehearsable demo
docs/research.md    Answers to the guide's open questions, with sources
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
- **Demo 2's finding is real.** Amazon Inspector scans the instances on the older AMI, and IBM's *Fetch Scan files from AWS Inspector* workflow loads the CVEs into Concert Protect.
- **No static keys in HCP Terraform.** The workspace uses AWS dynamic provider credentials (OIDC), and the IAM role trusts only this workspace. The one static AWS key in the kit is Concert's Inspector-reports user (the IBM AWS integration takes an access key), limited to report export and reading that bucket.
- **Policies are Terraform policy (tfpolicy),** HashiCorp's HCL-based framework: `mandatory` enforcement, a VCS-backed policy set, Terraform 1.17+ on the workspace.
- **Auto-apply is off,** so the approval beat always happens. Concert can confirm through the API after its own approval step, or a human clicks Confirm.
- **`instance_type` is a workspace variable** (Demo 1 edits it through the API). **`ami_id` lives in `terraform.tfvars`** (Demo 2 edits it through a PR). Don't create an `ami_id` workspace variable: it would override the file. `preflight.sh` checks for this.
- **The AMI policy only checks instances a run creates** (`operations = ["create"]`). An AMI change forces replacement, which counts as a create, while Demo 1's in-place instance-type change doesn't, so the running stack on the vulnerable image isn't blocked during Demo 1.
- **Run polling stops on `is-confirmable`,** not only on a list of status names, so it works whichever stages run (Terraform policy, cost estimation, run tasks).
- **Demo 2 finds the post-merge run by commit SHA** (`search[commit]`), not by "newest run".

## Status of the guide's open questions

Full findings and sources: [docs/research.md](docs/research.md).

| Question | Answer |
|---|---|
| Native vs HTTP blocks in Concert Workflows | **Native.** The Automation Library's HashiCorp integration has Terraform blocks for every call here; the Github integration covers the PR flow. The specs in `concert/` use them. |
| No-code provisioning in Concert Workflows | **Delivered** (HashiCorp integration 1.0.40+, 7 no-code blocks). A possible Demo 1 variant, not built. |
| Can a Protect finding trigger a workflow? | **Through remediation actions:** approved actions are dispatched by a scheduled master workflow, which reports back with *Update Existing Action*. `machine_image` is an action subtype. Demo 2 follows that pattern. |
| HashiCorp Nov 10 remediation integration | **Framing, not a mechanism.** The post is high level; HCP Terraform powered by Infragraph is in preview. Keep the custom Demo 2. |
| Matching the post-merge run | **Solved:** `search[commit]` on the runs list (also a native block input). |
| Run task calling Concert (stretch) | Not built; Run Tasks blocks exist. |
