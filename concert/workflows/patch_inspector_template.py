"""Builds a fixed copy of IBM's "Fetch Scan files from AWS Inspector" workflow.

    python3 concert/workflows/patch_inspector_template.py [out_dir]

Downloads IBM's v3.1.0 template (matching Concert Workflows 3.1.0) and writes
Fetch_Scan_files_from_AWS_Inspector_csvfix.zip, ready to import, with:

  1. Proper CSV handling. The original splits each line on every comma, so a
     quoted field that contains commas (Resource Tags, Title, package lists)
     shifts every later column. Concert then gets findings with no CVE,
     package or resource type, accepts the upload, and shows nothing.
     Our resources always hit this: their default_tags make Resource Tags
     a comma-separated list.
  2. The Inspector report filtered to the demo (tfc_workspace = concert-demo-app).
  3. A smaller upload: by default only CRITICAL/HIGH findings, with long text
     columns emptied (inputs SEVERITIES, SLIM_COLUMNS), and a size check
     (MAX_UPLOAD_MB). The demo's full report converted to 30 MB, which Concert
     accepted as "completed" without creating any findings.
  4. REPORT_FORMAT defaulting to CSV (the JSON path uploads the raw report,
     which Concert didn't turn into host findings either).
  5. Workflow name matching the file name, as Concert's import requires.
"""
import io
import json
import os
import sys
import urllib.request
import zipfile

SRC = ("https://raw.githubusercontent.com/IBM/Concert/refs/tags/v3.1.0/"
       "concert-workflows/Vulnerability/Scans/Fetch_Scan_files_from_AWS_Inspector.zip")
NAME = "Fetch_Scan_files_from_AWS_Inspector_csvfix"

FIXED_HELPERS = r'''function csv_to_rows(csv) {
    // CSV parser for Inspector reports. Quoted fields may contain commas, ""
    // escapes and newlines (RFC 4180); stray quotes are kept as text instead
    // of failing. A sticky regex consumes a whole field per iteration, so the
    // loop runs once per field rather than once per character (Concert's
    // script sandbox times out on character-by-character loops).
    let fieldRe = /((?:"(?:[^"]|"")*"|[^",\r\n]+|")*)(,|\r\n|\n|\r|$)/y;
    let quotedRe = /"((?:[^"]|"")*)"/g;
    let records = [], record = [], m;
    fieldRe.lastIndex = 0;
    while ((m = fieldRe.exec(csv)) !== null) {
        let raw = m[1];
        record.push(raw.indexOf('"') < 0 ? raw : raw.replace(quotedRe, (_, q) => q.replace(/""/g, '"')));
        if (m[2] !== ",") {
            records.push(record);
            record = [];
            if (m[2] === "") break;
        }
    }

    let header = records[0] || [];
    let rows = [];
    for (let r = 1; r < records.length; r++) {
        let cols = records[r];
        if (cols.length === 1 && cols[0].trim() === "") continue;
        let obj = {};
        for (let j = 0; j < header.length; j++) obj[header[j]] = cols[j] || "";
        rows.push(obj);
    }
    return rows;
}

function rows_to_csv(rows) {
    if (rows.length === 0) return "";
    let needsQuote = /[",\r\n]/;
    let quote = v => {
        let s = v === null || v === undefined ? "" : String(v);
        return needsQuote.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    };
    let header = Object.keys(rows[0]);
    let lines = [header.map(quote).join(",")];
    for (let i = 0; i < rows.length; i++) {
        lines.push(header.map(h => quote(rows[i][h])).join(","));
    }
    return lines.join("\n") + "\n";
}
'''

SLIM_HELPER = r'''
// Keeps the upload small enough for Concert to process. A full Inspector
// report for an older image is large (the demo's: 14 MB, 3,116 findings),
// and splitting multi-package findings into one row per package doubles it.
// Concert accepted a 30 MB upload as "completed" but created no findings.
function slim_for_concert(rows) {
    let wanted = String($SEVERITIES || "").split(",").map(s => s.trim().toUpperCase()).filter(s => s);
    let heavy = ["Reference Urls", "Description", "Package Remediation", "Remediation", "Provider",
                 "Network Paths", "Image Digest", "Machine Image Source Resource Id",
                 "Inspector Score Vector", "Vendor Advisory"];
    let out = [];
    for (let i = 0; i < rows.length; i++) {
        let r = rows[i];
        if (wanted.length && wanted.indexOf(String(r["Severity"] || "").toUpperCase()) < 0) continue;
        // clean_aws_inspector splits "pkg1, pkg2" on "," and keeps the space
        let pkgCols = ["Affected Packages", "Package Installed Version", "Fixed in Version", "Package Manager"];
        for (let k = 0; k < pkgCols.length; k++) r[pkgCols[k]] = String(r[pkgCols[k]] == null ? "" : r[pkgCols[k]]).trim();
        if ($SLIM_COLUMNS) {
            for (let k = 0; k < heavy.length; k++) if (heavy[k] in r) r[heavy[k]] = "";
        }
        out.push(r);
    }
    return out;
}
'''

