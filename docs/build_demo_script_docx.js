// Builds docs/demo-script.docx: the presenter script with the expanded talk track.
//
//   node docs/build_demo_script_docx.js
//
// Edit the content below, then regenerate. docs/demo-script.md has the same
// flow in short form.
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType,
  HeadingLevel, AlignmentType, BorderStyle, LevelFormat, Footer, PageNumber, TabStopType,
} = require("docx");

const FONT = "Arial";
const MONO = "Consolas";
const INK = "1F2937", MUTED = "6B7280", ACCENT = "3D6FE0", PURPLE = "7B42BC", SHADE = "EEF2FB", PAUSE = "FFF4D6";
const PAGE_W = 12240, MARGIN = 1260, CONTENT_W = PAGE_W - 2 * MARGIN;

// Inline markup: `code` and **bold**.
function runs(text, base = {}) {
  const out = [];
  const re = /(`[^`]+`|\*\*[^*]+\*\*)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("`")) out.push(new TextRun({ text: t.slice(1, -1), font: MONO, size: (base.size || 21) - 1, color: base.color }));
    else out.push(new TextRun({ text: t.slice(2, -2), ...base, bold: true }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), ...base }));
  return out;
}

const p = (text, opts = {}) => new Paragraph({ children: runs(text, opts.run || {}), spacing: { after: 120 }, ...opts.para });
const h1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const h2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const bullet = (t) => new Paragraph({ numbering: { reference: "bullets", level: 0 }, children: runs(t), spacing: { after: 60 } });
const numbered = (t, ref) => new Paragraph({ numbering: { reference: ref, level: 0 }, children: runs(t), spacing: { after: 80 } });

// A beat: step label + what to do, then the talk track.
function beat(n, title, doText, say, pause) {
  const out = [
    new Paragraph({
      keepNext: true, spacing: { before: 220, after: 60 },
      children: [new TextRun({ text: `${n}  `, bold: true, color: ACCENT, size: 22 }), new TextRun({ text: title, bold: true, size: 22, color: INK })],
    }),
    new Paragraph({
      keepNext: true, spacing: { after: 100 }, shading: { type: ShadingType.CLEAR, fill: SHADE, color: "auto" },
      indent: { left: 120, right: 120 },
      children: [new TextRun({ text: "DO  ", bold: true, size: 17, color: ACCENT }), ...runs(doText, { size: 19, color: INK })],
    }),
  ];
  if (pause) {
    out.push(new Paragraph({
      keepNext: !!say, spacing: { after: 100 }, shading: { type: ShadingType.CLEAR, fill: PAUSE, color: "auto" },
      indent: { left: 120, right: 120 },
      children: [new TextRun({ text: "PAUSE  ", bold: true, size: 17, color: "9A6700" }), ...runs(pause, { size: 19, color: INK })],
    }));
  }
  for (const s of [].concat(say || [])) {
    out.push(new Paragraph({
      spacing: { after: 120, line: 300 }, indent: { left: 360 },
      border: { left: { style: BorderStyle.SINGLE, size: 18, color: PURPLE, space: 10 } },
      children: runs(s, { size: 22, color: INK }),
    }));
  }
  return out;
}

function table(widths, header, rows) {
  const total = widths.reduce((a, b) => a + b, 0);
  const cell = (text, w, head) => new TableCell({
    width: { size: w, type: WidthType.DXA },
    shading: head ? { type: ShadingType.CLEAR, fill: SHADE, color: "auto" } : undefined,
    margins: { top: 60, bottom: 60, left: 100, right: 100 },
    children: [new Paragraph({ children: runs(text, { size: 19, bold: head, color: INK }) })],
  });
  return new Table({
    width: { size: total, type: WidthType.DXA }, columnWidths: widths,
    rows: [new TableRow({ tableHeader: true, children: header.map((h, i) => cell(h, widths[i], true)) }),
      ...rows.map((r) => new TableRow({ cantSplit: true, children: r.map((c, i) => cell(c, widths[i], false)) }))],
  });
}
const gap = () => new Paragraph({ spacing: { after: 120 }, children: [] });

