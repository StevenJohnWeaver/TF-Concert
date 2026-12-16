"""Builds Ingest_Inspector_Findings_to_Concert.zip: the working, automated
version of "get the Inspector findings into Concert Protect".

    python3 concert/workflows/build_inspector_ingest.py [out_dir]

Starts from IBM's "Fetch Scan files from AWS Inspector" (v3.1.0) and keeps its
report export, wait and S3 download blocks. Changes:

  * Function_1 converts the Inspector CSV report to Concert's ConcertDef VM-scan
    CSV (one row per CVE and package, hosts by private IP and named after their
    Name tag), the same output as
    scripts/inspector_to_concertdef.py. CRITICAL/HIGH only by default; when
    that leaves nothing (after a fix), all severities, so Concert sees a newer
    scan of the hosts and closes the fixed findings.
  * The upload is sent like Concert's own "Upload vulnerability scan" form:
    metadata {"scanner_name":"others","environment_name":<environment_name>}.
    (Concert 3.1.0 ignores the template's "aws_inspector" uploads, and VM scans
    need an environment.)
  * The report is filtered to tfc_workspace = concert-demo-app, CSV format.
  * New input environment_name (default aws-sandbox-us-east-1), with no meta,
    like the Demo 1 workflow's inputs, which imported fine.
"""
import io
import json
import os
import sys
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from patch_inspector_template import SRC, FIXED_HELPERS, FILTER  # noqa: E402

NAME = "Ingest_Inspector_Findings_to_Concert"

# The demo hosts (fixed private IPs and Name tags, see ../../terraform). Any of
# them with no findings in a report gets its old findings deleted in Concert.
EXPECTED_HOSTS = [{"resource_name": "concert-demo-app-1", "resource_ip": "172.31.80.200"},
                  {"resource_name": "concert-demo-app-2", "resource_ip": "172.31.0.201"}]

