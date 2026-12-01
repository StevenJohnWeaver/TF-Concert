# Concert workflow: Demo 1, "governed run"

Build spec for the Concert Workflows version of `scripts/demo1.sh`. Each step
below is one REST call. Build it with whichever Concert Workflows blocks fit:
a native HCP Terraform action if your Concert version has one, otherwise the
generic HTTP/REST request block. (This is open question 1 in the demo guide.)
The step order and payloads are the same either way.

> The exact block names and the expression syntax for reading JSON fields
> depend on your Concert Workflows version. Below, `{{ input.x }}` and
> `{{ step3.body.data.id }}` are placeholders for "the workflow input" and
> "a field from an earlier step's response". Translate them to Concert's syntax.

## Inputs

| Name | Example | Notes |
|---|---|---|
| `org` | `my-org` | could be a constant |
| `workspace` | `concert-demo-app` | |
| `variable_key` | `instance_type` | |
| `variable_value` | `m5.2xlarge` | the only input the operator types on stage |
| `apply_via` | `ui` or `api` | `api` = Concert approves and confirms |

## Credential

HCP Terraform team token. Every request has these headers:

```
Authorization: Bearer <team token>
Content-Type: application/vnd.api+json
```

Base URL `https://app.terraform.io/api/v2`.

## Steps

| # | Step | Request | Keep from the response |
|---|---|---|---|
| 1 | Find workspace | `GET /organizations/{{org}}/workspaces/{{workspace}}` | `ws_id = body.data.id` |
| 2 | List variables | `GET /workspaces/{{ws_id}}/vars` | `var_id` = `.id` of the item in `body.data` whose `attributes.key == variable_key` |
| 3 | Update variable | `PATCH /workspaces/{{ws_id}}/vars/{{var_id}}` with body **A** | – |
| 4 | Queue run | `POST /runs` with body **B** | `run_id = body.data.id` |
| 5 | Poll run | `GET /runs/{{run_id}}` every 5–10 s (loop) | `status = body.data.attributes.status`, `confirmable = body.data.attributes.actions.is-confirmable` |
| 6 | Branch | see below | |
| 7a | Concert approval (optional) | Concert's own approval/user-task block | |
| 7b | Confirm apply | `POST /runs/{{run_id}}/actions/apply` with body `{"comment":"Approved in IBM Concert"}` | – |
| 7c | Discard (approval declined) | `POST /runs/{{run_id}}/actions/discard` with body `{"comment":"Declined in IBM Concert"}` | – |
| 8 | Poll to finish | `GET /runs/{{run_id}}` loop until `applied`, `errored` or `discarded` | |
| 9 | Report | Write the outcome and run URL to the workflow output or a notification | |

Body **A** (update variable):

```json
{ "data": { "id": "{{var_id}}", "type": "vars",
  "attributes": { "value": "{{variable_value}}" } } }
```

Body **B** (queue run). The message is what you point at on stage:

```json
{ "data": { "type": "runs",
  "attributes": { "message": "Requested by IBM Concert: set {{variable_key}} = {{variable_value}}" },
  "relationships": { "workspace": { "data": { "type": "workspaces", "id": "{{ws_id}}" } } } } }
```

### Step 5 loop exit condition

Stop polling when **any** of these is true:

- `confirmable == true`: plan and policies passed, and the run is waiting for apply
- `status` is one of `errored`, `discarded`, `canceled`, `planned_and_finished`, `policy_override`, `post_plan_awaiting_decision`

This differs slightly from the guide's list. With agent-based policy
evaluation (what `bootstrap/` sets up) or cost estimation turned on, the last
status before apply can be `post_plan_completed` or `cost_estimated`. Checking
`is-confirmable` covers every case.

### Step 6 branching

| Condition | Meaning | Next |
|---|---|---|
| `status == errored` | Hard-mandatory policy failed (or plan error) | Optional: fetch the reason (below). Report **"Blocked by policy"** and end. |
| `status == planned_and_finished` | Nothing to change | Report "no change" and end. |
| `confirmable == true`, `apply_via == ui` | Waiting for a human in HCP Terraform | Skip to step 8. |
| `confirmable == true`, `apply_via == api` | Concert approves | 7a, then 7b or 7c. |

**Reason for the block** (optional, but it makes the Concert side of the story
better). Make these calls:

1. `GET /runs/{{run_id}}/task-stages?include=policy_evaluations`, then read the `id` of each item in `body.included` with `type == "policy-evaluations"`
2. `GET /policy-evaluations/{{id}}/policy-set-outcomes`. `body.data[].attributes.outcomes[]` has `policy_name`, `status` and `description`

### Run URL for the report

`https://app.terraform.io/app/{{org}}/workspaces/{{workspace}}/runs/{{run_id}}`

## Exposing it as an endpoint

Every Concert workflow is also an API endpoint. Once this works, call it from
outside, e.g. with curl or from a Concert Protect automation, to show that
"an API call, a schedule or an operator" all go through the same governed path.
