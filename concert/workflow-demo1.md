# Concert workflow: Demo 1, "governed run"

Build spec for the Concert Workflows version of `scripts/demo1.sh`, using the
**native HashiCorp integration** from the IBM Automation Library. See
[`docs/research.md`](../docs/research.md) for where the block names come from.

## Before you start

1. **Install the HashiCorp integration** (`HashiCorp_1.0.67.pli` or newer) from
   [automation-library.ibm.com/integrations/HashiCorp](https://automation-library.ibm.com/integrations/HashiCorp).
   PLI packages need Concert Workflows **3.2.0+**. Older releases use the `.ssi.zip` packages.
2. **Create a connection** of type *HashiCorp Terraform*. It has two fields:
   - **User API token**: paste the team token from `scripts/bootstrap-outputs.sh` (setup step 3.8). The field is labelled "User API token" and takes a 90-character token. HCP Terraform team tokens have the same format, but **test it with the connection's Test Auth** before relying on it.
   - **Host**: leave empty for HCP Terraform; set it only for Terraform Enterprise.

The native blocks are thin wrappers over the HCP Terraform API. Each takes
`authKey` (the connection), the path parameters, and a `Body` that is exactly
the JSON:API payload the API expects. So the payloads below are the same ones
`scripts/demo1.sh` sends.

## Expression syntax

This is taken from IBM's own templates. Step outputs are read as
`$<StepName>.result.<path>`, workflow inputs as `$<input_name>`. JSON:API
fields that contain a dash need bracket notation, e.g.
`$GetRun.result.data.attributes["status"]` and
`$GetRun.result.data.attributes.actions["is-confirmable"]`.

## Inputs

| Name | Example | Notes |
|---|---|---|
| `org` | `my-org` | could be a constant |
| `workspace` | `concert-demo-app` | |
| `variable_key` | `instance_type` | |
| `variable_value` | `m5.2xlarge` | the only input the operator types on stage |
| `apply_via` | `ui` or `api` | `api` means Concert approves and confirms |

## Steps

| # | Step name | Native block | Inputs | Keep |
|---|---|---|---|---|
| 1 | `FindWorkspace` | Terraform → Workspaces → **Show Workspace by Name** | `organization_name = $org`, `name = $workspace` | `$FindWorkspace.result.data.id` |
| 2 | `ListVars` | Terraform → Workspace Variables → **List Variables** | `workspace_id` | find the item whose `attributes.key == $variable_key` (an Assign step with a JS `find`) |
| 3 | `UpdateVar` | Terraform → Workspace Variables → **Update Variables** | `workspace_id`, `variable_id`, Body **A** | |
| 4 | `CreateRun` | Terraform → Runs → **Create a Run** | Body **B** | `$CreateRun.result.data.id` |
| 5 | `GetRun` (in a loop) | Terraform → Runs → **Get Run Details** | `run_id`; wait 5–10 s between calls | `status`, `actions["is-confirmable"]` |
| 6 | branch | If / else | see below | |
| 6a | `TfPolicyEvals` | generic HTTP request (see note) | `GET /api/v2/runs/{run_id}/tf-policy-evaluations` | `data[].id`, `attributes.status`, `attributes["stage-type"]`. There is one evaluation per stage; the **Apply**-stage one stays `pending` until the apply runs, so judge only the **Plan**-stage one here. |
| 6b | `TfPolicyOutcomes` | generic HTTP request | `GET /api/v2/tf-policy-evaluations/{id}/tf-policy-set-outcomes` | `attributes["result-count"]["mandatory-failed"]`, `attributes["policy-set-result-url"]` |
| 6c | `TfPolicyResults` | generic HTTP request, no auth header | `GET` the `policy-set-result-url` (expires after 30 minutes) | JSON array: `policy_name`, `status`, and `error_message` inside `diagnostics` |
| 7a | approval | Concert approval / user task (optional) | | |
| 7b | `ApplyRun` | Terraform → Runs → **Apply a Run** | `run_id`, Body `{"comment":"Approved in IBM Concert"}` | |
| 7c | `DiscardRun` | Terraform → Runs → **Discard a Run** | `run_id`, Body `{"comment":"Declined in IBM Concert"}` | |
| 8 | `GetRun` loop | Terraform → Runs → **Get Run Details** | until `applied`, `errored` or `discarded` | |
| 9 | report | workflow output / notification | run URL and outcome | |

Body **A** (update variable):

```json
{ "data": { "id": "$var_id", "type": "vars",
  "attributes": { "value": "$variable_value" } } }
```

Body **B** (create run). The message is what you point at on stage:

```json
{ "data": { "type": "runs",
  "attributes": { "message": "Requested by IBM Concert: set " + $variable_key + " = " + $variable_value },
  "relationships": { "workspace": { "data": { "type": "workspaces", "id": $FindWorkspace.result.data.id } } } } }
```

(Build the string in an Assign step first if the Body field doesn't accept
concatenation inline.)

### Step 5 loop exit condition

Stop polling when **any** of these is true:

- `actions["is-confirmable"] == true`: plan and policies passed, and the run is waiting for apply
- `status` is one of `errored`, `discarded`, `canceled`, `planned_and_finished`, `policy_override`, `post_plan_awaiting_decision`

With Terraform policy, the last status before apply is usually
`tf_policy_checked` (or `cost_estimated` / `post_plan_completed` if those
stages run), not one of the statuses in the original guide. Checking
`is-confirmable` covers every case.

**Note on steps 6a–6c:** Terraform policy results have their own API
(`tf-policy-evaluations`), separate from the Sentinel/OPA *Policy Evaluations*
blocks in the HashiCorp integration. Version 1.0.67 has no blocks for the new
endpoints yet, so use Concert Workflows' generic HTTP request block with the
same team token (`Authorization: Bearer …`, `Content-Type:
application/vnd.api+json`). Or skip 6a–6c on stage and point at the policy
result in the HCP Terraform run page. Check the Automation Library for a newer
HashiCorp package that adds Terraform policy blocks.

### Step 6 branching

| Condition | Meaning | Next |
|---|---|---|
| `status == errored` | A `mandatory` Terraform policy failed (or a plan error) | Optional: 6a → 6c for the policy name and message. Report **"Blocked by policy"** with the run URL and end. |
| `status == tf_policy_override` | A `mandatory_overridable` policy failed | Not used in this demo (both policies are `mandatory`). |
| `status == planned_and_finished` | Nothing to change | Report "no change" and end. |
| confirmable, `apply_via == ui` | Waiting for a human in HCP Terraform | Go to step 8. |
| confirmable, `apply_via == api` | Concert approves | 7a, then 7b or 7c. |

Run URL for the report: `https://app.terraform.io/app/{org}/workspaces/{workspace}/runs/{run_id}`

## Alternative: no-code variant

The library's idea for the **Terraform no-code provisioning API** in Concert
Workflows is marked *Delivered*. The HashiCorp integration has a
*No-code Provisioning* folder (Create a No-code Module Workspace, Initiate a
No-code Workspace Update, Read Workspace Upgrade Plan Status, Confirm and Apply
a Workspace Upgrade Plan, and others). A no-code variant of Demo 1 would have
Concert provision a whole new workspace from an approved module instead of
changing a variable. It's a stronger "self-service with guardrails" story, but
it needs a no-code-enabled module in the private registry. That's a
possible add-on, not part of the current build.

## Exposing it as an endpoint

Every Concert workflow is also an API endpoint. Once this works, call it from
outside (e.g. with curl) to show that "an API call, a schedule or an operator"
all go through the same governed path.
