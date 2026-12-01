# Research: the demo guide's open questions

Researched 1 December 2026. Primary sources are the IBM Automation Library
(the integration packages and workflow templates Concert Workflows installs)
and the IBM Ideas portal. IBM's product docs at ibm.com/docs couldn't be
fetched (they block automated readers), so check anything marked
**verify** in your Concert instance.

## 1. Native HCP Terraform / GitHub blocks, or generic HTTP blocks?

**Native. Use the integrations.**

- The **HashiCorp** integration (`HashiCorp_1.0.67.pli`, 13 Oct 2026; products HCL, HCP Packer, Nomad, Terraform, Vault) has a **"HashiCorp Terraform"** connection (User API token + optional Host for TFE) and several hundred Terraform blocks covering the HCP Terraform API. They include everything both demos need:
  - Workspaces → Show Workspace by Name
  - Workspace Variables → List / Update Variables
  - Runs → Create a Run, Get Run Details, Apply a Run, Discard a Run, List Runs in a Workspace (with a `search[commit]` input)
  - Task Stages and Results → List the Task Stages in a Run
  - Policy Evaluations → List Policy Evaluations in the Task Stage, List Policy Outcomes
  - Policy Checks (legacy Sentinel), Run Tasks, No-code Provisioning
- Each block is a thin wrapper: its metadata names the API endpoint (e.g. `POST /api/v2/runs`) and its `Body` input is the API's JSON:API payload. So the curl scripts in this repo map one-to-one onto blocks.
- The **Github** integration (`Github_1.0.56.pli`, 738 blocks) has Git → Get/Create Ref, Repos → Get Branch / Get Content / Create Or Update File Contents / Get Combined Status For Ref, and Pulls → Create / Get / Merge. Its connection takes an access token only. A separate Ideas-portal entry asks for GitHub App auth.
- There's also a **FaaS Terraform** integration (6 actions). That's the embedded engine the guide deliberately avoids.
- PLI packages need Concert Workflows **3.2.0+**. Earlier releases use the `.ssi.zip` packages.

**Verify:** that the "User API token" field accepts a **team** token. It's the same 90-character format, so it should; use the connection's Test Auth.

## 2. No-code provisioning in Concert Workflows ("Delivered")

**Real.** Ideas portal entry *RNA-I-196, "Please add Terraform no-code
provisioning API to Concert Workflows"* has status **Delivered**. The HashiCorp
integration's changelog for 1.0.40 says: *"…No-Code Provisioning Blocks on
Terraform integration"*, and the package has a *No-code Provisioning* folder
with 7 blocks (Create a No-code Module Workspace, Initiate a No-code Workspace
Update, Read Workspace Upgrade Plan Status, Confirm and Apply a Workspace
Upgrade Plan, and three admin blocks).

**Implication:** a no-code variant of Demo 1 is possible: Concert provisions a
new workspace from an approved module. It needs a no-code-enabled module in
the private registry. Not built yet; see the end of `concert/workflow-demo1.md`.

## 3. Can a Concert Protect finding trigger a workflow?

**Not directly, in IBM's own design. Findings become approved remediation
actions, which a scheduled master workflow picks up.** From IBM's
Vulnerability templates (`IBM/Concert` repo, tag v3.1.0,
`concert-workflows/Vulnerability/Remediation/`):

- `Remediation_Master` uses **IBM → Concert v2 → Action Insights → Search in Actions** to fetch actions in state `approved`, sets them `in_progress`, prepares `input_json_data` by action subtype, calls the patch sub-workflow, and writes the result with **Update Existing Action**.
- `Monitor Remediation Action Status` handles actions with `action_type == "pull_request"` by checking the PR (Github → Pulls → Get), and handles subtypes `os`, `webserver` and **`machine_image`**.
- `Dockerfile Base Image Upgrade` is the closest template to Demo 2: it reads `input_json_data.recommendations.meta_data`, gets the branch, creates a ref, edits a file, commits it, opens a PR and sends the PR URL back to Concert.
- Statuses used: `approval_awaiting`, `approved`, `scheduled`, `in_progress`, `success`, `failed`, `rejected`.

