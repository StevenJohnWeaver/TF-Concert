"""Generates concert/workflows/Concert_HCP_Terraform_Demo2.json and .zip

    python3 concert/workflows/build_demo2.py concert/workflows/Concert_HCP_Terraform_Demo2.json

Demo 2: from a Concert Protect finding to a governed fix. Mirrors
scripts/demo2.sh: find the workspace and its repo, open a PR that moves
ami_id to the patched image, wait for HCP Terraform's check on the PR, wait
for (or perform) the merge, find the run for the merge commit, apply it under
policy, and report back. Optionally updates a Concert remediation action.

Edit this file rather than the JSON, then regenerate.
"""
import json
import os
import sys
import time
import zipfile

TF = "system/HashiCorp/Terraform"
GH = "system/Github"
IBM = "system/IBM/Concert v2"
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


def sleep(name):
    return act(SLEEP, name, seconds="$poll_seconds")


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


def gh(action, name, **inputs):
    return act(f"{GH}/{action}", name, authKey="$git_auth", owner="$repo_owner", repo="$repo_name", **inputs)


def concert_update(name, status_expr, comment_expr):
    """Update the Concert remediation action, only if an action_id was given."""
    return if_(f"If{name}", "$action_id !== ''", [
        fn(f"Build{name}",
           "$action_body = { actions: [ {\n"
           "  action_id: $action_id,\n"
           f"  status: {status_expr},\n"
           "  history: JSON.stringify({ event: 'Action status update: ' + " + status_expr + ", user: 'concert-hcp-terraform-demo',\n"
           f"                           timestamp: Math.floor(Date.now() / 1000), comments: {comment_expr} }})\n"
           "} ] };"),
        try_(f"Try{name}", [
            act(f"{IBM}/Action Insights/Update Existing Action", name, authKey="$concert_auth", Body="$action_body"),
        ], [
            fn(f"Note{name}Failed", "$concert_note = 'Could not update Concert action ' + $action_id + '; see the workflow log.';"),
        ]),
    ])


