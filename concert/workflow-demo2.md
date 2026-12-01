# Concert workflow: Demo 2, "finding to governed fix"

Build spec for the Concert Workflows version of `scripts/demo2.sh`. The same
notes on block types and placeholder syntax apply as in
[`workflow-demo1.md`](workflow-demo1.md). Reuse that workflow's HCP Terraform
connection and polling sub-flow.

## Inputs

| Name | Source | Example |
|---|---|---|
| `finding_id` | the Concert Protect finding | `CVE-2026-12345` |
| `finding_url` | the Concert Protect finding | link back for the PR body |
| `tfc_workspace` | the affected asset's `tfc_workspace` tag | `concert-demo-app` |
| `org` | the asset's `tfc_org` tag, or a constant | |
| `new_ami` | the remediation: the patched image | `ami-0...` |

How the workflow starts is open question 3 in the guide. It can be triggered
directly from the finding, or the workflow can poll for findings. Either way
the inputs above are the same.

## Credentials

- HCP Terraform team token, with headers as in Demo 1
- GitHub token. Headers: `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`. Base URL `https://api.github.com`.

## Steps

| # | Step | System | Request | Keep |
|---|---|---|---|---|
| 1 | Find workspace and repo | TFC | `GET /organizations/{{org}}/workspaces/{{tfc_workspace}}` | `ws_id = data.id`; `repo = data.attributes.vcs-repo.identifier`; `base = data.attributes.vcs-repo.branch` (empty → GitHub `GET /repos/{{repo}}` → `default_branch`); `path = <working-directory>/terraform.tfvars` |
| 2 | Base commit | GH | `GET /repos/{{repo}}/git/ref/heads/{{base}}` | `base_sha = object.sha` |
| 3 | Create branch | GH | `POST /repos/{{repo}}/git/refs` `{"ref":"refs/heads/concert/fix-{{finding_id}}","sha":"{{base_sha}}"}` | |
| 4 | Read file | GH | `GET /repos/{{repo}}/contents/{{path}}?ref=concert/fix-{{finding_id}}` | `file_sha = sha`; `text = base64decode(content)` |
| 5 | Edit | – | In `text`, replace the value on the `ami_id = "..."` line with `new_ami` (regex `^(\s*ami_id\s*=\s*)"[^"]*"`). Keep the old value as `old_ami`. | `new_text` |
| 6 | Commit | GH | `PUT /repos/{{repo}}/contents/{{path}}` with body **C** | |
| 7 | Open PR | GH | `POST /repos/{{repo}}/pulls` with body **D** | `pr_number = number`, `pr_url = html_url`, `head_sha = head.sha` |
| 8 | Watch check | GH | `GET /repos/{{repo}}/commits/{{head_sha}}/status`, polled | the status whose `context` ends with `/{{org}}/{{tfc_workspace}}`; loop until `state` is `success`, `failure` or `error` |
| 9 | Branch | – | `failure`/`error` → comment on the finding "fix blocked by policy, PR needs attention" and end. `success` → continue. | |
| 10 | Wait for merge | GH | `GET /repos/{{repo}}/pulls/{{pr_number}}`, polled | loop until `merged == true` (end if `state == closed` and not merged); `merge_sha = merge_commit_sha` |
| 11 | Find the run | TFC | `GET /workspaces/{{ws_id}}/runs?include=configuration_version.ingress_attributes`, polled | the run whose ingress `commit-sha == merge_sha` (see below) |
| 12 | Poll, approve, apply | TFC | reuse Demo 1 steps 5–8 | |
| 13 | Close the finding | Concert | mark `finding_id` remediated, with `pr_url` and the run URL | |

Body **C** (commit):

```json
{ "message": "Remediate {{finding_id}}: move app instances from {{old_ami}} to {{new_ami}}",
  "content": "{{ base64encode(new_text) }}",
  "sha": "{{file_sha}}",
  "branch": "concert/fix-{{finding_id}}" }
```

Body **D** (PR):

```json
{ "title": "[Concert] Remediate {{finding_id}}: {{old_ami}} → {{new_ami}}",
  "head": "concert/fix-{{finding_id}}",
  "base": "{{base}}",
  "body": "Opened by IBM Concert to remediate {{finding_id}} ({{finding_url}}). HCP Terraform will post a speculative plan and the policy result on this PR." }
```

### Step 11: matching the run to the merge commit

This answers open question 5 in the guide: match on the commit SHA, not on
"newest run". In the response:

- each run → `relationships.configuration-version.data.id` (a `cv-…` id)
- in `included`, the `configuration-versions` item with that id → `relationships.ingress-attributes.data.id`
- in `included`, the `ingress-attributes` item with that id → `attributes.commit-sha`

Choose the run whose `commit-sha` equals `merge_sha`. HCP Terraform takes a few
seconds to see the merge, so poll. `scripts/demo2.sh` has a working jq version
of this match.

### Step 13

The guide doesn't yet pin down how a workflow updates a Concert Protect finding.
It might be a native action, or the Concert API. The script stands in for it by
posting this JSON to `CONCERT_CALLBACK_URL`:

```json
{ "finding_id": "...", "status": "remediated", "workspace": "org/ws",
  "from_ami": "...", "to_ami": "...", "pull_request": "...", "run": "..." }
```

## If the HashiCorp/IBM native integration ships

The guide's open question 4 points at a Terraform-to-Concert remediation
integration announced by HashiCorp on Nov 10. If it is available in your
environment, it replaces steps 2–8. Keep steps 1 and 11–13 to show the run and
close the loop.
