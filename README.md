# Software Inventory Exporter

A local, read-only Python CLI that exports installed software records and compares snapshots. It never installs, upgrades, removes, or scans for software and never calls a network service.

Requires Python 3.10+. Run:

    python inventory.py export --source auto --output inventory.json
    python inventory.py export --source python --format csv
    python inventory.py compare --before before.json --after after.json

On Linux, auto chooses an available dpkg-query or rpm executable, in that order. Override with `--source dpkg` or `--source rpm` when needed. On other platforms it inventories distributions visible to the current Python interpreter. That is useful for a virtual environment but is **not** a list of all Windows or macOS apps. Use the same backend when comparing. A missing program or inaccessible database yields exit 2. A legitimate inventory may be empty.

There is no semantic version ordering: versions are compared as exact strings, and multiple versions of a package can coexist. Keys include name and architecture. JSON is suitable for further comparisons; CSV is separate and prefixes cells beginning with formula characters with an apostrophe. Results represent the selected inventory source, not unregistered executables or all users' applications. Package names and versions can be sensitive, so review before sharing.

Export never overwrites an existing file. Native package queries have a 15-second timeout. Input snapshots are limited to 16 MiB and 50,000 package records. Exit 0 means the requested inventory operation ran; exit 2 means input, query, or output failure.

## Exercise

Compare the two samples. You should find one addition, one removal and one version change. Export your current Python environment into two distinct files without installing anything, then compare them; the diff should be empty if nothing changed.

## Tests

    python -m unittest discover -v

The suite runs the real CLI for Python inventory, exports, and snapshot comparisons, and simulates native package output in unit tests. Debian and RPM CLI formats are documented in the [dpkg-query manual](https://manpages.debian.org/dpkg-query) and [RPM query format reference](https://rpm.org/docs/latest/man/rpm-queryformat.7.html).