CONVERTER = r'''
// Settings: edit in this block if needed.
const SEVERITIES = "CRITICAL,HIGH";  // comma-separated; "" keeps every severity
const MAX_UPLOAD_MB = 8;             // Concert's upload limit is 10 MB

const FIELDS = ["CVE", "Host IPAddress", "Package", "Package Version", "Package Path", "severity",
                "Score", "hasFix", "Fixed Version", "Description", "Host Name", "recommended_advisory"];

function split_list(s) {
    s = String(s == null ? "" : s);
    return s.trim() ? s.split(",").map(x => x.trim()) : [];
}

function parse_installed(s) {  // name[epoch/version/release/arch]
    let m = s.match(/^(.*?)\[([^\/\]]*)\/([^\/\]]*)\/([^\/\]]*)\/([^\]]*)\]$/);
    return m ? [m[1], m[3], m[4]] : [s, "", ""];
}

function parse_fixed(s) {  // name[epoch:version-release]
    let m = s.match(/^(.*?)\[(.*)\]$/);
    return m ? [m[1], m[2]] : [s, ""];
}

function name_tag(tags) {  // Resource Tags: "Name:concert-demo-app-1, role:app, ..."
    let m = String(tags == null ? "" : tags).match(/(?:^|,)\s*Name:([^,]*)/);
    return m ? m[1].trim() : "";
}

function to_concertdef(rows, severities) {
    let wanted = String(severities || "").split(",").map(x => x.trim().toUpperCase()).filter(x => x);
    let out = [];
    for (let i = 0; i < rows.length; i++) {
        let r = rows[i];
        let cve = r["Vulnerability Id"] || "";
        if (cve.indexOf("CVE") !== 0) continue;
        if (wanted.length && wanted.indexOf(String(r["Severity"] || "").toUpperCase()) < 0) continue;
        if (r["Resource Type"] && r["Resource Type"] !== "AWS_EC2_INSTANCE") continue;
        if (r["Status"] && String(r["Status"]).toUpperCase() !== "ACTIVE") continue;
        let ip = String(r["Resource Private Ipv4"] || r["Resource Public Ipv4"] || "").split(",")[0].trim();
        let host = name_tag(r["Resource Tags"]) || ip;
        let score = r["NVD CVSS3 Score"] || r["Vendor CVSS3 Score"] || r["Inspector Score"] || "";
        let installed = {}, fixed = {};
        split_list(r["Package Installed Version"]).forEach(x => { let p = parse_installed(x); installed[p[0]] = p; });
        split_list(r["Fixed in Version"]).forEach(x => { let p = parse_fixed(x); fixed[p[0]] = p[1]; });
        let pkgs = split_list(r["Affected Packages"]);
        for (let j = 0; j < pkgs.length; j++) {
            let pkg = pkgs[j];
            let inst = installed[pkg] || [pkg, "", ""];
            out.push({
                "CVE": cve, "Host IPAddress": ip, "Package": pkg,
                "Package Version": inst[1] + (inst[2] ? "-" + inst[2] : ""), "Package Path": inst[1],
                "severity": r["Severity"] || "", "Score": score,
                "hasFix": String(r["Fix Available"] || "N").charAt(0),
                "Fixed Version": fixed[pkg] || "", "Description": r["Title"] || "",
                "Host Name": host, "recommended_advisory": ""
            });
        }
    }
    return out;
}

function to_csv(rows) {
    let needsQuote = /[",\r\n]/;
    let q = v => { let s = v == null ? "" : String(v); return needsQuote.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    let lines = [FIELDS.join(",")];
    for (let i = 0; i < rows.length; i++) lines.push(FIELDS.map(f => q(rows[i][f])).join(","));
    return lines.join("\n") + "\n";
}

if (String($REPORT_FORMAT).toLowerCase() !== "csv") {
    throw new Error("REPORT_FORMAT must be CSV for the ConcertDef conversion.");
}
let report_rows = csv_to_rows(String($GetReportFromS3.result));
let concertdef = to_concertdef(report_rows, SEVERITIES);
let note = "";
if (concertdef.length === 0 && SEVERITIES) {
    // After a fix there may be no CRITICAL/HIGH findings left. Concert closes a
    // host's findings only when a newer scan of that host leaves them out, so
    // send the remaining lower-severity findings rather than nothing.
    concertdef = to_concertdef(report_rows, "");
    note = " (no " + SEVERITIES + " findings left; sent all severities so Concert rescans the hosts)";
}
// Expected hosts with no rows in this report are clean: a ConcertDef scan can't
// say so, so their old findings are deleted in Concert instead (ClearCleanHosts).
const expected = JSON.parse(String($expected_hosts_json || "[]"));
const seenNames = {}, seenIps = {};
concertdef.forEach(r => { seenNames[r["Host Name"]] = true; seenIps[r["Host IPAddress"]] = true; });
const clean = expected.filter(h => !seenNames[h.resource_name] && !seenIps[h.resource_ip]);
$clear_hosts = clean.length > 0;
$clear_list = clean.map(h => ({ resource_name: String(h.resource_name || ""), resource_ip: String(h.resource_ip || "") }));
$clear_count = clean.length;
$clear_i = 0;
$cleared_names = "";
$not_cleared_names = "";
const cleared = (!clean.length || $concert_auth) ? ""
    : " Clean hosts (" + clean.map(h => h.resource_name).join(", ") + ") NOT cleared in Concert: set concert_auth.";
if (concertdef.length === 0) {
    $resultText = "No active CVE findings in the report; nothing to upload." + cleared;
    $csvFileContent = null;
    $is_report_ready_to_upload = false;
} else {
    $csvFileContent = to_csv(concertdef);
    if ($csvFileContent.length > MAX_UPLOAD_MB * 1024 * 1024) {
        throw new Error("ConcertDef file is " + ($csvFileContent.length / 1048576).toFixed(1) +
            " MB, over MAX_UPLOAD_MB (" + MAX_UPLOAD_MB + "). Narrow SEVERITIES in Function_1.");
    }
    $is_report_ready_to_upload = true;
    $resultText = "SUCCESS: " + concertdef.length + " rows for environment " + $environment_name + note + "." + cleared;
}
'''

UPLOAD_FILE_VALUE = ('{\n    "data_type": "vm_scan",\n'
                     '    "metadata": JSON.stringify({ "scanner_name": "others", "environment_name": $environment_name }),\n'
                     '    "filename": $csvFileContent\n}')


