# Setup: from nothing to a rehearsable demo

Follows the build order in the demo guide. Budget half a day, most of it
waiting on AWS and HCP Terraform.

## What you need

| | |
|---|---|
| HCP Terraform | An org on **Standard or above** (policies and teams), and an organization-owner token for the bootstrap workspace |
| GitHub | A repo for this kit, connected to HCP Terraform through the GitHub App or an OAuth VCS provider |
| AWS | A sandbox account, plus temporary admin keys for the bootstrap's first run |
| Tools | `curl`, `jq`, `base64` for the scripts; `tfpolicy` CLI for policy tests; `aws` CLI to list AMIs. No local Terraform: everything runs in HCP Terraform. |
| Concert | An instance with Workflows enabled, and Concert Protect with findings on EC2 instances (Demo 2) |

## 1. Pick the two AMIs

Demo 2 needs a "vulnerable" image (what the stack starts on) and a "patched"
image (the fix). Two Amazon Linux 2023 releases a few months apart work well:

```bash
aws ec2 describe-images --owners amazon --region us-east-1 --include-deprecated --no-cli-pager --filters "Name=name,Values=al2023-ami-2023.*-kernel-6.1-x86_64" --query 'sort_by(Images,&CreationDate)[].[ImageId,Name,CreationDate]' --output text | awk '{m=substr($3,1,7); if (!(m in seen)) {seen[m]=1; print}}'
```

This lists the first kernel-6.1 build of each month. Use the same kernel line
for both images, so the fix is purely "old build → patched build".
`--include-deprecated` is needed because AWS hides older AMIs from listings
once they're deprecated, though you can still launch them by ID.

Pick one from **4–8 months ago** as **vulnerable** (a build only a few weeks
old will have few CVEs for Inspector to find), and the newest build as
**patched**. If Concert
Protect in your environment reports a real CVE on a particular image, use that
image. A real finding makes a much better story than a made-up one.

## 2. Put the kit in GitHub

Push this directory to a new repo. Put the vulnerable AMI in
`terraform/terraform.tfvars` and commit it to `main`.

## 3. Bootstrap in HCP Terraform

Everything runs in HCP Terraform. The bootstrap is a workspace of its own,
connected to this repo, and its settings are in the committed file
`bootstrap/demo.auto.tfvars`. You never run `terraform` locally.

### 3.1 Check the settings

`bootstrap/demo.auto.tfvars` is already filled in: repo, region and both AMIs.
Leave both AMIs in `approved_amis` for now.

The bootstrap creates two more VCS-connected things (the `concert-demo-app`
workspace and the policy set). They reuse the GitHub connection of the
bootstrap workspace itself, so there's nothing to set. To use a different
connection, set `github_app_installation_id` or `vcs_oauth_token_id` in the file.

### 3.2 Create the bootstrap workspace

In HCP Terraform: **Workspaces → New → Workspace → Version Control Workflow**.

- Repository: **TF-Concert**
- Workspace name: **`concert-demo-bootstrap`** (must match `bootstrap_workspace_name` in the tfvars file)
- Advanced options:
  - Terraform working directory: **`bootstrap`**
  - VCS triggers: *Only trigger runs when files in specified paths change*, with pattern **`bootstrap/**/*`**
  - Apply method: **Manual apply**

Don't start a run yet.

### 3.3 Add the workspace variables

On `concert-demo-bootstrap` → **Variables**, add these as **Environment variables**:

| Key | Value | Sensitive |
|---|---|---|
| `TFE_TOKEN` | **your user API token** (User settings → Tokens). You must be an organization owner, and your HCP Terraform account must be linked to GitHub through the GitHub App, which it is if you created this workspace with the GitHub App. Team and organization tokens can't create GitHub App-connected workspaces or policy sets. | yes |
| `AWS_ACCESS_KEY_ID` | sandbox admin key, **for the first run only** | yes |
| `AWS_SECRET_ACCESS_KEY` | its secret | yes |
| `AWS_SESSION_TOKEN` | only if the keys are temporary (SSO / assumed role) | yes |

The AWS keys are temporary. The first run creates an IAM role the bootstrap
workspace can assume itself, and step 3.5 switches it over.

### 3.4 First bootstrap run

**Actions → Start new run**. Review the plan, then **Confirm & apply**. It
creates:
- the `concert-demo-app` workspace (VCS, working directory `terraform`, Terraform 1.17, auto-apply off) and its variables;
- AWS dynamic credentials for both workspaces;
- the Terraform policy set (reads `policies/`) and its `approved_amis` parameter;
- the `ibm-concert` team and its token;
- the Amazon Inspector setup (step 3b).

