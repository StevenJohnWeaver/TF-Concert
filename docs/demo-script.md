# Demo script: IBM Concert + HCP Terraform

What to click, what to type, what you'll see and what to say, for a recording
or a live run. The full talk track (about 10 minutes) is in
[demo-script.docx](demo-script.docx), built by `node docs/build_demo_script_docx.js`. **⏸** marks a good place to
pause the recording while something runs.

---

## Before you record (start 3 hours ahead)

Concert can take up to 2 hours to show freshly ingested findings, so the reset
has to happen well before you record.

1. **Approve the June image** (`ami-0152204c1a187337c`) in
   `bootstrap/demo.auto.tfvars`, push, and confirm the `concert-demo-bootstrap` run.
2. **Reset the app stack:**
   ```bash
   source .env && scripts/reset.sh --ami ami-0152204c1a187337c
   ```
   This sets `instance_type` back to `t3.micro`, closes leftover `concert/*` PRs and
   commits the June image to `terraform.tfvars`. Confirm the `concert-demo-app` run:
   2 instances replaced, still on `172.31.80.200` and `172.31.0.201`.
3. **Remove the June approval** again, push, confirm the bootstrap run. Only the
   December image (`ami-0e44ec6b0201b9709`) and the November one stay approved.
4. **Wait for Inspector** to scan the new instances (Inspector → Resources
   coverage, about 15–30 minutes). Findings should show for both.
5. **Run `Ingest_Inspector_Findings_to_Concert`** with `concert_auth` set. Expect
   *SUCCESS: about 2,000 rows*.
6. **Check Concert** (Protect → Vulnerability, or Environments →
   `aws-sandbox-us-east-1` → Hosts): both hosts show findings. **Pick the CVE to
   lead Demo 2 with:** a HIGH or CRITICAL one on both hosts with a fix available,
   and note its ID.

## Right before recording

- `scripts/preflight.sh` ends with "ready".
- Browser tabs, in order:
  1. Concert → Workflows (Demo 1 workflow)
  2. HCP Terraform → `concert-demo-app` → Runs
  3. Concert → Protect → Vulnerability, filtered to your CVE
  4. GitHub → TF-Concert → Pull requests
- Close notifications. Zoom the browser to 125% so text reads on video.
- Don't show `.env`, the bootstrap outputs, or any token.

---

## Opening (30 seconds)

> **Say:** "Two products, two jobs. IBM Concert understands the applications and
> decides what needs to change. HCP Terraform is how infrastructure changes
> safely: every change is planned, checked against policy, approved and
> recorded. In the next fifteen minutes, I'll show Concert asking for changes,
> and HCP Terraform deciding what's allowed."

---

## Demo 1: Concert requests a change; policy decides (about 6 minutes)

**1. Show the workflow** (tab 1).
> "This is a Concert workflow. Think of it as Concert's hands. Today it's acting
> on a request to resize our app servers. Watch where the change actually happens."

**2. Run it with a size policy doesn't allow.** Inputs:

| Input | Value |
|---|---|
| `tfc_auth` | your HashiCorp Terraform authentication |
| `variable_value` | `m5.2xlarge` |
| `apply_via` | `ui` |
| (others) | defaults |

> "Someone, or something, an AI agent for example, has asked for a much bigger server."

**3. Switch to HCP Terraform → Runs** (tab 2). Open the new run and point at its
message: *Requested by IBM Concert*.
> "Concert didn't log in to AWS. It asked HCP Terraform, and it didn't get to
> skip the line: same workspace, same pipeline, same policies as any engineer."

**4. The policy check fails.** Open it: `allowed_instance_types` (mandatory) failed.
> "This is the part that matters. Anyone, or anything, can *request* a change.
> HCP Terraform decides what's *allowed*, every time, and records it."

**5. Back in Concert:** the output says `outcome: blocked_by_policy`, with the
run link.
> "Concert gets the answer back. Nothing changed in the cloud."

**6. Run again with `variable_value = t3.small`.** In HCP Terraform the plan passes
policy and stops at **Needs confirmation**.
> "A compliant request goes through, but it still waits for a person to approve it."

**7. Click Confirm & apply**, add a comment like "Approved for demo". **⏸** while
it applies (about 30 seconds).

**8. Concert shows `outcome: applied`.**
> "Concert gets the result and closes the loop. One state file, one run history,
> one audit trail, and no shadow automation off to the side."

