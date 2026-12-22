"""Black-box CSV/JSON joins on a lockfile with hand-numbered package IDs."""

import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HEADERS = {
    "packages": ("package_id name version source_kind source checksum role distance "
                 "required_by_count dependency_count version_count source_count").split(),
    "edges": ["dependent_id", "dependency_id"],
}
INDEX = 'registry+https://a.invalid/index,"blue"'
MIRROR = "registry+https://b.invalid/index"
GIT = "git+https://repo.invalid/team,tools#" + "a" * 40

# Intentionally ordered by the entire snapshot, including the invisible IDs
# 1, 6 and 7. The lockfile itself is emitted in reverse order.
PACKAGES = {
    1: ("admin", "1.0.0", None),
    2: ("app", "1.0.0", None),
    3: ("bridge", "1.0.0", GIT),
    4: ("codec", "2.0.0", None),
    5: ("codec", "2.0.0", INDEX),
    6: ("codec", "2.0.0", MIRROR),
    7: ("codec", "10.0.0-rc.2", INDEX),
    8: ("codec", "10.0.0", MIRROR),
    9: ("tail", "1.0.0", None),
}
GRAPH = {1: [2, 4, 6, 7], 2: [5, 4, 3, 4], 3: [4, 8, 2], 4: [8], 5: [8, 2],
         6: [7, 8], 7: [8], 8: [9], 9: [9]}
DEPTH = {2: 0, 3: 1, 4: 1, 5: 1, 8: 2, 9: 3}
CHECKSUM = {5: "b" * 64, 8: "c" * 64}


def lock_text():
    def reference(i):
        name, version, source = PACKAGES[i]
        return f"{name} {version}" + (f" ({source})" if source else "")

    lines = ["version = 4"]
    for i in reversed(PACKAGES):
        name, version, source = PACKAGES[i]
        lines.extend(["", "[[package]]", f'name = "{name}"', f'version = "{version}"'])
        if source:
            lines.append(f"source = {json.dumps(source)}")
        if i in CHECKSUM:
            lines.append(f'checksum = "{CHECKSUM[i]}"')
        lines.append(f"dependencies = {json.dumps(list(map(reference, GRAPH[i])))}")
    return "\n".join(lines) + "\n"


class ExportOracleTests(unittest.TestCase):
    def table(self, name, rooted, alias):
        command = [sys.executable, "-B", "-S", "-m", "lockpaths", "export", "-", "--table", name]
        if rooted:
            command.extend(["--root", "app"])
        if alias:
            command.append("--alias-sources")

        def run(*flags):
            proc = subprocess.run([*command, *flags], cwd=ROOT, input=lock_text(),
                                  capture_output=True, encoding="utf-8", timeout=10)
            self.assertEqual(proc.returncode, 0, (command, proc.stderr))
            self.assertFalse(proc.stderr)
            if alias:
                self.assertNotIn(".invalid", proc.stdout)
            return proc.stdout

        data = json.loads(run("--json"))
        reader = csv.DictReader(io.StringIO(run(), newline=""), strict=True)
        self.assertEqual(data["table"], name)
        self.assertEqual(data["root_id"], 2 if rooted else None)
        self.assertEqual(data["columns"], HEADERS[name])
        self.assertEqual(reader.fieldnames, HEADERS[name])
        expected = [{k: "" if v is None else str(v) for k, v in row.items()} for row in data["rows"]]
        self.assertCountEqual(list(reader), expected)
        return data["rows"]

    def check_join(self, rooted, alias):
        packages = self.table("packages", rooted, alias)
        edges = self.table("edges", rooted, alias)
        visible = set(DEPTH if rooted else PACKAGES)
        self.assertCountEqual((p["package_id"] for p in packages), visible)
        by_id = {p["package_id"]: p for p in packages}
        expected = {(p, q) for p in visible for q in GRAPH[p] if q in visible}
        joined = [(e["dependent_id"], e["dependency_id"]) for e in edges]
        self.assertCountEqual(joined, expected)
        aliases = {}
        for i, row in by_id.items():
            name, version, source = PACKAGES[i]
            distance = DEPTH[i] if rooted else None
            role = {None: "unscoped", 0: "root", 1: "direct"}.get(distance, "transitive")
            if alias and source:
                self.assertTrue(row["source"])
                self.assertEqual(aliases.setdefault(source, row["source"]), row["source"])
            self.assertEqual(row, {
                "package_id": i, "name": name, "version": version,
                "source_kind": source.split("+")[0] if source else "local",
                "source": aliases.get(source, source), "checksum": CHECKSUM.get(i),
                "role": role, "distance": distance,
                "required_by_count": sum(q == i for p, q in joined),
                "dependency_count": sum(p == i for p, q in joined),
                "version_count": len({PACKAGES[j][1] for j in visible if PACKAGES[j][0] == name}),
                "source_count": len({PACKAGES[j][2] for j in visible if PACKAGES[j][:2] == (name, version)}),
            })
        self.assertEqual(len(set(aliases.values())), len(aliases))

    def test_export_scopes_and_aliases(self):
        for rooted in (False, True):
            for alias in (False, True):
                with self.subTest(rooted=rooted, alias=alias):
                    self.check_join(rooted, alias)
