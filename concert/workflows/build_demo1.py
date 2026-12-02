"""Generates concert/workflows/Concert_HCP_Terraform_Demo1.json.

    python3 concert/workflows/build_demo1.py concert/workflows/Concert_HCP_Terraform_Demo1.json

Edit this file rather than the JSON, then regenerate
(Concert Workflows / Pliant flow format, modelled on IBM's own templates)."""
import json, sys, time

TF = "system/HashiCorp/Terraform"
SLEEP = "system/Common/Sleep"


def comment(text):
    return {"action": "comment", "value": text}


def assign(name, var, value):
    return {"action": "assign", "name": name, "variable": var, "value": value}


def fn(name, code):
    return {"name": name, "function": code}


def act(action, block_name, **inputs):
    return {"action": action, "name": block_name,
            "inputs": [{"name": k, "value": v} for k, v in inputs.items()]}


def sleep(name, seconds="$poll_seconds"):
    return act(SLEEP, name, seconds=seconds)


def while_(name, cond, blocks):
    return {"action": "while", "name": name, "condition": cond, "blocks": blocks}


def if_(name, cond, then, else_=None):
    return {"action": "if", "name": name, "condition": cond, "then": then, "else": else_ or []}


def try_(name, body, catch):
    return {"action": "try", "name": name, "try": body, "catch": catch}


def var(name, typ, value, inp=False, out=False, required=False, meta=None):
    v = {"name": name, "required": required, "isInput": inp, "isOutput": out,
         "level": "INTERMEDIATE", "type": {"type": typ}, "value": value}
    if meta:
        v["meta"] = meta
    return v


S = json.dumps  # JS string literal for a Python string