blocks = [
    comment("Demo 2: Concert turns a Protect finding into a governed fix. Mirrors scripts/demo2.sh in the TF-Concert repo."),

    fn("CheckInputs",
       "$inputs_used = 'finding_id=' + $finding_id + ', new_ami=' + $new_ami + ', merge_mode=' + $merge_mode +\n"
       "  ', apply_via=' + $apply_via + ', workspace=' + $org + '/' + $workspace + (String($action_id) ? ', action_id=' + $action_id : '');\n"
       "if (!/^ami-\\S+$/.test(String($new_ami || ''))) {\n"
       "  throw new Error('Set new_ami to the image to move to (e.g. ami-02771ddfb8e749b97); received: \"' + $new_ami + '\"');\n"
       "}"),

    comment("1. Find the workspace and the repo it is connected to"),
    act(f"{TF}/Workspaces/Show Workspace by Name", "FindWorkspace",
        authKey="$tfc_auth", organization_name="$org", name="$workspace"),
    fn("ReadWorkspace",
       "const a = $FindWorkspace.result.data.attributes;\n"
       "$workspace_id = $FindWorkspace.result.data.id;\n"
       "const vcs = a['vcs-repo'] || {};\n"
       "if (!vcs.identifier) { throw new Error('Workspace ' + $workspace + ' is not connected to a VCS repo'); }\n"
       "$repo_owner = vcs.identifier.split('/')[0];\n"
       "$repo_name = vcs.identifier.split('/')[1];\n"
       "$base_branch = vcs.branch || 'main';\n"
       "$tfvars_path = (a['working-directory'] ? a['working-directory'].replace(/\\/$/, '') + '/' : '') + 'terraform.tfvars';\n"
       "const stamp = new Date().toISOString().replace(/[-:TZ.]/g, '').slice(0, 14);\n"
       "$branch = 'concert/fix-' + String($finding_id).replace(/[^A-Za-z0-9._-]/g, '-') + '-' + stamp;"),

    comment("2. Read terraform.tfvars on the tracked branch and work out the change (before creating anything)"),
    gh("Repos/Get Branch", "GetBaseBranch", branch="$base_branch"),
    gh("Repos/Get Content", "GetTfvars", path="$tfvars_path", ref="$base_branch"),
    act("system/Common/String/Base64 Decode", "DecodeTfvars",
        str="$GetTfvars.result.content.replace(/\\n/g, '')"),
    fn("EditTfvars",
       "const text = $DecodeTfvars.result;\n"
       "const re = /^(\\s*ami_id\\s*=\\s*)\"([^\"]*)\"/m;\n"
       "const m = text.match(re);\n"
       "if (!m) { throw new Error('No ami_id = \"...\" line in ' + $tfvars_path); }\n"
       "$old_ami = m[2];\n"
       "if ($old_ami === $new_ami) { throw new Error($tfvars_path + ' already uses ' + $new_ami + ' (nothing to change; no branch was created)'); }\n"
       "$new_tfvars = text.replace(re, '$1\"' + $new_ami + '\"');\n"
       "$commit_message = 'Remediate ' + $finding_id + ': move app instances from ' + $old_ami + ' to ' + $new_ami;"),
    act("system/Common/String/Base64 Encode", "EncodeTfvars", str="$new_tfvars"),

    comment("3. Create the branch and commit the change to it"),
    gh("Git/Create Ref", "CreateBranch",
       Body='{ "ref": "refs/heads/" + $branch, "sha": $GetBaseBranch.result.commit.sha }'),
    gh("Repos/Create Or Update File Contents", "CommitFix", path="$tfvars_path",
       Body='{ "message": $commit_message, "content": $EncodeTfvars.result, "sha": $GetTfvars.result.sha, "branch": $branch }'),

    comment("4. Open the pull request"),
    fn("BuildPrBody",
       "$pr_body = '**Opened by IBM Concert** to remediate finding `' + $finding_id + '`' + ($finding_url ? ' ([view in Concert](' + $finding_url + '))' : '') + '.\\n\\n' +\n"
       "  '| | |\\n|---|---|\\n' +\n"
       "  '| Finding | Instances built from `' + $old_ami + '` carry critical/high CVEs |\\n' +\n"
       "  '| Fix | Move `ami_id` to the patched image `' + $new_ami + '` |\\n' +\n"
       "  '| Owning workspace | `' + $org + '/' + $workspace + '` (from the `tfc_workspace` tag) |\\n\\n' +\n"
       "  'HCP Terraform posts a speculative plan and the Terraform policy result on this PR. Merging triggers the governed apply.';"),
    gh("Pulls/Create", "CreatePr",
       Body='{ "title": "[Concert] " + $commit_message, "head": $branch, "base": $base_branch, "body": $pr_body }'),
    fn("ReadPr",
       "$pr_number = $CreatePr.result.number;\n"
       "$pr_url = $CreatePr.result.html_url;\n"
       "$head_sha = $CreatePr.result.head.sha;"),
    concert_update("MarkInProgress", "'in_progress'", "'Fix proposed in ' + $pr_url"),

    comment("5. Wait for HCP Terraform's speculative plan and policy check on the PR. With several workspaces on one repo, "
            "HCP Terraform posts one aggregated status, 'Terraform Cloud/<org>/repo-id-...'; otherwise '.../<org>/<workspace>'."),
    assign("ResetPollsForCheck", "$polls", "0"),
    while_("WaitForPrCheck", "$check_state !== 'success' && $check_state !== 'failure' && !$timed_out", [
        sleep("CheckDelay"),
        gh("Repos/Get Combined Status For Ref", "GetPrStatus", ref="$head_sha"),
        fn("EvaluatePrStatus",
           "const sts = ($GetPrStatus.result.statuses || []);\n"
           "const mine = sts.find(s => s.context && s.context.endsWith('/' + $org + '/' + $workspace)) ||\n"
           "             sts.find(s => s.context && /^(Terraform Cloud|HCP Terraform)\\//.test(s.context) && s.context.indexOf('/' + $org + '/repo-id-') > 0);\n"
           "if (mine) {\n"
           "  $check_state = mine.state === 'error' ? 'failure' : mine.state;\n"
           "  $check_url = mine.target_url || '';\n"
           "}\n"
           "$polls = $polls + 1;\n"
           "if ($polls >= $max_polls) { $timed_out = true; }"),
    ]),

    if_("IfCheckFailed", "$check_state !== 'success'", [
        fn("ReportCheckFailed",
           "$outcome = $timed_out ? 'timeout' : 'pr_check_failed';\n"
           "$message = ($timed_out ? 'No HCP Terraform result on the PR in time. ' : 'PR check FAILED: HCP Terraform will not let this change ship as is. ') +\n"
           "  'Concert leaves the finding open and flags the PR for a human: ' + $pr_url;"),
        concert_update("MarkCheckFailed", "'failed'", "'HCP Terraform policy check failed on ' + $pr_url"),
    ], [
        comment("6. Merge: a reviewer merges in GitHub (merge_mode 'wait'), or Concert merges it (merge_mode 'api', for rehearsals)"),
        if_("IfMergeViaApi", "$merge_mode === 'api'", [
            gh("Pulls/Merge", "MergePr", pull_number="$pr_number",
               Body='{ "merge_method": "squash", "commit_title": $commit_message }'),
        ]),
        assign("ResetPollsForMerge", "$polls", "0"),
        while_("WaitForMerge", "!$merged && !$pr_closed && !$timed_out", [
            sleep("MergeDelay"),
            gh("Pulls/Get", "GetPr", pull_number="$pr_number"),
            fn("EvaluatePr",
               "$merged = $GetPr.result.merged === true;\n"
               "$pr_closed = !$merged && $GetPr.result.state === 'closed';\n"
               "$merge_sha = $GetPr.result.merge_commit_sha || '';\n"
               "$polls = $polls + 1;\n"
               "if ($polls >= $max_merge_polls) { $timed_out = true; }"),
        ]),
        if_("IfNotMerged", "!$merged", [
            fn("ReportNotMerged",
               "$outcome = $pr_closed ? 'pr_closed' : 'timeout';\n"
               "$message = ($pr_closed ? 'PR was closed without merging: ' : 'PR not merged in time: ') + $pr_url;"),
        ], [
            comment("7. Find the workspace run for the merge commit (search[commit])"),
            assign("ResetPollsForRun", "$polls", "0"),
            while_("WaitForMergeRun", "$run_id === '' && !$timed_out", [
                sleep("RunLookupDelay"),
                act(f"{TF}/Runs/List Runs in a Workspace", "FindMergeRun",
                    authKey="$tfc_auth", workspace_id="$workspace_id", search_commit_="$merge_sha"),
                fn("EvaluateMergeRun",
                   "const runs = $FindMergeRun.result.data || [];\n"
                   "if (runs.length) {\n"
                   "  $run_id = runs[0].id;\n"
                   "  $run_url = $tfc_host + '/app/' + $org + '/workspaces/' + $workspace + '/runs/' + $run_id;\n"
                   "}\n"
                   "$polls = $polls + 1;\n"
                   "if ($polls >= $max_polls) { $timed_out = true; }"),
            ]),
            if_("IfNoRun", "$run_id === ''", [
                fn("ReportNoRun", "$outcome = 'timeout';\n$message = 'No HCP Terraform run found for merge commit ' + $merge_sha;"),
            ], [
                comment("8. Wait for plan and policy, then apply. A run can look confirmable at 'planned' before the policy stage, so 'planned' is only accepted after a few polls."),
                assign("ResetPollsForPlan", "$polls", "0"),
                while_("WaitForPlanAndPolicy", "!$plan_done", [
                    sleep("PlanDelay"),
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
                if_("IfRunCanApply", "!$timed_out && !['errored','discarded','canceled','force_canceled','planned_and_finished','tf_policy_override','policy_override'].includes($run_status) && $run_status !== 'applied'", [
                    if_("IfApplyViaApi", "$apply_via === 'api'", [
                        while_("ConfirmApply", "!$apply_sent && $apply_tries < 12", [
                            fn("CountTry", "$apply_tries = $apply_tries + 1;"),
                            try_("TryApply", [
                                act(f"{TF}/Runs/Apply a Run", "ApplyRun", authKey="$tfc_auth", run_id="$run_id",
                                    body='{ "comment": "Approved in IBM Concert workflow (Demo 2)" }'),
                                assign("MarkApplySent", "$apply_sent", "true"),
                            ], [sleep("RetryDelay")]),
                        ]),
                    ]),
                    assign("ResetPollsForApply", "$polls", "0"),
                    while_("WaitForApply", "!['applied','errored','discarded','canceled','force_canceled'].includes($run_status) && $polls < $max_apply_polls", [
                        sleep("ApplyDelay"),
                        act(f"{TF}/Runs/Get Run Details", "GetRunAfterApply", authKey="$tfc_auth", run_id="$run_id"),
                        fn("EvaluateApply",
                           "$run_status = $GetRunAfterApply.result.data.attributes.status;\n$polls = $polls + 1;"),
                    ]),
                ]),
                fn("ReportRun",
                   "if ($run_status === 'applied') {\n"
                   "  $outcome = 'remediated';\n"
                   "  $message = 'REMEDIATED: ' + $finding_id + '. Instances moved from ' + $old_ami + ' to ' + $new_ami + ' via ' + $pr_url + ' and HCP Terraform run ' + $run_url;\n"
                   "} else if ($run_status === 'errored') {\n"
                   "  $outcome = 'blocked_by_policy';\n"
                   "  $message = 'The merge run was refused by HCP Terraform (policy or plan error): ' + $run_url;\n"
                   "} else {\n"
                   "  $outcome = $timed_out ? 'timeout' : $run_status;\n"
                   "  $message = 'Merge run ended as ' + $run_status + ': ' + $run_url;\n"
                   "}"),
                if_("IfRemediated", "$outcome === 'remediated'", [
                    concert_update("MarkSuccess", "'success'", "'Remediated via ' + $pr_url + ' and ' + $run_url"),
                ], [
                    concert_update("MarkFailed", "'failed'", "'Remediation did not apply: ' + $run_url"),
                ]),
            ]),
        ]),
    ]),
    fn("AppendConcertNote", "if ($concert_note) { $message = $message + ' (' + $concert_note + ')'; }"),
]

TFC_AUTH = {"authType": "HashiCorp/Terraform", "subType": "authentication"}
GIT_AUTH = {"authType": "Github", "subType": "authentication"}
CONCERT_AUTH = {"authType": "IBM/ConcertAPIKey", "subType": "authentication"}
variables = [
    # inputs
    var("tfc_auth", "string", '""', inp=True, required=True, meta=TFC_AUTH),
    var("git_auth", "string", '""', inp=True, required=True, meta=GIT_AUTH),
    var("concert_auth", "string", '""', inp=True, meta=CONCERT_AUTH),
    var("finding_id", "string", json.dumps("CVE-2026-64564"), inp=True, required=True),
    # No default on purpose: a default silently won over the value typed in Concert's run dialog.
    var("new_ami", "string", '""', inp=True, required=True),
    var("action_id", "string", '""', inp=True),
    var("finding_url", "string", '""', inp=True),
    var("org", "string", json.dumps("steve-weaver-demo-org"), inp=True, required=True),
    var("workspace", "string", json.dumps("concert-demo-app"), inp=True, required=True),
    var("merge_mode", "string", json.dumps("wait"), inp=True),
    var("apply_via", "string", json.dumps("ui"), inp=True),
    var("tfc_host", "string", json.dumps("https://app.terraform.io"), inp=True),
    var("poll_seconds", "number", "5", inp=True),
    var("max_polls", "number", "120", inp=True),
    var("max_merge_polls", "number", "720", inp=True),
    var("max_apply_polls", "number", "360", inp=True),
    # outputs
    var("outcome", "string", '""', out=True),
    var("message", "string", '""', out=True),
    var("pr_url", "string", '""', out=True),
    var("run_url", "string", '""', out=True),
    var("old_ami", "string", '""', out=True),
    var("inputs_used", "string", '""', out=True),
    var("run_status", "string", '""', out=True),
    # intermediate
    var("workspace_id", "string", '""'),
    var("repo_owner", "string", '""'),
    var("repo_name", "string", '""'),
    var("base_branch", "string", '""'),
    var("tfvars_path", "string", '""'),
    var("branch", "string", '""'),
    var("new_tfvars", "string", '""'),
    var("commit_message", "string", '""'),
    var("pr_body", "string", '""'),
    var("pr_number", "number", "0"),
    var("head_sha", "string", '""'),
    var("check_state", "string", '""'),
    var("check_url", "string", '""'),
    var("merged", "boolean", "false"),
    var("pr_closed", "boolean", "false"),
    var("merge_sha", "string", '""'),
    var("run_id", "string", '""'),
    var("plan_done", "boolean", "false"),
    var("timed_out", "boolean", "false"),
    var("apply_sent", "boolean", "false"),
    var("apply_tries", "number", "0"),
    var("polls", "number", "0"),
    var("planned_polls", "number", "0"),
    var("action_body", "object", "{}"),
    var("concert_note", "string", '""'),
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
now = int(time.time() * 1000)
flow = {
    "name": os.path.splitext(os.path.basename(out))[0],
    "platform": "node",
    "blocks": blocks,
    "variables": variables,
    "meta": {
        "workerGroup": "default", "created": now, "lastUpdated": now, "layout": "flow",
        "updatedByUsername": "concert-demo-kit", "numberOfBlocks": count_blocks(blocks), "version": 5,
        "tags": [{"name": "Consumer", "value": "Concert"}, {"name": "Category", "value": "HCP Terraform demo"}],
        "description": "Demo 2: Concert opens a PR that moves ami_id to the patched image; HCP Terraform checks it, "
                       "and the merge is applied under policy. Outputs: outcome (remediated | pr_check_failed | ...), "
                       "message, pr_url, run_url.",
    },
    "finally": None,
}
with open(out, "w") as f:
    json.dump(flow, f, indent=2)
    f.write("\n")
print("wrote", out)
zpath = os.path.splitext(out)[0] + ".zip"
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
    z.write(out, arcname=os.path.basename(out))
print("wrote", zpath)
