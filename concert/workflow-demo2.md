# Concert workflow: Demo 2, "finding to governed fix"

Build spec for the Concert Workflows version of `scripts/demo2.sh`. It follows
the same pattern as IBM's own **remediation action** templates in the
Automation Library, so the workflow fits into Concert Protect the way IBM
designed it. Research and sources: [`docs/research.md`](../docs/research.md).

## Before the demo: get the finding into Concert Protect

Protect only knows about vulnerabilities that have been ingested. The kit uses
Amazon Inspector on the demo instances, plus IBM's **Fetch Scan files from
AWS Inspector** workflow, to make the finding real. Setup and input values are
in [`docs/setup.md`, step 3b](../docs/setup.md#3b-real-findings-amazon-inspector--concert-protect).
Remember that its `BUCKET_ARN` input takes the **KMS key ARN**.

Run the ingestion workflow again after each full reset, once Inspector has
rescanned the instances that are back on the vulnerable AMI.

## How Concert Protect hands work to a workflow

There's no "on new finding, run workflow X" push trigger in IBM's templates.
Concert's model is **remediation actions**:

1. Concert Protect turns a finding plus an advisory into an **action**, with an `action_type` (e.g. `pull_request`) and an `action_subtype` (`os`, `webserver`, `machine_image`, …).
2. A person approves the action in Concert. Its status moves `approval_awaiting` → `approved`.
3. A scheduled **master workflow** finds approved actions with *Search in Actions*, sets them `in_progress`, and calls the right sub-workflow for each, passing it the action as `input_json_data`.
4. The sub-workflow does the work and the status goes back with *Update Existing Action*: `success` or `failed`, plus a `history` event. For `pull_request` actions, a monitor workflow checks the PR with GitHub *Pulls → Get*.

`machine_image` is already an action subtype, so an AMI fix like Demo 2's fits this model directly.

**For the demo:** build Demo 2 as a sub-workflow shaped like IBM's
**Dockerfile Base Image Upgrade** template, which does Demo 2's GitHub steps
on a Dockerfile. Then either:

- **Full story (recommended if your instance creates actions from findings):** let IBM's `Remediation_Master` / `Monitor Remediation Action Status` templates dispatch it. On stage, you approve the action in Concert Protect and the rest follows. Expect a scheduling delay; run the master workflow by hand on stage rather than waiting for its schedule.
- **Simpler:** run the sub-workflow directly with the action ID (or a hand-built `input_json_data`) as input. Do this first. Step 13 still updates the real action if you pass a real `action_id`.

## Integrations and connections

| Integration (Automation Library) | Connection fields | Used for |
|---|---|---|
| **HashiCorp** (Terraform) | User API token (use the team token), Host (blank) | steps 1, 11–12 |
| **Github** (`Github_1.0.56.pli`+) | Access Token, Domain (blank = api.github.com) | steps 2–10 |
| **IBM** (`Concert v2 / Action Insights`) | Concert API auth | steps 0 and 13 |
| **Common** | – | Base64, JSON, arrays |

The Github connection takes a token only. An open idea on the IBM Ideas portal
asks for GitHub App auth, so use a fine-grained PAT on this repo only.

## Inputs

From the action (IBM's templates read them from
`$input_json_data.recommendations.meta_data.*`), or as plain inputs while building:

| Name | Example |
|---|---|
| `action_id` | the Concert action being remediated |
| `finding_id` / CVE | `CVE-2026-12345` |
| `tfc_workspace`, `org` | from the asset's `tfc_workspace` / `tfc_org` tags |
| `new_ami` | the patched image |

## Steps

| # | Step | Block | Notes |
|---|---|---|---|
| 0 | `SetInProgress` | IBM → Concert v2 → Action Insights → **Update Existing Action** | `{"actions":[{"action_id": $action_id, "status":"in_progress", "history": "<event JSON>"}]}`. Skip if the master workflow already did it. |
| 1 | `FindWorkspace` | Terraform → Workspaces → **Show Workspace by Name** | `repo = data.attributes["vcs-repo"].identifier` (split into owner/repo), `base = data.attributes["vcs-repo"].branch`, `path = data.attributes["working-directory"] + "/terraform.tfvars"` |
| 2 | `GetBaseBranch` | Github → Repos → **Get Branch** | `$GetBaseBranch.result.commit.sha` (what IBM's template uses) |
| 3 | `CreateGitRef` | Github → Git → **Create Ref** | `ref = "refs/heads/concert/fix-" + $finding_id`, `sha` from step 2 |
| 4 | `GetTfvars` | Github → Repos → **Get Content** | `ref` = new branch; keep `result.sha` and `result.content` |
| 5 | decode, edit, encode | Common → String → **Base64 Decode**; a function step; **Base64 Encode** | strip newlines from `content` before decoding (IBM's template does `.replaceAll("\n","")`); regex-replace the `ami_id = "..."` line; keep `old_ami` |
| 6 | `CommitFix` | Github → Repos → **Create Or Update File Contents** | message, encoded content, `sha` from step 4, `branch` |
| 7 | `CreatePr` | Github → Pulls → **Create** | title and body carry the finding ID and link; keep `result.number`, `result.html_url`, `result.head.sha` |
| 7b | `SendPrToConcert` | IBM → Concert v2 → Action Insights → **Update Existing Action** | add the PR URL to the action's `history` so it shows in Concert straight away |
| 8 | `GetStatus` (loop) | Github → Repos → **Get Combined Status For Ref** | ref = PR head SHA. Take the status whose `context` ends with `/{org}/{workspace}`, or else HCP Terraform's **aggregated** one, `Terraform Cloud/{org}/repo-id-…`. That's what this kit gets, because two workspaces share the repo. Loop until `success`, `failure` or `error`. (Some setups report a check run instead: Github → Checks → **List For Ref**, same naming.) |
| 9 | branch | If / else | `failure`/`error` → step 13 with `failed` and the reason "HCP Terraform policy check failed on PR" |
| 10 | `GetPr` (loop) | Github → Pulls → **Get** | until `merged == true` (stop if `state == closed`); keep `merge_commit_sha` |
| 11 | `FindRun` (loop) | Terraform → Runs → **List Runs in a Workspace** | set the **`search[commit]`** input to `merge_commit_sha`; `result.data[0].id` |
| 12 | poll / approve / apply | as Demo 1 steps 5–8 | |
| 13 | `CloseAction` | IBM → Concert v2 → Action Insights → **Update Existing Action** | body below |

Step 13 body, in the same shape as IBM's *Monitor Remediation Action Status* template:

```json
{ "actions": [ {
    "action_id": "$action_id",
    "status": "success",
    "history": "{\"event\":\"Action status update: success\",\"user\":\"concert-workflow\",\"timestamp\":<epoch>,\"comments\":\"Remediated via PR <pr_url>, HCP Terraform run <run_url>\"}"
} ] }
```

`history` is a JSON-encoded string. Statuses seen in IBM's templates:
`approval_awaiting`, `approved`, `scheduled`, `in_progress`, `success`,
`failed`, `rejected`.

## What `scripts/demo2.sh` does instead

The script can't call Concert, so step 13 is a stand-in: it POSTs a small JSON
result to `CONCERT_CALLBACK_URL` (or prints it). Everything else is the same
call, in the same order.