blocks = [
    comment("Demo 1: Concert requests an infrastructure change; HCP Terraform decides, under policy, whether it happens. "
            "Mirrors scripts/demo1.sh in the TF-Concert repo."),

    comment("1. Find the workspace"),
    act(f"{TF}/Workspaces/Show Workspace by Name", "FindWorkspace",
        authKey="$tfc_auth", organization_name="$org", name="$workspace"),
    assign("SetWorkspaceId", "$workspace_id", "$FindWorkspace.result.data.id"),

    comment("2. Find the workspace variable and update it"),
    act(f"{TF}/Workspace Variables/List Variables", "ListVars",
        authKey="$tfc_auth", workspace_id="$workspace_id"),
    fn("FindVariable",
       "const match = ($ListVars.result.data || []).find(v => v.attributes && v.attributes.key === $variable_key);\n"
       "if (!match) { throw new Error('Workspace variable ' + $variable_key + ' not found on ' + $workspace); }\n"
       "$variable_id = match.id;\n"
       "$previous_value = match.attributes.value;"),
    act(f"{TF}/Workspace Variables/Update Variables", "UpdateVar",
        authKey="$tfc_auth", workspace_id="$workspace_id", variable_id="$variable_id",
        body='{\n    "data": {\n        "id": $variable_id,\n        "type": "vars",\n        "attributes": { "value": $variable_value }\n    }\n}'),

    comment("3. Queue a run whose message names Concert as the source"),
    act(f"{TF}/Runs/Create a Run", "CreateRun",
        authKey="$tfc_auth",
        body='{\n    "data": {\n        "type": "runs",\n        "attributes": { "message": "Requested by IBM Concert: set " + $variable_key + " = " + $variable_value },\n'
             '        "relationships": { "workspace": { "data": { "type": "workspaces", "id": $workspace_id } } }\n    }\n}'),
    fn("SetRunDetails",
       "$run_id = $CreateRun.result.data.id;\n"
       "$run_url = $tfc_host + '/app/' + $org + '/workspaces/' + $workspace + '/runs/' + $run_id;"),

    comment("4. Wait until the plan and Terraform policy checks are done. 'Confirmable' can appear at status "
            "'planned' before the policy stage starts, so a run sitting in 'planned' is only accepted after a few polls."),
    while_("WaitForPlanAndPolicy", "!$plan_done", [
        sleep("PollDelay"),
        act(f"{TF}/Runs/Get Run Details", "GetRun", authKey="$tfc_auth", run_id="$run_id"),
        fn("EvaluateRun",
           "const a = $GetRun.result.data.attributes;\n"
           "$run_status = a.status;\n"
           "const confirmable = !!(a.actions && a.actions['is-confirmable']);\n"
           "const finished = ['applied','errored','discarded','canceled','force_canceled','planned_and_finished','planned_and_saved','policy_soft_failed'];\n"
           "const needsDecision = ['tf_policy_override','policy_override','post_plan_awaiting_decision','pre_apply_awaiting_decision'];\n"
           "$polls = $polls + 1;\n"
           "if (confirmable && $run_status === 'planned') { $planned_polls = $planned_polls + 1; } else { $planned_polls = 0; }\n"
           "if (finished.includes($run_status) || needsDecision.includes($run_status)) { $plan_done = true; }\n"
           "else if (confirmable && ($run_status !== 'planned' || $planned_polls >= 3)) { $plan_done = true; }\n"
           "else if ($polls >= $max_polls) { $plan_done = true; $timed_out = true; }"),
    ]),

    comment("5. Decide what happened"),
    if_("IfTimedOut", "$timed_out", [
        fn("ReportTimeout", "$outcome = 'timeout';\n$message = 'Run did not finish planning in time (status ' + $run_status + '). See ' + $run_url;"),
    ], [
        if_("IfBlocked", "$run_status === 'errored'", [
            fn("ReportBlocked",
               "$outcome = 'blocked_by_policy';\n"
               "$message = 'BLOCKED BY POLICY: HCP Terraform refused ' + $variable_key + ' = ' + $variable_value + '. Nothing was changed in the cloud. See ' + $run_url;"),
        ], [
            if_("IfNoChanges", "$run_status === 'planned_and_finished'", [
                fn("ReportNoChanges", "$outcome = 'no_changes';\n$message = $variable_key + ' was already ' + $variable_value + '; nothing to apply.';"),
            ], [
                if_("IfNeedsOverride", "['tf_policy_override','policy_override'].includes($run_status)", [
                    fn("ReportOverride", "$outcome = 'policy_override_required';\n$message = 'A mandatory_overridable policy failed; an authorized user must override it in HCP Terraform: ' + $run_url;"),
                ], [
                    if_("IfOtherEnd", "['discarded','canceled','force_canceled','policy_soft_failed'].includes($run_status)", [
                        fn("ReportOtherEnd", "$outcome = $run_status;\n$message = 'Run ended as ' + $run_status + ' before apply: ' + $run_url;"),
                    ], [
                        comment("6. Policies passed and the run is waiting to be applied"),
                        if_("IfApplyViaApi", "$apply_via === 'api'", [
                            comment("Concert confirms the apply. Retries while HCP Terraform briefly answers 409 'transition not allowed'."),
                            while_("ConfirmApply", "!$apply_sent && $apply_tries < 12", [
                                fn("CountTry", "$apply_tries = $apply_tries + 1;"),
                                try_("TryApply", [
                                    act(f"{TF}/Runs/Apply a Run", "ApplyRun", authKey="$tfc_auth", run_id="$run_id",
                                        body='{ "comment": "Approved in IBM Concert workflow" }'),
                                    assign("MarkApplySent", "$apply_sent", "true"),
                                ], [
                                    sleep("RetryDelay"),
                                ]),
                            ]),
                            if_("IfApplyNotSent", "!$apply_sent", [
                                fn("FailApply", "throw new Error('HCP Terraform did not accept the apply. Confirm it in the UI: ' + $run_url);"),
                            ]),
                        ], [
                            fn("NoteWaitingForHuman", "$message = 'Waiting for a human to click Confirm & apply: ' + $run_url;"),
                        ]),

                        comment("7. Wait for the apply to finish"),
                        assign("ResetPolls", "$polls", "0"),
                        assign("ResetDone", "$apply_done", "false"),
                        while_("WaitForApply", "!$apply_done", [
                            sleep("ApplyPollDelay"),
                            act(f"{TF}/Runs/Get Run Details", "GetRunAfterApply", authKey="$tfc_auth", run_id="$run_id"),
                            fn("EvaluateApply",
                               "$run_status = $GetRunAfterApply.result.data.attributes.status;\n"
                               "$polls = $polls + 1;\n"
                               "if (['applied','errored','discarded','canceled','force_canceled'].includes($run_status)) { $apply_done = true; }\n"
                               "else if ($polls >= $max_apply_polls) { $apply_done = true; $timed_out = true; }"),
                        ]),
                        fn("ReportApply",
                           "if ($run_status === 'applied') {\n"
                           "  $outcome = 'applied';\n"
                           "  $message = 'APPLIED: ' + $variable_key + ' = ' + $variable_value + ' (was ' + $previous_value + '). Concert records the run and closes the loop: ' + $run_url;\n"
                           "} else if ($timed_out) {\n"
                           "  $outcome = 'timeout';\n"
                           "  $message = 'Still waiting for the apply (status ' + $run_status + '): ' + $run_url;\n"
                           "} else {\n"
                           "  $outcome = $run_status;\n"
                           "  $message = 'Run finished as ' + $run_status + ': ' + $run_url;\n"
                           "}"),
                    ]),
                ]),
            ]),
        ]),
    ]),
]