**Implication:** build Demo 2 as a sub-workflow in that shape, run it directly
while developing, and if your instance creates `machine_image` actions from
the AMI finding, let the master workflow dispatch it. That gives the "approve
in Concert Protect → fix happens under HCP Terraform governance" beat.

**Verify:** whether your Concert instance generates a remediation action for an
EC2/AMI finding, and what `input_json_data` looks like for it.

## 4. The Nov 10 HashiCorp blog post: is there a ready integration?

**No mechanism to use yet.** The post is *"From insight to action: improving
infrastructure risk posture with Terraform and Concert"* (Mitchell Ross,
10 Nov 2026). It describes the same idea at a high level: Concert Protect
prioritizes, then *"integrations with Terraform provide a governed path for
making the required infrastructure changes"*, and *"teams can use established
Terraform workflows to plan changes, evaluate them against policy, and execute
them consistently"*. It gives no setup steps, availability status or tier.
Several items are future-tense (Claude Mythos findings in Concert Protect).

Related and in preview / limited availability: **HCP Terraform powered by
Infragraph**, which Concert can ingest cloud topology from. HashiCorp has
shown a demo where Concert Protect finds a vulnerability, Infragraph traces it
to infrastructure and the Packer image, and IBM Bob works with HCP Terraform to
deploy the fix.

**Implication:** keep the custom Demo 2. Use the blog post's language in your
framing, since it matches the guide's story. If you can get Infragraph
preview access, it could replace the `tfc_workspace` tag lookup with a
graph-based "which workspace owns this" lookup.

## 5. Matching the post-merge run

**Solved:** `GET /workspaces/{id}/runs?search[commit]=<merge sha>`. This is a
documented filter, and the native "List Runs in a Workspace" block exposes it
as an input. `scripts/demo2.sh` uses it.

## Stretch: run task calling Concert

The HashiCorp integration has Run Tasks blocks (create, associate with a
workspace), so Concert can register itself as a run task. Concert would still
need a workflow endpoint that answers HCP Terraform's run-task callback. Not
built.

## Sources

- IBM Automation Library: [HashiCorp](https://automation-library.ibm.com/integrations/HashiCorp), [Github](https://automation-library.ibm.com/integrations/Github), [FaaS Terraform](https://automation-library.ibm.com/integrations/FaaS%20Terraform), [Vulnerability workflows](https://automation-library.ibm.com/workflows)
- IBM workflow templates: [IBM/Concert v3.1.0 `concert-workflows/Vulnerability`](https://github.com/IBM/Concert/tree/v3.1.0/concert-workflows/Vulnerability)
- IBM Ideas: [RNA-I-196 (no-code, Delivered)](https://automation-management.ideas.ibm.com/ideas/RNA-I-196), [RNA-I-108](https://automation-management.ideas.ibm.com/ideas/RNA-I-108)
- HashiCorp: [From insight to action… (10 Nov 2026)](https://www.hashicorp.com/en/blog/from-insight-to-action-improving-infrastructure-risk-posture-with-terraform-and-c)
- IBM: [Introducing IBM Concert platform](https://www.ibm.com/new/announcements/from-insight-to-action-closing-the-gap-in-modern-it-operations), [Terraform FaaS blocks (docs)](https://www.ibm.com/docs/en/concert/3.0.x?topic=blocks-terraform-faas), [Auto-remediation using Concert Workflows (docs)](https://www.ibm.com/docs/en/concert?topic=dimension-auto-remediation-using-concert-workflows)
- Coverage: [TechTarget: Infrastructure anchors new IBM agentic security stack](https://www.techtarget.com/news/infrastructure-anchors-new-ibm-agentic-security-stack/873130/), [HashiCorp demo post on X](https://x.com/HashiCorp/status/2115778678256709949)
