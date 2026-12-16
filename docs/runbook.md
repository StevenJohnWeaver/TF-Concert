# Demo-day runbook

For the click-by-click presenter script, see [demo-script.md](demo-script.md).

## T-1 day

- [ ] Full dry run of both demos, then `scripts/reset.sh`
- [ ] Backup videos recorded and saved locally (not only in the cloud)
- [ ] Inspector shows CVEs on the demo instances, and the latest ingestion run of *Fetch Scan files from AWS Inspector* succeeded
- [ ] Concert Protect shows the finding on the demo instances (note the CVE to lead with)
- [ ] Team token and GitHub token not expiring this week

## T-30 minutes

```bash
scripts/preflight.sh          # must end with "ready"
```

Open these tabs, in this order:

1. Concert: Workflows, with the Demo 1 workflow open
2. HCP Terraform: `concert-demo-app` → Runs
3. Concert Protect: the AMI finding
4. GitHub: the repo's Pull requests tab
5. HCP Terraform: `concert-demo-app` → Runs (a second copy, for Demo 2)

Keep a terminal open on this repo as a fallback driver: the scripts make the
same calls as the workflows.

---

## Demo 1: Concert triggers a governed run (about 6 minutes)

| # | Do | Say |
|---|---|---|
| 1 | Show the Concert workflow canvas. | **"Concert is where the decision gets made. Watch where the change actually happens."** |
| 2 | Run the workflow with `instance_type = m5.2xlarge`. | "Someone, or something, has asked for a bigger instance." |
| 3 | Switch to HCP Terraform → Runs. Point at the run message *Requested by IBM Concert…* | **"Concert asked. It didn't get to skip the line. Same workspace, same pipeline, same policies as a human engineer."** |
| 4 | Wait for the policy check to fail. Open it: `restrict-instance-types` hard failed. | **"This is the part customers care about. Concert, or an agent, or a person, can request anything. HCP Terraform decides what's allowed, every time, with an audit trail."** |
| 5 | Back in Concert: the workflow reports *blocked by policy*. | "Concert gets the answer back and stops. Nothing changed in the cloud." |
| 6 | Run again with `t3.small`. In HCP Terraform, plan and policies pass and the run waits for confirmation. | "A compliant request gets through, but it still waits for an approval." |
| 7 | Click **Confirm & apply** (or approve in Concert, if the workflow has its own approval step). | |
| 8 | Run reaches **Applied**. Concert shows the run URL. | **"Concert gets the result back and closes the loop. One state file, one run history, no shadow Terraform running inside another tool."** |

**If the run sits in "Pending":** another run is ahead of it. Discard it in the UI
(or run `scripts/reset.sh`) and re-run.
**If the workflow errors:** drive the same beat from the terminal with
`scripts/demo1.sh m5.2xlarge`. The run looks identical in HCP Terraform.

---

## Demo 2: From a Concert Protect finding to a governed fix (about 8 minutes)

| # | Do | Say |
|---|---|---|
| 1 | Open the finding in Concert Protect: the instances, the CVE, the priority. | **"Concert Protect has found a real risk and ranked it. Knowing about a problem isn't the hard part. Fixing it safely at scale is."** |
| 2 | Show the instance tags: `tfc_workspace = concert-demo-app`. | "Every resource says which workspace owns it. That's how Concert knows where the fix goes." |
| 3 | Start the remediation workflow. | |
| 4 | Switch to GitHub: the PR from Concert, a one-line `ami_id` diff, and a body that links to the finding. | **"Concert wrote the fix as code, in the repo the team already owns. No console clicks, no side door."** |
| 5 | Wait for the HCP Terraform check on the PR to go green. Click *Details* to show the plan: instances replaced, policies passed. | **"Before anyone merges, HCP Terraform shows exactly what will change and confirms it meets policy. The reviewer approves a known change, not a guess."** |
| 6 | Approve and merge the PR. | |
| 7 | HCP Terraform: the merge run plans and waits. Confirm & apply. | |
| 8 | Concert: the finding is marked remediated, with links to the PR and the run. | **"Insight to action in one loop. Concert decided what to fix, HCP Terraform governed how, and both sides have the audit trail."** |

**Optional failure beat** (before step 3, or as an encore): run it with a typo'd
or unapproved AMI. The PR check goes red with `approved-amis` failed.
"It's the same message as Demo 1, now in a GitOps flow."

**Timing:** replacing the instances takes about 1–2 minutes. Fill the time with
the architecture slide, or cut to the backup video at step 7.

---

## Reset between runs

```bash
scripts/reset.sh                                # Demo 1 back to t3.micro, open runs discarded
```

### Full reset (after Demo 2 has applied)

Demo 2 leaves the stack on the patched AMI. To run it again you need the
vulnerable image back, and the policy, correctly, won't allow that. So:

1. Add the vulnerable AMI back to `approved_amis` in `bootstrap/demo.auto.tfvars`, commit, and confirm the `concert-demo-bootstrap` run.
2. `source .env && scripts/reset.sh --ami "$VULNERABLE_AMI"`. This commits to `main` and closes leftover `concert/*` PRs.
3. Confirm the resulting run in HCP Terraform.
4. Remove the vulnerable AMI from `approved_amis` again, commit, and confirm the `concert-demo-bootstrap` run.
5. Clear Concert: run the **Concert_Clear_Host_Findings** workflow (default `hosts_json` = both demo hosts). It deletes the hosts' findings, assessments and tickets.
   Or, for a full clean-out: Protect → **Environment inventory** → delete `aws-sandbox-us-east-1`, then **Define environment → From resources** again with the same name (description `Concert and HCP Terraform demo sandbox, AWS us-east-1`, purpose Development, no tags). The name must match exactly: uploads to a missing environment are accepted but produce nothing.
6. Wait for Inspector to scan the new instances (Inspector → Resources coverage), then run *Ingest_Inspector_Findings_to_Concert* so Protect shows the findings again.

The instances keep fixed private IPs (`private_ip_host_number`, default
`.200` and `.201` in their subnets) and Concert names them after their Name tag
(`concert-demo-app-1`, `-2`), so a rebuild updates the same two hosts instead
of adding new ones.

After Demo 2, the ingestion workflow handles the "clean" case itself: a demo
host with no findings in the Inspector report has its old findings deleted in
Concert (set the workflow's `concert_auth` input; `expected_hosts_json` lists
the two demo hosts). Without that, a ConcertDef scan can't say "clean" and the
fixed CVEs would stay open.

**Timing:** after the ingestion run, Protect's event log shows the *VM scan
(Ingestion)* as *Processing completed* within a minute, but the findings only
appear under **Protect → Vulnerability → Host CVE findings** after the next
*Fact findings / Vulnerability impact table sync* jobs. In this instance they
ran every two hours. Re-ingest at least **2–3 hours before** a demo.

Or keep a third AMI around and treat each rehearsal as "patched → newer patched".

## If everything is down

Play the backup video and tell the story over it. Don't troubleshoot live.
