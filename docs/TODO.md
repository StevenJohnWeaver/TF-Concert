# To do

## Demo build
- [x] Get Inspector findings into Protect: works as ConcertDef, Scan source Others, environment `aws-sandbox-us-east-1` (manual upload, setup step 3b)
- [x] Automate it: `Ingest_Inspector_Findings_to_Concert` (build_inspector_ingest.py) — confirmed 3 Dec 2026: one run exports, converts and uploads 1,382 rows / 290 CVEs, identical to the manual upload
- [x] Rehearse Demo 2 with `scripts/demo2.sh` (PR #2: check passed, merged, both instances replaced; patched instances have 0 Inspector findings)
- [ ] Demo 2 Concert workflow: generated + tested offline (`Concert_HCP_Terraform_Demo2`); import and run it in Concert
- [x] **Concert clean-up / complete reset.** Deleting the `aws-sandbox-us-east-1` environment removes its hosts and CVE findings, and recreating it brings none back (confirmed 16 Dec 2026). Now runbook "Full reset" step 5.
- [x] Stable host identity: fixed `private_ip` per instance (`terraform/main.tf`, `.200`/`.201`); ConcertDef *Host Name* = Name tag in the converter and the ingestion workflow
- [x] Roll out the fixed IPs as a full reset (16 Dec; instances now 172.31.80.200 and 172.31.0.201): approve the June AMI → apply bootstrap → push `terraform/` → confirm the app run → remove the approval → apply bootstrap
- [x] Re-import the ingestion workflow, recreate the Concert environment, ingest: 2,160 rows on the June AMI, hosts shown as concert-demo-app-1/-2 (16 Dec)
- [x] End-to-end check after the HCP Terraform outage (16 Dec): Demo 1 workflow blocked (m5.2xlarge) then applied (t3.small); Demo 2 workflow `remediated` (PR #4, run-iqkfiqtbzNrJS9X7); re-ingest after the fix: 296 rows
- [ ] Check what the 296 post-fix rows are (new CVEs against the November AMI, or leftovers from the terminated instances?) and whether Concert closed the CVEs missing from the second scan, e.g. CVE-2026-64564
- [ ] Show the owning workspace in Concert: ConcertDef has no tags column. Option: one environment per workspace (environment_name input, e.g. `tfc-concert-demo-app`)
- [x] Demo 2 to the December image (PR #5): 0 CRITICAL/HIGH left, so ingestion skipped and Concert kept the old findings (16 Dec)
- [x] Tested a "clean host" scan: ConcertDef rows with the hosts and empty CVE fields are rejected ("File parsing wasn't successful because required fields are missing", 16 Dec). An empty scan can't close a host's findings, so going June → December (0 findings) leaves the old CVEs open
- [x] ~~Close via assessment state~~: no IBM block exposes the finding IDs for VM hosts (see concert/workflow-demo2.md). Instead: **Concert_Clear_Host_Findings** (Vulnerabilities / Delete Findings, Assessment and Tickets Related to Vulnerabilities, type host) — confirmed 16 Dec on concert-demo-app-1
- [x] Ingestion workflow clears demo hosts with no findings in the report (needs `concert_auth`), one host per call — confirmed 16 Dec: both hosts on the December image cleared, Concert now shows 0 CVEs
- [ ] Ingestion now falls back to all severities when CRITICAL/HIGH is empty, so Concert gets a newer scan of the hosts and closes the fixed findings (it closed CVE-2026-64564 this way after PR #4). Re-import and confirm
- [ ] Then: end-to-end check after the HCP Terraform outage: Demo 1 workflow (blocked + allowed), then test 2 (Demo 2 workflow, remediated path)
- [ ] Two dry runs from `docs/runbook.md`, then record the backup videos

- [ ] Write up the bug report below (ready: confirmed before/after)

## Bug report for the Concert team: Inspector ingestion

**Headline (confirmed 3 Dec 2026):** on Concert 3.1.0, scans uploaded by
*Fetch Scan files from AWS Inspector* (`data_type: vm_scan`,
`metadata: {"scanner_name":"aws_inspector"}`) are accepted ("Processing
completed successfully") but create **no host findings**. This happens with
JSON (22 MB) and with CSV (30 MB, then a correct 1.3 MB file). The UI's upload
form offers Nessus, Qualys, Microsoft Defender for Cloud and Others, but not AWS
Inspector, and requires an **environment**, which the template never sends.
The same findings converted to **ConcertDef** and uploaded as **Others** to an
environment appear immediately: 1,382 rows, 290 CVEs, both hosts.

**Also:** the Delete Findings call (`/ingestion/api/v1/vulnerabilities/delete`,
type host) failed with HTTP 500 "Error fetching details for the given
components" for two hosts in one call, one of them already empty; the same
hosts one per call worked.

**Also (feature gap):** a ConcertDef VM scan can't report a host with no
findings. Rows without a CVE are rejected ("required fields are missing"), so
after a fix that clears every CVE, the host's old findings stay open until the
environment is deleted.

**Also:** the *Define an Environment* blocks (Concert v2 and v3) document a body
`{name, type: "ibmcloud", region, purpose, ...}`, but the API rejects any
`type` other than `environment` ("expected type 'environment' with a name") and
rejects undocumented fields ("unknown field bom-ref"). The UI's *Define
environment* worked.

The template's other defects, which matter once `aws_inspector` is supported:
Write it up once the patched workflow is confirmed working in Concert, so it
includes a confirmed before/after. Evidence gathered so far:

- **Where:** Automation Library workflow *Fetch Scan files from AWS Inspector*
  (IBM/Concert `v3.1.0`, `concert-workflows/Vulnerability/Scans/Fetch_Scan_files_from_AWS_Inspector.zip`,
  file `Fetch_Scan_files_from_AWS_Inspector_v2.2.json`), block `Function_1`,
  helpers `csv_to_rows` and `rows_to_csv`. Concert Workflows 3.1.0.
- **Bug:** `csv_to_rows` splits each line with `split(",")` and `rows_to_csv`
  joins with `","`, with no handling of quoted fields. Inspector's CSV quotes
  fields that contain commas, e.g. **Resource Tags** (`"Name:…, demo:…, tfc_workspace:…"`),
  **Title**, **Description** and multi-package lists. Each embedded comma shifts
  all later columns.
- **Effect:** for EC2 instances with more than one tag (i.e. almost always),
  `Affected Packages`, `Package Installed Version`, `Vulnerability Id`,
  `Resource Type` and `Status` hold the wrong values. `clean_aws_inspector`'s
  filters (`Resource Type == AWS_EC2_INSTANCE`, `Status == ACTIVE`) then see
  empty values and let everything through. The upload is accepted, Protect's
  event log says *Processing completed successfully*, but **no host findings
  are created**. The failure is silent.
- **Observed:** report with 2 instances. Uploaded CSV had 40 rows with
  `Vulnerability Id = 0`, `Affected Packages = " demo:concert-hcp-terraform"`,
  `Resource Type = ""`. Host CVE findings unchanged.
- **Also:** with `REPORT_FORMAT = JSON` (the default), the raw report (22 MB)
  is uploaded unchanged, the event shows *Processing completed successfully*,
  and no host findings are created either.
- **Note for a fix:** a character-by-character parser is too slow for
  Concert's function sandbox ("Script execution timed out" on an 84 KB report).
  The working fix scans one field per iteration with a sticky regex.
- **Size:** a full report for an older AMI is large (demo: 14.5 MB, 3,116
  findings). `clean_aws_inspector` writes one row per package, which makes it
  30.4 MB (6,986 rows), mostly *Reference Urls* (16.8 MB) and *Description*
  (5.1 MB) copied into every row. Concert accepted the 30 MB upload as
  *Processing completed successfully* (15 s) and created no findings; the UI
  can't download the stored file (10 MB limit). The JSON upload (22 MB)
  behaved the same. Slimmed to 1.3 MB (CRITICAL/HIGH, long text columns
  emptied): **result to be confirmed**.
- **Also:** `clean_aws_inspector` leaves a leading space on split package
  names (`" kbd-misc"`).
- **Fix:** RFC 4180-compliant `csv_to_rows` (quoted fields with commas, `""`
  escapes and newlines) and a `rows_to_csv` that quotes fields when needed.
  See `concert/workflows/patch_inspector_template.py`. On the same report the
  fixed code yields 22 findings for both instances, 16 unique CVEs, with
  correct package, installed and fixed versions.
- **Suggestions:**
  1. Fix the CSV helpers.
  2. Have the ingestion fail or warn when rows lack a CVE or package, rather than reporting success.
  3. Either support the JSON report or default `REPORT_FORMAT` to CSV.
  4. Optionally, filter the report by tag; `filterCriteria: {}` exports every finding in the account.

## Phase 2 (after the proof of concept)

- [ ] **Scheduled ingestion:** run `Ingest_Inspector_Findings_to_Concert` on a schedule (every 4–6 h) from Concert Workflows; with clean-host clearing it also closes the loop after a fix
- [ ] **Remediate button on a CVE:** check in the Concert UI whether an action or a finding can run a workflow. If so, have ingestion create a Concert action per HIGH/CRITICAL CVE with a fix, pre-filled for `Concert_HCP_Terraform_Demo2` (finding_id, new_ami). Alternative: ticket integration
- [ ] **Close instead of delete:** needs `GET /core/api/v2/runtimes/{id}/cve_findings` for the finding IDs (no IBM block), then *Vulnerabilities / Update Vulnerability Assessments* with `status: "Closed"`. Look for a generic HTTP block that can send the Concert API-key header; ask IBM for a block. Then test whether a closed finding reopens on rescan
