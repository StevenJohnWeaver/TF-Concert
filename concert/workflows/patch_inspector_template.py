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
  3. REPORT_FORMAT defaulting to CSV (the JSON path uploads the raw report,
     which Concert didn't turn into host findings either).
  4. Workflow name matching the file name, as Concert's import requires.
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
    // RFC 4180 parser: quoted fields may contain commas, quotes ("") and newlines.
    let records = [], record = [], field = "", inQuotes = false;
    for (let i = 0; i < csv.length; i++) {
        let c = csv[i];
        if (inQuotes) {
            if (c === '"') {
                if (csv[i + 1] === '"') { field += '"'; i++; }
                else { inQuotes = false; }
            } else {
                field += c;
            }
        } else if (c === '"') {
            inQuotes = true;
        } else if (c === ',') {
            record.push(field); field = "";
        } else if (c === '\n' || c === '\r') {
            if (c === '\r' && csv[i + 1] === '\n') i++;
            record.push(field); field = "";
            records.push(record); record = [];
        } else {
            field += c;
        }
    }
    if (field !== "" || record.length) { record.push(field); records.push(record); }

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
    let quote = v => {
        let s = v === null || v === undefined ? "" : String(v);
        return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    };
    let header = Object.keys(rows[0]);
    let out = header.map(quote).join(",") + "\n";
    for (let i = 0; i < rows.length; i++) {
        out += header.map(h => quote(rows[i][h])).join(",") + "\n";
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
                b["function"] = FIXED_HELPERS + "\n" + code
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
