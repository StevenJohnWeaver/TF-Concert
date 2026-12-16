#!/usr/bin/env python3
"""Convert an Amazon Inspector findings report (CSV) into Concert's ConcertDef
VM-scan CSV, for Concert Protect's "Upload vulnerability scan" with
Scan source = Others.

    scripts/inspector_to_concertdef.py <inspector-report.csv> [out.csv] [--severities CRITICAL,HIGH]

Get the report from S3 (the Inspector ingestion workflow writes it to
reports/<reportId>.csv in the bootstrap's report bucket), or let Inspector
export one. Then in Concert: Protect -> Vulnerability -> Upload vulnerability
scan -> Virtual machine, Scan source "Others", environment
"aws-sandbox-us-east-1".

Output columns match IBM's "Fetch Scan files from AWS Inspector as ConcertDef"
template: one row per CVE and package. Hosts are identified by private IP
(fixed in ../terraform) and named after their Name tag, so a rebuilt instance
is the same host to Concert.
"""
import argparse
import csv
import io
import re
import sys

FIELDS = ["CVE", "Host IPAddress", "Package", "Package Version", "Package Path", "severity",
          "Score", "hasFix", "Fixed Version", "Description", "Host Name", "recommended_advisory"]


def split_list(s):
    return [x.strip() for x in s.split(",")] if s.strip() else []


def parse_installed(s):  # name[epoch/version/release/arch]
    m = re.match(r"^(.*?)\[([^/\]]*)/([^/\]]*)/([^/\]]*)/([^\]]*)\]$", s)
    return (m.group(1), m.group(3), m.group(4)) if m else (s, "", "")


def parse_fixed(s):  # name[epoch:version-release]
    m = re.match(r"^(.*?)\[(.*)\]$", s)
    return (m.group(1), m.group(2)) if m else (s, "")


def name_tag(tags):  # Resource Tags: "Name:concert-demo-app-1, role:app, ..."
    m = re.search(r"(?:^|,)\s*Name:([^,]*)", tags or "")
    return m.group(1).strip() if m else ""


def convert(rows, severities):
    out = []
    for r in rows:
        cve = r.get("Vulnerability Id", "")
        if not cve.startswith("CVE"):
            continue
        if severities and r.get("Severity", "").upper() not in severities:
            continue
        if r.get("Resource Type") and r["Resource Type"] != "AWS_EC2_INSTANCE":
            continue
        if r.get("Status") and r["Status"].upper() != "ACTIVE":
            continue
        ip = (r.get("Resource Private Ipv4") or r.get("Resource Public Ipv4") or "").split(",")[0].strip()
        host = name_tag(r.get("Resource Tags", "")) or ip
        score = r.get("NVD CVSS3 Score") or r.get("Vendor CVSS3 Score") or r.get("Inspector Score") or ""
        installed = {parse_installed(x)[0]: parse_installed(x) for x in split_list(r.get("Package Installed Version", ""))}
        fixed = {parse_fixed(x)[0]: parse_fixed(x)[1] for x in split_list(r.get("Fixed in Version", ""))}
        for pkg in split_list(r.get("Affected Packages", "")):
            _, ver, rel = installed.get(pkg, (pkg, "", ""))
            out.append({
                "CVE": cve, "Host IPAddress": ip, "Package": pkg,
                "Package Version": ver + ("-" + rel if rel else ""), "Package Path": ver,
                "severity": r.get("Severity", ""), "Score": score,
                "hasFix": (r.get("Fix Available") or "N")[0],
                "Fixed Version": fixed.get(pkg, ""), "Description": r.get("Title", ""),
                "Host Name": host, "recommended_advisory": "",
            })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("out", nargs="?", default="concertdef.csv")
    ap.add_argument("--severities", default="CRITICAL,HIGH", help='comma-separated; "" for all')
    a = ap.parse_args()
    csv.field_size_limit(sys.maxsize)
    with open(a.report, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(io.StringIO(f.read())))
    sev = {s.strip().upper() for s in a.severities.split(",") if s.strip()}
    out = convert(rows, sev)
    if not out and sev:  # after a fix: send what's left so Concert rescans the hosts
        out = convert(rows, set())
        print(f"no {','.join(sorted(sev))} findings left; using all severities")
    if not out:
        sys.exit("No matching findings in the report.")
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(out)
    hosts = sorted({f'{o["Host Name"]} ({o["Host IPAddress"]})' for o in out})
    print(f"wrote {a.out}: {len(out)} rows, {len({o['CVE'] for o in out})} CVEs, hosts {', '.join(hosts)}")


if __name__ == "__main__":
    main()
