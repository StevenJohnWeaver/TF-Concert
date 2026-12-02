# Setup: from nothing to a rehearsable demo

Follows the build order in the demo guide. Budget half a day, most of it
waiting on AWS and HCP Terraform.

## What you need

| | |
|---|---|
| HCP Terraform | An org on **Standard or above** (policies and teams), and a token that can manage workspaces, teams and policies |
| GitHub | A repo for this kit, connected to HCP Terraform through the GitHub App or an OAuth VCS provider |
| AWS | A sandbox account, plus admin credentials for the one-time bootstrap |
| Tools | `terraform` ≥ 1.17, `curl`, `jq`, `base64`, `tfpolicy` CLI (for policy tests); optional `aws` CLI |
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

## 3. Bootstrap HCP Terraform and AWS

```bash
cd bootstrap
cp terraform.tfvars.example terraform.tfvars   # fill it in
export TFE_TOKEN=...                            # org-level token
# AWS sandbox admin credentials in the environment
terraform init
terraform apply
```

The policy set is **VCS-backed**: HCP Terraform reads `policies/` from this
repo, so commit the policies before running bootstrap. The approved AMI list
reaches the policy as the `approved_amis` policy set parameter.

**First deploy (one-time):** the approved-AMI policy checks every instance a
run *creates*, and the stack's first deploy creates instances on the
vulnerable image. So for the first deploy only:

1. Put **both** AMIs in `approved_amis` and run `terraform apply` in `bootstrap/`.
2. In HCP Terraform, start a run on `concert-demo-app` and confirm it. Two `t3.micro` instances come up.
3. Remove the vulnerable AMI from `approved_amis` and run `terraform apply` again.

From then on, a running instance on the vulnerable image is left alone (an
in-place update isn't a create), but nothing new can be built from it.

Then:

```bash
terraform output -raw concert_team_token   # -> TFC_TOKEN, and a Concert credential
```

## 3b. Real findings: Amazon Inspector → Concert Protect

Demo 2 opens on a Concert Protect finding, so Protect needs real
vulnerability data on the demo instances. The bootstrap (`bootstrap/inspector.tf`)
already did the AWS side:

- an SSM instance profile on the app instances (Inspector scans EC2 through Systems Manager);
- Inspector EC2 scanning turned on (`manage_inspector_enablement = false` if your account's Inspector is managed elsewhere);
- an S3 bucket and KMS key for findings reports;
- an IAM user that Concert uses to fetch reports.

The instance profile reaches the instances on the next workspace run, as an
in-place update. If you deployed before adding it, queue a run and confirm it.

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
**Amazon Web Services**:

```bash
cd bootstrap
terraform output concert_aws_access_key_id
terraform output -raw concert_aws_secret_access_key
```

Leave Session Token empty. Test it.

**4. Import IBM's ingestion workflow.** Download
[`Fetch_Scan_files_from_AWS_Inspector.zip`](https://raw.githubusercontent.com/IBM/Concert/refs/tags/v3.1.0/concert-workflows/Vulnerability/Scans/Fetch_Scan_files_from_AWS_Inspector.zip)
(IBM's v3.1.0 template, matching your Concert version) and import it in
Concert Workflows.

**5. Run it** with the values from `terraform output inspector_workflow_inputs`:

| Input | Value |
|---|---|
| `awsAuth` | the AWS authentication's authKey |
| `aws_region` | e.g. `us-east-1` |
| `BUCKET_NAME` | `inspector_workflow_inputs.BUCKET_NAME` |
| `BUCKET_ARN` | **the KMS key ARN** (`inspector_workflow_inputs.BUCKET_ARN`). The template passes this input to Inspector as `kmsKeyArn`, whatever its name says. |
| `keyPrefix` | `reports` |
| `REPORT_FORMAT` | `JSON` |
| `is_s3_regional_endpoint` | `true` |

The workflow asks Inspector for a findings report, waits for it in S3, and
uploads it to Concert as a VM scan. The upload block in the template has no
auth input, so it uses Concert Workflows' own connection to Concert. If that
step fails with an auth error, set its `authKey` to your IBM Concert API Key
authentication.

**6. Check Concert Protect.** The instances' CVEs should appear, with the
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
