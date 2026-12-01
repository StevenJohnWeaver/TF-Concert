# Setup: from nothing to a rehearsable demo

Follows the build order in the demo guide. Budget half a day, most of it
waiting on AWS and HCP Terraform.

## What you need

| | |
|---|---|
| HCP Terraform | An org on **Standard or above** (policies and teams), and a token that can manage workspaces, teams and policies |
| GitHub | A repo for this kit, connected to HCP Terraform through the GitHub App or an OAuth VCS provider |
| AWS | A sandbox account, plus admin credentials for the one-time bootstrap |
| Tools | `terraform` ≥ 1.6, `curl`, `jq`, `base64`; optional `aws` CLI, `sentinel` CLI |
| Concert | An instance with Workflows enabled, and Concert Protect with findings on EC2 instances (Demo 2) |

## 1. Pick the two AMIs

Demo 2 needs a "vulnerable" image (what the stack starts on) and a "patched"
image (the fix). Two Amazon Linux 2023 releases a few months apart work well:

```bash
aws ec2 describe-images --owners amazon --region us-east-1 \
  --filters "Name=name,Values=al2023-ami-2023.*-x86_64" \
  --query 'sort_by(Images,&CreationDate)[-8:].[ImageId,Name,CreationDate]' --output table
```

Pick an older one as **vulnerable** and the newest as **patched**. If Concert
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

**First deploy (one-time):** the approved-AMI policy checks every *new*
instance, and the stack's first deploy creates instances on the vulnerable
image. So for the first deploy only:

1. Put **both** AMIs in `approved_amis` and run `terraform apply` in `bootstrap/`.
2. In HCP Terraform, start a run on `concert-demo-app` and confirm it. Two `t3.micro` instances come up.
3. Remove the vulnerable AMI from `approved_amis` and run `terraform apply` again.

From then on, a running instance on the vulnerable image is left alone (its AMI
isn't changing), but nothing new can be built from it.

Then:

```bash
terraform output -raw concert_team_token   # -> TFC_TOKEN, and a Concert credential
```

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

Optional policy unit tests (needs the `sentinel` CLI):

```bash
cd policies/sentinel && sentinel test
```

## 5. Concert credentials

Store two credentials in Concert:

- **HCP Terraform team token** (from step 3). Concert gets the team's access,
  and that team can only write to `concert-demo-app`.
- **GitHub token**: a fine-grained PAT (or GitHub App) on this repo only, with
  Contents read/write, Pull requests read/write and Commit statuses read.

## 6. Build the Concert workflows

Install the **HashiCorp** and **Github** integrations from the IBM Automation Library first (see [`research.md`](research.md)).

Follow [`concert/workflow-demo1.md`](../concert/workflow-demo1.md), then
[`concert/workflow-demo2.md`](../concert/workflow-demo2.md). Run each workflow
while watching the matching script's output, and compare them call by call.

## 7. Dry run and record

Follow [`runbook.md`](runbook.md) end to end twice, then record the backup videos.
