"""Export a local software inventory or compare two JSON snapshots."""
import argparse
from collections import defaultdict
import csv
from importlib import metadata
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

MAX_ITEMS = 50000
MAX_BYTES = 16 * 1024 * 1024
SOURCES = {"dpkg", "rpm", "python"}
FIELDS = ("name", "version", "architecture")
DPKG_QUERY = '${db:Status-Abbrev}\t${binary:Package}\t${Version}\t${Architecture}\n'
RPM_QUERY = "%{NAME}\t%{EPOCHNUM}:%{VERSION}-%{RELEASE}\t%{ARCH}\n"


def package(name, version, architecture):
    values = (name, version, architecture)
    if not all(isinstance(s, str) and 1 <= len(s) <= 300 and s.strip() == s and s.isprintable()
               for s in values):
        raise ValueError("invalid package metadata")
    return dict(zip(FIELDS, values))


def source_for(choice):
    if choice != "auto":
        return choice
    if sys.platform.startswith("linux"):
        for selected, tool in (("dpkg", "dpkg-query"), ("rpm", "rpm")):
            if shutil.which(tool):
                return selected
    return "python"


def command_records(source):
    if source == "dpkg":
        args = ["dpkg-query", "-W", f"-f={DPKG_QUERY}"]
    else:
        args = ["rpm", "-qa", "--queryformat", RPM_QUERY]
    env = dict(os.environ, LC_ALL="C")
    result = subprocess.run(args, env=env, capture_output=True, timeout=15, check=False)
    if result.returncode != 0:
        raise ValueError(f"local {source} query failed; verify package database access")
    if len(result.stdout) > MAX_BYTES:
        raise ValueError("local package query produced too much data")
    for index, line in enumerate(result.stdout.decode("utf-8").splitlines(), start=1):
        if index > MAX_ITEMS:
            raise ValueError("package limit exceeded")
        cols = line.split("\t")
        if source == "dpkg":
            if len(cols) != 4 or len(cols[0]) != 3:
                raise ValueError("unexpected dpkg output")
            if cols[0][1] != "i":
                continue  # residual configuration files and incomplete records are not installed
            name, version, arch = cols[1:]
        else:
            if len(cols) != 3:
                raise ValueError("unexpected rpm output")
            name, version, arch = cols
        yield package(name, version, arch)


def python_records():
    for index, dist in enumerate(metadata.distributions(), start=1):
        if index > MAX_ITEMS:
            raise ValueError("package limit exceeded")
        name, version = dist.metadata.get("Name"), dist.version
        if name and version:
            yield package(name, version, "not_reported")


def snapshot(source):
    iterator = python_records() if source == "python" else command_records(source)
    unique = {(r["name"], r["version"], r["architecture"]) for r in iterator}
    return {"schema_version": 1, "source": source, "packages": [package(*row) for row in sorted(unique)]}


def sheet_safe(s):
    return "'" + s if s.startswith(("=", "+", "-", "@")) else s


def to_csv(data):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(("source", *FIELDS))
    for row in data["packages"]:
        writer.writerow([data["source"], *(sheet_safe(row[k]) for k in FIELDS)])
    return buf.getvalue()


def load_snapshot(path):
    with path.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("snapshot exceeds 16 MiB")
    body = json.loads(raw)
    if (not isinstance(body, dict) or type(body.get("schema_version")) is not int or body["schema_version"] != 1
            or body.get("source") not in ("dpkg", "rpm", "python")
            or not isinstance(body.get("packages"), list) or len(body["packages"]) > MAX_ITEMS):
        raise ValueError("unsupported snapshot schema")
    grouped = defaultdict(set)
    for row in body["packages"]:
        if not isinstance(row, dict):
            raise ValueError("invalid package record")
        rec = package(*(row.get(k) for k in FIELDS))
        grouped[rec["name"], rec["architecture"]].add(rec["version"])
    return body["source"], grouped


def compare(before_path, after_path):
    source, a = load_snapshot(before_path)
    other, b = load_snapshot(after_path)
    if source != other:
        raise ValueError("only snapshots from the same backend can be compared")
    report = {"source": source, "added": [], "removed": [], "version_changes": []}
    for name, arch in sorted(a.keys() | b.keys()):
        key = name, arch
        old, new = sorted(a.get(key, ())), sorted(b.get(key, ()))
        if old != new:
            category = "added" if not old else "removed" if not new else "version_changes"
            report[category].append({"name": name, "architecture": arch, "before": old, "after": new})
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("--source", choices=["auto", "dpkg", "rpm", "python"], default="auto")
    export.add_argument("--format", choices=["json", "csv"], default="json")
    export.add_argument("--output", type=Path, help="new file; default stdout")
    diff = commands.add_parser("compare")
    diff.add_argument("--before", required=True, type=Path)
    diff.add_argument("--after", required=True, type=Path)
    a = p.parse_args()
    try:
        if a.command == "export":
            data = snapshot(source_for(a.source))
            rendered = to_csv(data) if a.format == "csv" else json.dumps(data, indent=2) + "\n"
            if len(rendered.encode("utf-8")) > MAX_BYTES:
                raise ValueError("rendered inventory exceeds 16 MiB")
            if a.output:
                with a.output.open("x", encoding="utf-8", newline="") as f:
                    f.write(rendered)
                print(f"Inventory saved ({len(data['packages'])} packages).")
            else:
                sys.stdout.write(rendered)
        else:
            print(json.dumps(compare(a.before, a.after), indent=2))
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired) as exc:
        print(f"Cannot process inventory: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