AUTH_META = {"authType": "HashiCorp/Terraform", "subType": "authentication"}
variables = [
    # inputs
    var("tfc_auth", "string", '""', inp=True, required=True, meta=AUTH_META),
    var("org", "string", json.dumps("steve-weaver-demo-org"), inp=True, required=True),
    var("workspace", "string", json.dumps("concert-demo-app"), inp=True, required=True),
    var("variable_key", "string", json.dumps("instance_type"), inp=True, required=True),
    var("variable_value", "string", json.dumps("m5.2xlarge"), inp=True, required=True),
    var("apply_via", "string", json.dumps("ui"), inp=True),
    var("tfc_host", "string", json.dumps("https://app.terraform.io"), inp=True),
    var("poll_seconds", "number", "5", inp=True),
    var("max_polls", "number", "120", inp=True),
    var("max_apply_polls", "number", "360", inp=True),
    # outputs
    var("outcome", "string", '""', out=True),
    var("message", "string", '""', out=True),
    var("run_id", "string", '""', out=True),
    var("run_url", "string", '""', out=True),
    var("run_status", "string", '""', out=True),
    # intermediate
    var("workspace_id", "string", '""'),
    var("variable_id", "string", '""'),
    var("previous_value", "string", '""'),
    var("plan_done", "boolean", "false"),
    var("apply_done", "boolean", "false"),
    var("timed_out", "boolean", "false"),
    var("apply_sent", "boolean", "false"),
    var("apply_tries", "number", "0"),
    var("polls", "number", "0"),
    var("planned_polls", "number", "0"),
]

def count_blocks(bs):
    n = 0
    for b in bs:
        n += 1
        for k in ("then", "else", "blocks", "try", "catch"):
            if isinstance(b.get(k), list):
                n += count_blocks(b[k])
    return n


out = sys.argv[1]
import os
now = int(time.time() * 1000)
flow = {
    # Must match the file name: Concert imports by file and rejects a mismatch.
    "name": os.path.splitext(os.path.basename(out))[0],
    "platform": "node",
    "blocks": blocks,
    "variables": variables,
    "meta": {
        "workerGroup": "default",
        "created": now,
        "lastUpdated": now,
        "layout": "flow",
        "updatedByUsername": "concert-demo-kit",
        "numberOfBlocks": count_blocks(blocks),
        # Flow format version, not a revision counter: Concert Workflows
        # (3.1.0) rejects the import as "unprocessable" with anything else.
        "version": 5,
        "tags": [
            {"name": "Consumer", "value": "Concert"},
            {"name": "Category", "value": "HCP Terraform demo"},
        ],
        "description": "Demo 1: Concert requests an infrastructure change (a workspace variable + a run); "
                       "HCP Terraform plans it, evaluates Terraform policy, and applies only if allowed. "
                       "Outputs: outcome (blocked_by_policy | applied | no_changes | ...), message, run_url.",
    },
    "finally": None,
}
with open(out, "w") as f:
    json.dump(flow, f, indent=2)
    f.write("\n")
print("wrote", out)

# Concert Workflows imports zips (IBM's templates ship as a zip holding the
# flow JSON at its root), so write one next to the JSON.
import os, zipfile
zpath = os.path.splitext(out)[0] + ".zip"
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
    z.write(out, arcname=os.path.basename(out))
print("wrote", zpath)