FILTER = '''"filterCriteria": {
        "resourceTags": [
            { "comparison": "EQUALS", "key": "tfc_workspace", "value": "concert-demo-app" }
        ]
    }'''


def cut_function(src, name):
    start = src.index(f"function {name}(")
    end = src.index("\nfunction ", start + 10)
    return src[:start] + src[end + 1:]


def patch(flow):
    flow = json.loads(json.dumps(flow))
    flow["name"] = NAME
    flow.pop("hash", None)  # recomputed by Concert; imports work without it

    def walk(blocks):
        for b in blocks:
            if b.get("name") == "Function_1":
                code = cut_function(cut_function(b["function"], "csv_to_rows"), "rows_to_csv")
                code = code.replace("let transformed = clean_aws_inspector(rows);",
                                    "let transformed = slim_for_concert(clean_aws_inspector(rows));")
                code = code.replace("$csvFileContent = main(input_data, report_format);",
                                    "$csvFileContent = main(input_data, report_format);\n"
                                    "if ($csvFileContent && $csvFileContent.length > $MAX_UPLOAD_MB * 1024 * 1024) {\n"
                                    "    throw new Error(\"Converted report is \" + ($csvFileContent.length / 1048576).toFixed(1) + \" MB, over MAX_UPLOAD_MB (\" + $MAX_UPLOAD_MB + \"). \" +\n"
                                    "        \"Concert silently ignores very large scans: narrow SEVERITIES or the report filter.\");\n"
                                    "}")
                assert "slim_for_concert(clean_aws_inspector(rows))" in code and "MAX_UPLOAD_MB" in code
                b["function"] = FIXED_HELPERS + "\n" + SLIM_HELPER + "\n" + code
            for i in b.get("inputs", []):
                if i["name"] == "Body" and '"filterCriteria": {}' in i["value"]:
                    i["value"] = i["value"].replace('"filterCriteria": {}', FILTER)
            for k in ("then", "else", "blocks", "try", "catch"):
                if isinstance(b.get(k), list):
                    walk(b[k])

    walk(flow["blocks"])
    for v in flow["variables"]:
        if v["name"] == "REPORT_FORMAT":
            v["value"] = '"CSV"'
    def new_input(name, typ, value, desc):
        return {"name": name, "required": False, "isInput": True, "isOutput": False,
                "level": "INTERMEDIATE", "type": {"type": typ}, "value": value,
                "meta": {"description": desc}}
    flow["variables"] += [
        new_input("SEVERITIES", "string", '"CRITICAL,HIGH"',
                  "Comma-separated severities to ingest (CRITICAL, HIGH, MEDIUM, LOW). Empty = all."),
        new_input("SLIM_COLUMNS", "boolean", "true",
                  "Empty long text columns (reference URLs, descriptions, remediation text) to keep the upload small."),
        new_input("MAX_UPLOAD_MB", "number", "8",
                  "Stop with an error instead of uploading a converted report larger than this."),
    ]
    meta = flow.setdefault("meta", {})
    meta["version"] = 5
    meta.setdefault("updatedByUsername", "concert-demo-kit")
    meta["description"] = ("IBM's Fetch Scan files from AWS Inspector (v3.1.0) with fixed CSV parsing, "
                           "the report filtered to tfc_workspace = concert-demo-app, and CSV as the default format.")
    return flow


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    with urllib.request.urlopen(SRC, timeout=60) as r:
        src_zip = zipfile.ZipFile(io.BytesIO(r.read()))
    flow = json.loads(src_zip.read(src_zip.namelist()[0]))
    fixed = patch(flow)
    assert "function csv_to_rows" in json.dumps(fixed) and '"filterCriteria": {}' not in json.dumps(fixed)
    os.makedirs(out_dir, exist_ok=True)
    zpath = os.path.join(out_dir, NAME + ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(NAME + ".json", json.dumps(fixed, indent=1))
    print("wrote", zpath)


if __name__ == "__main__":
    main()
