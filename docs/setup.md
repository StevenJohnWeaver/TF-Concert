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

**Automated (recommended):** after creating the environment (step 2 below), build and import the
ingestion workflow:

```bash
python3 concert/workflows/build_inspector_ingest.py
```

Import `concert/workflows/Ingest_Inspector_Findings_to_Concert.zip` and run it with `awsAuth`,
`aws_region` (`us-east-1`), `BUCKET_NAME`, `BUCKET_ARN` (**the KMS key ARN**) and
`environment_name` (`aws-sandbox-us-east-1`). It exports the report, converts it to ConcertDef
(CRITICAL/HIGH by default) and uploads it exactly as the UI does:
`metadata {"scanner_name":"others","environment_name":...}`. Steps 3–5 below are the same thing done by
hand, which is useful as a fallback.

**What works (confirmed):** Concert 3.1.0 doesn't process `aws_inspector`
scan uploads (the type IBM's *Fetch Scan files from AWS Inspector* template
uses). It accepts them, says *Processing completed*, and creates nothing, and
its upload form doesn't offer AWS Inspector as a source. What does work is
Concert's own **ConcertDef** VM-scan format, uploaded with **Scan source =
Others** into an **environment**. Until there's an automated workflow for
that, do it by hand. It takes about 5 minutes per rehearsal.

**2. Create the environment (once).** Protect → **Environment inventory** →
**Define environment → From resources**:
- Name: `aws-sandbox-us-east-1`
- Description: `Concert and HCP Terraform demo sandbox, AWS us-east-1`
- Purpose: e.g. Development

**3. Export the Inspector report** for the demo instances. With the AWS CLI,
using the bucket and key from `scripts/bootstrap-outputs.sh`:

```bash
aws inspector2 create-findings-report --region us-east-1 --report-format CSV --filter-criteria '{"resourceTags":[{"comparison":"EQUALS","key":"tfc_workspace","value":"concert-demo-app"}]}' --s3-destination bucketName=<BUCKET_NAME>,keyPrefix=reports,kmsKeyArn=<KMS_KEY_ARN>
```

That prints a `reportId`. After about a minute (check with `aws inspector2
get-findings-report-status --report-id <reportId>`), download it:

```bash
aws s3 cp s3://<BUCKET_NAME>/reports/<reportId>.csv inspector-report.csv
```

**4. Convert it to ConcertDef** (by default HIGH and CRITICAL only; `--severities ""` keeps everything):

```bash
scripts/inspector_to_concertdef.py inspector-report.csv concertdef.csv
```

The demo report gives 1,382 rows covering 290 CVEs on both instances, about 230 KB.

**5. Upload it.** Protect → Vulnerability → **Upload vulnerability scan**:
- *Virtual machine*
- Scan source **Others**
- environment `aws-sandbox-us-east-1`
- the file `concertdef.csv`

**6. Check.** The findings appear straight away under **Host CVE findings**,
listed by the instances' private IPs (`Found in`). Concert ranks most of them
as *Deprioritized*: it scores by exploitability context (EPSS), not CVSS alone.
That's a good talking point; filter by CVE or package rather than by priority.

(For reference: `concert/workflows/patch_inspector_template.py` builds a fixed
copy of the *Fetch Scan files from AWS Inspector* template. Its CSV handling
and size fixes work, but the upload it makes is the `aws_inspector` type, which
Concert 3.1.0 ignores. It's kept for the bug report.)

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