// ---------------------------------------------------------------- content
const children = [
  new Paragraph({ heading: HeadingLevel.TITLE, children: [new TextRun("IBM Concert + HCP Terraform")] }),
  new Paragraph({ spacing: { after: 240 }, children: [new TextRun({ text: "Demo script and talk track · about 10 minutes", size: 26, color: MUTED })] }),
  p("Each beat has what to **do** (shaded), what to **say** (purple bar), and where to **pause** the recording while something runs. The talk track is about 1,100 words: roughly 8 minutes of speaking, which fills a 10-minute recording once the clicks and short waits are added. Text in [brackets] is filled in during prep."),

  h2("Running order"),
  table([4200, 1500, 4260], ["Segment", "Time", "Story"], [
    ["Opening", "0:45", "Two products, two jobs; the gap between insight and action"],
    ["Demo 1: Concert requests, policy decides", "4:00", "Blocked size, then compliant size, approved and applied"],
    ["Demo 2: From a CVE to a governed fix", "4:30", "Finding → PR → policy check → merge → apply → clean"],
    ["Close", "0:45", "One principle; where it goes next"],
  ]),

  h1("Before you record"),
  p("Start about 3 hours ahead: Concert can take up to 2 hours to show freshly ingested findings."),
  numbered("**Approve the June image** (`ami-0152204c1a187337c`) in `bootstrap/demo.auto.tfvars`, push, and confirm the `concert-demo-bootstrap` run.", "prep"),
  numbered("**Reset the app stack:** `source .env && scripts/reset.sh --ami ami-0152204c1a187337c`, then confirm the `concert-demo-app` run (2 instances replaced, still on `172.31.80.200` and `172.31.0.201`).", "prep"),
  numbered("**Remove the June approval**, push, and confirm the bootstrap run. Only the December (`ami-0e44ec6b0201b9709`) and November images stay approved.", "prep"),
  numbered("**Wait for Inspector** to scan the new instances (Resources coverage, 15–30 minutes).", "prep"),
  numbered("**Run** `Ingest_Inspector_Findings_to_Concert` with `concert_auth` set. Expect SUCCESS with about 2,000 rows.", "prep"),
  numbered("**In Concert, pick the lead CVE:** HIGH or CRITICAL, on both hosts, with a fix available. Note its ID [CVE] and each host's open finding count [N].", "prep"),
  h2("Right before recording"),
  bullet("`scripts/preflight.sh` ends with “ready”."),
  bullet("Browser tabs, in order: (1) Concert → Workflows, Demo 1 workflow; (2) HCP Terraform → `concert-demo-app` → Runs; (3) Concert → Protect → Vulnerability, filtered to [CVE]; (4) GitHub → TF-Concert → Pull requests."),
  bullet("Close notifications and zoom the browser to 125%. Keep `.env`, the bootstrap outputs and all tokens off screen."),

  h1("Opening  ·  0:45"),
  ...beat("", "Set up the story", "Title slide or the Concert home page.", [
    "Thanks for joining. I want to show you how two products work together to close a gap most teams feel every day.",
    "IBM Concert looks across your applications and infrastructure and connects the signals: vulnerabilities, risk, ownership. It tells you what needs to change and why. HCP Terraform is how infrastructure actually changes: every change is written as code, planned, checked against policy, approved and recorded.",
    "The gap is that insight and action usually live in different places, and the tools that find problems often want to fix them directly, around the pipeline your platform team built. So in the next ten minutes I'll show two things. First, Concert asking for an infrastructure change, and HCP Terraform deciding whether it's allowed. Second, Concert taking a real vulnerability all the way to a governed fix.",
  ]),

  h1("Demo 1: Concert requests a change, policy decides  ·  4:00"),
  ...beat("1", "Introduce the workflow", "Tab 1: show the `Concert_HCP_Terraform_Demo1` workflow canvas.", [
    "Let's start in Concert Workflows. This workflow is how Concert takes action. Notice what it doesn't have: no AWS credentials, and no Terraform running inside it. It talks to HCP Terraform's API with a team token that can reach exactly one workspace, the one that runs our demo application. So whatever Concert asks for goes through the same front door as everyone else.",
    "The scenario: someone wants to resize the application's servers. That request might come from an engineer, from a capacity recommendation, or more and more often from an AI agent.",
  ]),
  ...beat("2", "Request a size that isn't allowed", "Run the workflow with `variable_value` = `m5.2xlarge`, `apply_via` = `ui`, `tfc_auth` set, other inputs at their defaults.", [
    "I'll ask for an m5.2xlarge, a much bigger and more expensive instance than this app is allowed to use. Concert sets the instance type on the workspace and queues a run.",
  ]),
  ...beat("3", "Show where the change really happens", "Tab 2: open the new run. Point at its message, “Requested by IBM Concert”.", [
    "Here in HCP Terraform is the run Concert just started. Look at the message: requested by IBM Concert, with the value it asked for. That's the audit trail from the very first second: who asked, for what, and when. It's the same workspace, the same state file and the same pipeline any engineer would use. Concert didn't get a side door.",
  ]),
  ...beat("4", "Policy blocks it", "Wait for the plan, then open the policy result: `allowed_instance_types` (mandatory) failed.", [
    "Terraform has planned the change, and now policy runs against that plan. This is Terraform Policy: rules written as code, versioned in Git and enforced by the platform. Ours says app servers may only use a short list of approved sizes, and it's mandatory, so nobody can override it from the run. The plan wanted an m5.2xlarge, so it fails, with a message that says exactly why.",
    "This is the key idea. Anyone, or anything, can request a change. HCP Terraform decides what's allowed, the same way every time, and keeps the record.",
  ]),
  ...beat("5", "Concert gets the answer", "Tab 1: the workflow output shows `outcome: blocked_by_policy` and the run link.", [
    "Back in Concert, the workflow has the answer: blocked by policy, with a link to the run. Nothing changed in AWS. And Concert can act on that result: tell the requester, open a ticket, or try a compliant option instead.",
  ]),
  ...beat("6", "Request a compliant size", "Run again with `variable_value` = `t3.small`. In HCP Terraform the plan passes policy and stops at Needs confirmation.", [
    "So let's do exactly that and ask for a t3.small, which is on the approved list. This time the plan passes policy. But it doesn't apply on its own: it stops at Needs confirmation, because in this workspace changes need a human sign-off. That's a setting the platform team controls, not Concert.",
  ]),
  ...beat("7", "Approve it", "Click Confirm & apply and add a comment, for example “Approved for demo”.", [
    "I'll confirm and apply, with a comment. Now the run history records who approved it and why. Terraform resizes the servers in place.",
  ], "About 30 seconds while the apply runs."),
  ...beat("8", "Close the loop", "Tab 1: the workflow output shows `outcome: applied` and the run link.", [
    "And Concert gets the result back: applied, with the run link. One state file, one run history, one audit trail, and no shadow automation off to the side. That's the first pattern: Concert decides what should change, and HCP Terraform makes sure it changes safely.",
  ]),

  h1("Demo 2: From a vulnerability to a governed fix  ·  4:30"),
  ...beat("1", "Open the finding", "Tab 3: open [CVE] in Concert Protect. Show both hosts, the severity, the risk score and the fix.", [
    "Now a more realistic case: security. Amazon Inspector continuously scans our two app servers for vulnerable packages. A Concert workflow pulls those findings in and loads them into Concert Protect. Here's one of them: [CVE], a high-severity vulnerability on both app servers, with a fix available.",
    "Concert doesn't just list CVEs. It scores each one for real-world risk, so teams work on what matters first. But knowing about a problem was never the hard part. Fixing it safely, on every affected server, is.",
  ]),
  ...beat("2", "Show how Concert knows where to fix it", "Point at the host names, or the instance tags in AWS: `tfc_workspace = concert-demo-app`.", [
    "To fix it, Concert needs to know who owns these servers and where they're defined. Every resource HCP Terraform creates carries tags naming the organization and workspace that own it. So from a finding, Concert goes straight to the code that defines these servers. No spreadsheet of owners, no guessing.",
  ]),
  ...beat("3", "Start the remediation", "Run `Concert_HCP_Terraform_Demo2` with `finding_id` = [CVE], `new_ami` = `ami-0e44ec6b0201b9709`, `merge_mode` = `wait`, `apply_via` = `ui`, and the three authentications.", [
    "The fix is to move the servers to the current, patched Amazon Linux image. I'll start Concert's remediation workflow with the CVE and the patched image. Again, Concert won't touch AWS. It proposes the change exactly the way an engineer would: as a pull request.",
  ]),
  ...beat("4", "The fix, as code", "Tab 4: open the new PR. Show the one-line `ami_id` diff and the description naming the CVE.", [
    "Here it is in GitHub: a pull request opened by Concert. The change is one line, the image ID in the Terraform variables file, and the description says why: which finding it fixes. This is the repository the team already owns, with the review rules they already use.",
  ]),
  ...beat("5", "Policy checks the PR", "Wait for the HCP Terraform check to go green, then click Details: 2 instances to replace, policies passed, including `approved_amis`.", [
    "HCP Terraform runs a plan on the pull request and reports back as a status check. It's green, so let's look at the details. The plan replaces the two servers and nothing else. And policy ran too, including our approved-images rule: a list of allowed images the security team maintains. The new image is on it.",
    "So before anyone merges, the reviewer sees exactly what will change, and that it's compliant. They're approving a known change, not a guess.",
  ], "About a minute while the check runs."),
  ...beat("6", "Merge", "Merge the PR.", [
    "I'll merge. A person stays in control of what reaches production. And if the image weren't approved, this check would be red, whoever opened the pull request.",
  ]),
  ...beat("7", "Apply under policy", "Tab 2: the merge run plans, passes policy and waits. Click Confirm & apply.", [
    "The merge starts a run in HCP Terraform. It plans again, checks policy again and waits for confirmation, like every change to this workspace. Terraform now replaces both servers on the patched image. They keep the same names and addresses, so Concert tracks the same hosts before and after.",
  ], "About 2 minutes while the instances are replaced."),
  ...beat("8", "Remediated", "Tab 1: the workflow output shows `outcome: remediated`, with the PR and run links.", [
    "Back in Concert, the workflow reports remediated, with links to the pull request and the run. The whole chain is on record: the finding, the proposed fix, the plan, the policy checks, the approval and the apply.",
  ]),
  ...beat("9", "Prove it", "Run `Ingest_Inspector_Findings_to_Concert` (with `concert_auth`) and show its result, “Cleared old findings of clean hosts”. Then show both hosts in Concert with 0 findings.", [
    "The last step is proof. Inspector has rescanned the new servers, and we've run the ingestion workflow again. It reports both hosts clean, and Concert clears their old findings. Before the fix, each server had [N] open findings. Now they have zero. From finding to fixed, every step governed and recorded.",
  ], "Stop the recording before this step: Inspector needs 15–30 minutes to rescan. Resume on the ingestion result."),

  h1("Close  ·  0:45"),
  ...beat("", "Land the message", "Back to the title slide, or stay on the clean hosts.", [
    "So: two patterns, one principle. Concert brings the insight: what's at risk, what matters most and what should change. HCP Terraform makes every change go through the same plan, policy and approval, whether it comes from a person, a pipeline or an AI agent. You get faster remediation without giving up control.",
    "And this is a starting point. Next, the ingestion runs on a schedule, so findings stay current on their own, and the remediation becomes a button on the finding itself in Concert.",
  ]),

  h1("Optional beats"),
  bullet("**Unapproved image** (encore, or before Demo 2 step 3): run Demo 2 with `new_ami` = `ami-0ea87431b78a82070`. The PR check goes red with `approved_amis` failed, and the workflow ends `pr_check_failed`. Say: “Same guardrail as Demo 1, now in a pull-request flow.” Close that PR afterwards."),
  bullet("**Concert approves instead of a person:** run either workflow with `apply_via` = `api`. Concert confirms the run itself once policy passes. A good prompt to discuss where human approval belongs."),

  h1("If something goes wrong"),
  table([3300, 6660], ["Problem", "Do this"], [
    ["Demo 1 run sits in Pending", "An older run is ahead of it. Discard it, or run `scripts/reset.sh`, then re-run."],
    ["Demo 2 PR check never appears", "Open the PR's Checks tab. HCP Terraform posts as `Terraform Cloud/steve-weaver-demo-org/…`. Re-run the workflow if needed."],
    ["A workflow errors", "Drive the same step from the terminal: `scripts/demo1.sh m5.2xlarge` or `scripts/demo2.sh`. It looks identical in HCP Terraform."],
    ["Ingestion says NOT cleared: set concert_auth", "Re-run it with `concert_auth` set."],
    ["Anything else, live", "Switch to the backup video. Don't troubleshoot on camera."],
  ]),
  gap(),
  p("**To record again,** repeat “Before you record”. Demo 1 leaves the servers at `t3.small` and Demo 2 leaves them on the December image; the reset undoes both.", { run: { color: MUTED } }),
];