---

## Demo 2: From a vulnerability to a governed fix (about 8 minutes)

**1. Open the finding** (tab 3): your CVE on `concert-demo-app-1` and `-2`, its
score and priority.
> "Amazon Inspector scanned these servers, and Concert Protect pulled in the
> findings and ranked them. Here's a HIGH-severity CVE on both app servers.
> Finding problems isn't the hard part. Fixing them safely, at scale, is."

**2. Explain how Concert knows where to fix it.**
> "Every server carries a tag naming the HCP Terraform workspace that owns it.
> So Concert knows exactly which code to change, and who reviews it."

**3. Run `Concert_HCP_Terraform_Demo2`.** Inputs:

| Input | Value |
|---|---|
| `tfc_auth`, `git_auth`, `concert_auth` | your three authentications |
| `finding_id` | your CVE |
| `new_ami` | `ami-0e44ec6b0201b9709` |
| `merge_mode` | `wait` |
| `apply_via` | `ui` |

> "The fix for this CVE is the current, patched server image. Concert is going to
> propose that change, the same way an engineer would."

**4. Switch to GitHub** (tab 4): a new PR from Concert. Show the one-line diff
(`ami_id`) and the description linking the CVE.
> "Concert wrote the fix as code, in the repository the team already owns.
> No console clicks, no side door."

**5. Wait for the HCP Terraform check to go green** (about 1 minute; **⏸**). Click
*Details*: the plan replaces 2 instances, and policies passed, including
`approved_amis`.
> "Before anyone merges, HCP Terraform shows exactly what will change and
> confirms it meets policy. The reviewer approves a known change, not a guess."

**6. Merge the PR.**
> "A human stays in control of what goes to production."

**7. HCP Terraform:** the merge run plans, passes policy and waits. **Confirm &
apply.** **⏸** while the instances are replaced (about 2 minutes).

**8. Concert:** the workflow output says `outcome: remediated`, with the PR and run links.
> "Concert decided what to fix. HCP Terraform governed how. And both sides have
> the audit trail: the finding, the PR, the plan, the policy check, the approval."

**9. Closing the loop.** **⏸ Stop the recording here** and wait for Inspector to
rescan the new servers (15–30 minutes). Then run
`Ingest_Inspector_Findings_to_Concert` (with `concert_auth`) and resume on its
result: *Cleared old findings of clean hosts: concert-demo-app-1,
concert-demo-app-2*. Show the hosts in Concert with 0 CVEs.
> "The patched servers were scanned again, and they're clean. Concert's view
> updates to match. From finding to fixed, every step governed and recorded."

---

## Close (30 seconds)

> "So that's the pattern. Concert brings the insight and decides what should
> change. HCP Terraform makes every change, whether it comes from a person, a
> pipeline or an AI agent, go through the same plan, policy and approval. You get
> faster remediation without giving up control."

---

## Optional beats

- **Unapproved image** (before step 3 of Demo 2, or as an encore): run Demo 2
  with `new_ami = ami-0ea87431b78a82070`. The PR check goes red: `approved_amis`
  failed, and the workflow ends `pr_check_failed`. "Same guardrail as Demo 1,
  now in a pull-request flow." Close that PR afterwards.
- **Concert approves instead of a person:** run with `apply_via = api`. Concert
  confirms the run itself after policy passes. Use it to discuss where human
  approval belongs.

## If something goes wrong

| Problem | Do this |
|---|---|
| Demo 1 run sits in *Pending* | An older run is ahead of it: discard it, or run `scripts/reset.sh`, then re-run. |
| Demo 2 PR check never appears | Check the PR's *Checks* tab. HCP Terraform posts as `Terraform Cloud/steve-weaver-demo-org/…`. Re-run the workflow if needed. |
| A workflow errors | Drive the same step from the terminal: `scripts/demo1.sh m5.2xlarge` or `scripts/demo2.sh`. HCP Terraform looks identical. |
| Ingestion says *NOT cleared: set concert_auth* | Re-run it with `concert_auth` set. |
| Anything else, live | Switch to the backup video. Don't troubleshoot on camera. |

## After recording

To record again, repeat "Before you record". Demo 1 leaves `instance_type` at
`t3.small` and Demo 2 leaves the stack on the December image, and the reset
undoes both.