def build(flow):
    flow = json.loads(json.dumps(flow))
    flow["name"] = NAME
    flow.pop("hash", None)
    seen = {"f1": False, "upload": False}

    def walk(blocks):
        for b in blocks:
            if b.get("name") == "Function_1":
                helpers = FIXED_HELPERS[:FIXED_HELPERS.index("function rows_to_csv")]  # keep csv_to_rows only
                b["function"] = helpers + CONVERTER
                seen["f1"] = True
            for i in b.get("inputs", []):
                if i["name"] == "Body" and '"filterCriteria": {}' in i["value"]:
                    i["value"] = i["value"].replace('"filterCriteria": {}', FILTER)
                if b.get("name") == "IngestToIBM" and i["name"] == "file":
                    i["value"] = UPLOAD_FILE_VALUE
                    seen["upload"] = True
                if b.get("name") == "IngestToIBM" and i["name"] == "fileType":
                    i["value"] = '"csv"'
            for k in ("then", "else", "blocks", "try", "catch"):
                if isinstance(b.get(k), list):
                    walk(b[k])

    walk(flow["blocks"])
    assert seen["f1"] and seen["upload"], seen
    # One host per call: Concert fails the whole call ("Error fetching details
    # for the given components") if any listed host has nothing left to delete.
    flow["blocks"].append({"action": "if", "name": "IfCleanHosts", "condition": "$clear_hosts === true && $concert_auth !== ''", "then": [
        {"action": "while", "name": "ForEachCleanHost", "condition": "$clear_i < $clear_count", "blocks": [
            {"name": "BuildClearBody", "function":
                "const h = $clear_list[$clear_i];\n"
                "$clear_host_name = h.resource_name;\n"
                "$clear_body = { type: 'host', prune: false, components: [h] };"},
            {"action": "try", "name": "TryClearHost", "try": [
                {"action": "system/IBM/Concert v2/Vulnerabilities/Delete Findings, Assessment and Tickets Related to Vulnerabilities",
                 "name": "ClearCleanHost", "inputs": [{"name": "authKey", "value": "$concert_auth"},
                                                      {"name": "Body", "value": "$clear_body"}]},
                {"name": "NoteCleared", "function": "$cleared_names = $cleared_names + ($cleared_names ? ', ' : '') + $clear_host_name;"},
            ], "catch": [
                {"name": "NoteNotCleared", "function": "$not_cleared_names = $not_cleared_names + ($not_cleared_names ? ', ' : '') + $clear_host_name;"},
            ]},
            {"name": "NextCleanHost", "function": "$clear_i = $clear_i + 1;"},
        ]},
        {"name": "ReportCleared", "function":
            "const parts = [];\n"
            "if ($cleared_names) parts.push('Cleared old findings of clean hosts: ' + $cleared_names + '.');\n"
            "if ($not_cleared_names) parts.push('Nothing to clear (or failed) for: ' + $not_cleared_names + '; see the log.');\n"
            "$resultText = $resultText + ' ' + parts.join(' ');"},
    ], "else": []})
    for v in flow["variables"]:
        if v["name"] == "REPORT_FORMAT":
            v["value"] = '"CSV"'
    flow["variables"].append({"name": "environment_name", "required": True, "isInput": True, "isOutput": False,
                              "level": "INTERMEDIATE", "type": {"type": "string"},
                              "value": json.dumps("aws-sandbox-us-east-1")})
    flow["variables"].append({"name": "concert_auth", "required": False, "isInput": True, "isOutput": False,
                              "level": "INTERMEDIATE", "type": {"type": "string"}, "value": '""',
                              "meta": {"authType": "IBM/ConcertAPIKey", "subType": "authentication"}})
    flow["variables"].append({"name": "expected_hosts_json", "required": False, "isInput": True, "isOutput": False,
                              "level": "INTERMEDIATE", "type": {"type": "string"},
                              "value": json.dumps(json.dumps(EXPECTED_HOSTS))})
    for name, typ, val in [("clear_hosts", "boolean", "false"), ("clear_body", "object", "{}"), ("clear_list", "any", "[]"),
                           ("clear_count", "number", "0"), ("clear_i", "number", "0"), ("clear_host_name", "string", '""'),
                           ("cleared_names", "string", '""'), ("not_cleared_names", "string", '""')]:
        flow["variables"].append({"name": name, "required": False, "isInput": False, "isOutput": False,
                                  "level": "INTERMEDIATE", "type": {"type": typ}, "value": val})
    meta = flow.setdefault("meta", {})
    meta["version"] = 5
    meta.setdefault("updatedByUsername", "concert-demo-kit")
    meta["description"] = ("Exports the demo instances' Amazon Inspector findings, converts them to ConcertDef "
                           "and uploads them to Concert Protect as a VM scan (source Others) in environment_name.")
    return flow


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    with urllib.request.urlopen(SRC, timeout=60) as r:
        src_zip = zipfile.ZipFile(io.BytesIO(r.read()))
    flow = build(json.loads(src_zip.read(src_zip.namelist()[0])))
    os.makedirs(out_dir, exist_ok=True)
    zpath = os.path.join(out_dir, NAME + ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(NAME + ".json", json.dumps(flow, indent=1))
    print("wrote", zpath)


if __name__ == "__main__":
    main()