const doc = new Document({
  creator: "TF-Concert demo kit",
  title: "IBM Concert + HCP Terraform: demo script",
  styles: {
    default: { document: { run: { font: FONT, size: 21, color: INK } } },
    paragraphStyles: [
      { id: "Title", name: "Title", basedOn: "Normal", run: { font: FONT, size: 44, bold: true, color: INK }, paragraph: { spacing: { before: 0, after: 60 }, keepNext: true } },
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: FONT, size: 30, bold: true, color: INK }, paragraph: { spacing: { before: 360, after: 120 }, keepNext: true, outlineLevel: 0, border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: "D1D5DB", space: 4 } } } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: FONT, size: 24, bold: true, color: INK }, paragraph: { spacing: { before: 240, after: 100 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: {
    config: [
      { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
      { reference: "prep", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 360 } } } }] },
    ],
  },
  sections: [{
    properties: { page: { size: { width: PAGE_W, height: 15840 }, margin: { top: 1080, bottom: 1080, left: MARGIN, right: MARGIN } } },
    footers: { default: new Footer({ children: [new Paragraph({
      tabStops: [{ type: TabStopType.RIGHT, position: CONTENT_W }],
      children: [new TextRun({ text: "IBM Concert + HCP Terraform · demo script", size: 16, color: MUTED }),
        new TextRun({ children: ["\tPage ", PageNumber.CURRENT], size: 16, color: MUTED })],
    })] }) },
    children,
  }],
});

const out = path.join(__dirname, "demo-script.docx");
Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(out, buf); console.log("wrote", out); });