If the first run fails with **EntityAlreadyExists** on the OIDC provider, the
account already has one for `app.terraform.io`. Set `create_oidc_provider =
false` in `demo.auto.tfvars`, commit, and run again. The existing provider
must list `aws.workload.identity` as an audience (IAM → Identity providers),
which it does if it was set up for HCP Terraform dynamic credentials.

### 3.5 Switch the bootstrap to dynamic AWS credentials

On `concert-demo-bootstrap` → **Variables**:

1. Add environment variable `TFC_AWS_PROVIDER_AUTH` = `true`.
2. Add environment variable `TFC_AWS_RUN_ROLE_ARN` = the `bootstrap_aws_run_role_arn` value from the workspace's **Outputs** tab.
3. **Delete** `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (and `AWS_SESSION_TOKEN`). Static keys take precedence over dynamic credentials, so they must go.
4. Start a new run. It should plan with **no changes**, which proves the role works.
5. Deactivate the temporary access key in AWS IAM.

### 3.6 First deploy of the app stack

The approved-AMI policy checks every instance a run *creates*, and the
first deploy creates instances on the vulnerable image. That's why both AMIs
are approved for now.

1. On `concert-demo-app`: **Actions → Start new run**.
2. Check the **Terraform policy** result on the run: both policies should pass. If `approved-amis` **errors** instead, the policy set parameter wasn't read as a list. Put the AMI list in the `default` of `input "approved_amis"` in `policies/approved-amis.policy.hcl`, commit, and run again.
3. **Confirm & apply**. Two `t3.micro` instances come up on the vulnerable AMI.

### 3.7 Lock the image list down

In `bootstrap/demo.auto.tfvars`, delete the vulnerable AMI (the second line of
`approved_amis`) and commit. That triggers a run on `concert-demo-bootstrap`;
confirm it. From then on, the running instances are left alone (an in-place
update isn't a create), but nothing new can be built from the vulnerable image.

### 3.8 Collect the secrets

The team token and Concert's AWS secret key are sensitive outputs, so the
UI won't show them. Read them through the API with the same owner token you
used for `TFE_TOKEN`:

```bash
BOOTSTRAP_TOKEN=<owner token> TFC_ORG=<your org> WRITE_ENV=1 scripts/bootstrap-outputs.sh
```

This prints:
- the **team token**: put it in Concert's *HashiCorp Terraform* authentication. With `WRITE_ENV=1` it's also written to `.env` as `TFC_TOKEN`.
- Concert's **AWS access key and secret** (step 3b);
- the **Inspector workflow inputs** (step 3b).

## 3b. Real findings: Amazon Inspector → Concert Protect

Demo 2 opens on a Concert Protect finding, so Protect needs real
vulnerability data on the demo instances. The bootstrap (`bootstrap/inspector.tf`)
already did the AWS side:

- an SSM instance profile on the app instances (Inspector scans EC2 through Systems Manager);
- Inspector EC2 scanning turned on (`manage_inspector_enablement = false` if your account's Inspector is managed elsewhere);
- an S3 bucket and KMS key for findings reports;
- an IAM user that Concert uses to fetch reports.

The instances get the instance profile from their first deploy (step 3.6).

**1. Wait for Inspector to scan.** In the AWS console, go to Inspector →
Resources coverage → EC2. Both instances should show as *Actively monitoring*,
then findings appear under Findings → By instance. If coverage says *Unmanaged
EC2 instance*, SSM can't reach them yet: give it 10–15 minutes after the
profile is attached. If you picked an AMI that's only a few months old,
there may be few findings; an older AL2023 release gives a better story.

**2. Import the AWS integration into Concert Workflows.** It isn't in your
integrations list. On Concert Workflows 3.1.0, use the `.ssi.zip` package
from [automation-library.ibm.com/integrations/AWS](https://automation-library.ibm.com/integrations/AWS)
(PLI packages need 3.2.0+), then Integrations → **Import**.

**3. Create the AWS authentication.** Authentications → Create → Service
**Amazon Web Services**. Use the access key ID and secret from
`scripts/bootstrap-outputs.sh` (step 3.8). Leave Session Token empty, and test it.

**4. Import the ingestion workflow, fixed.** Use a patched copy of IBM's
*Fetch Scan files from AWS Inspector* (v3.1.0, matching your Concert version),
not the original. Build it with:

```bash
python3 concert/workflows/patch_inspector_template.py
```

Then import `concert/workflows/Fetch_Scan_files_from_AWS_Inspector_csvfix.zip`.
The original splits Inspector's CSV on every comma, but quoted fields such as
**Resource Tags** contain commas, and ours always do (the default tags). That
shifts every later column. Concert accepts the upload but gets findings with no
CVE, package or resource type, so **nothing shows up in Protect**. The patched
copy parses CSV properly, filters the report to `tfc_workspace =
concert-demo-app`, and defaults to CSV. (The original's JSON path didn't
produce host findings either.)

**5. Run it** with the *Inspector workflow inputs* from `scripts/bootstrap-outputs.sh`:

| Input | Value |
|---|---|
| `awsAuth` | the AWS authentication's authKey |
| `aws_region` | e.g. `us-east-1` |
| `BUCKET_NAME` | `inspector_workflow_inputs.BUCKET_NAME` |
| `BUCKET_ARN` | **the KMS key ARN** (`inspector_workflow_inputs.BUCKET_ARN`). The template passes this input to Inspector as `kmsKeyArn`, whatever its name says. |
| `keyPrefix` | `reports` |
| `REPORT_FORMAT` | `CSV` (the default in the patched copy) |
The patched copy also has three settings, as constants at the top of its
**Function_1** block (edit them there): `SEVERITIES = "CRITICAL,HIGH"` (`""`
ingests everything), `SLIM_COLUMNS = true` (empties long text columns) and
`MAX_UPLOAD_MB = 8` (stops with an error rather than uploading more).

Why: an Inspector report for a months-old image is large. The
demo's was 14 MB with 3,116 findings, and splitting multi-package findings
doubles it. Concert accepted a 30 MB upload as *Processing completed* but
created **no findings**. With the defaults, the demo's report becomes 1.3 MB:
1,402 rows covering 293 HIGH CVEs.
| `is_s3_regional_endpoint` | `true` |

**Already done in the patched copy: export only the demo instances.** IBM's
template asks Inspector for every finding in the account (`"filterCriteria":
{}`), so other instances in the sandbox would show up in Concert Protect too.
The patch sets `filterCriteria` in its report blocks to:

```json
"filterCriteria": {
    "resourceTags": [
        { "comparison": "EQUALS", "key": "tfc_workspace", "value": "concert-demo-app" }
    ]
}
```

Every demo resource carries that tag (the provider's `default_tags`), so the
report contains just the two app instances.

The workflow asks Inspector for a findings report, waits for it in S3, and
uploads it to Concert as a VM scan. The upload block in the template has no
auth input, so it uses Concert Workflows' own connection to Concert. If that
step fails with an auth error, set its `authKey` to your IBM Concert API Key
authentication.

**6. Check Concert Protect** (**Vulnerability → Host CVE findings**, not the
Application tab, because the template uploads a VM scan). Protect's **Event log**
shows the upload as *VM scan (Ingestion)* within a minute, but the findings
appear only after the next findings sync jobs, which can take up to a couple
of hours. The instances' CVEs should appear, with the
instances tagged `tfc_workspace = concert-demo-app`. Note the CVE you want to
lead with on stage.

## 4. Test every call with curl (the scripts)

```bash
cp .env.example .env    # fill in TFC_ORG, TFC_TOKEN, GITHUB_TOKEN, AMIs
scripts/preflight.sh
scripts/demo1.sh m5.2xlarge      # expect: BLOCKED BY POLICY (exit 2)
scripts/demo1.sh t3.small        # expect: APPLIED
scripts/reset.sh
```

For Demo 2:

```bash
source .env && scripts/demo2.sh "$PATCHED_AMI" CVE-REHEARSAL-1
```

Every API call is printed as it runs. That printout is your spec for the Concert
workflow steps.

You can rehearse the scripts with **no accounts at all** against the built-in
mock: `tests/rehearse_offline.sh`.

Policy tests. Install the `tfpolicy` CLI from
[releases.hashicorp.com/tfpolicy](https://releases.hashicorp.com/tfpolicy/), then:

```bash
tfpolicy validate --policies=policies
tfpolicy test --policies=policies --tests=policy-tests
```

All six cases should pass. Three of them are expected failures: `m5.2xlarge`,
an unlisted instance type, and an unapproved AMI.

## 5. Concert credentials

Store these credentials in Concert (Workflows → Authentications):

- **HCP Terraform team token** (from step 3). Concert gets the team's access,
  and that team can only write to `concert-demo-app`.
- **GitHub token**: a fine-grained PAT (or GitHub App) on this repo only, with
  Contents read/write, Pull requests read/write and Commit statuses read.
- **IBM Concert API Key**: for the Action Insights blocks that update the
  remediation action (Demo 2, step 13).
- **Amazon Web Services**: the access key from `bootstrap` (step 3b), for the
  Inspector ingestion workflow.

## 6. Build the Concert workflows

Install the **HashiCorp** and **Github** integrations from the IBM Automation Library first (see [`research.md`](research.md)).

Follow [`concert/workflow-demo1.md`](../concert/workflow-demo1.md), then
[`concert/workflow-demo2.md`](../concert/workflow-demo2.md). Run each workflow
while watching the matching script's output, and compare them call by call.

## 7. Dry run and record

Follow [`runbook.md`](runbook.md) end to end twice, then record the backup videos.
