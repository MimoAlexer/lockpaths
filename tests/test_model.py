"""Cargo.lock identity and resolution cases, without registry access."""

import tempfile
import unittest
from pathlib import Path

from lockpaths.model import InputError, Lockfile, Package, version_key

REGISTRY = "registry+https://crate.invalid/index"
GIT = "git+https://git.invalid/lib?rev=topic"
ROOT = Path(__file__).resolve().parents[1]


def row(name, version="1.0.0", **kwargs):
    return dict(name=name, version=version, **kwargs)


class IdentityTests(unittest.TestCase):
    def test_reference_forms_and_duplicate_edges(self):
        app = row("app", dependencies=["short", "lib 1.0.0", "short",
                                        f"lib 2.0.0 ({REGISTRY})"])
        g = Lockfile({"package": [app, row("lib", source=REGISTRY),
                                  row("lib", "2.0.0", source=REGISTRY), row("short")]})
        self.assertEqual(g.dependencies[g.root(None)], (
            Package("lib", "1.0.0", REGISTRY), Package("lib", "2.0.0", REGISTRY),
            Package("short", "1.0.0"),
        ))
        self.assertEqual(g.parents[g.select("short")], (g.select("app"),))

    def test_local_registry_twins_and_two_roots(self):
        g = Lockfile.load(ROOT / "examples/workspace.lock")
        self.assertIsNone(g.inferred_root())
        with self.assertRaisesRegex(InputError, "--root"):
            g.root(None)
        with self.assertRaisesRegex(InputError, "ambiguous.*::local"):
            g.select("bridge@1.0.0")
        local = g.select("bridge::local")
        remote = g.select("bridge@1.0.0::registry+https://packages.invalid/index")
        self.assertEqual(g.dependencies[g.select("plugin")], (local, remote))
        self.assertEqual(g.dependencies[g.select("editor")], (remote,))

    def test_git_source_preserves_pinned_revision(self):
        other = row("lib", source=REGISTRY)
        git = row("lib", source=GIT + "#abc")
        for suffix in ("", "#abc"):
            app = row("app", dependencies=[f"lib 1.0.0 ({GIT}{suffix})"])
            g = Lockfile({"package": [app, git, other]})
            self.assertEqual(g.dependencies[g.select("app")], (g.select(f"lib::{GIT}#abc"),))
        for ref, message in [(GIT, "ambiguous"), (GIT + "#wrong", "unknown")]:
            app = row("app", dependencies=[f"lib 1.0.0 ({ref})"])
            with self.assertRaisesRegex(InputError, message):
                Lockfile({"package": [app, git, row("lib", source=GIT + "#def")]})

    def test_legacy_root_and_replacement(self):
        g = Lockfile({"root": row("demo", dependencies=["old"]),
                      "package": [row("old", replace="new 1.0.0"), row("new"), row("other")]})
        self.assertEqual(g.root(None).name, "demo")
        self.assertEqual(g.dependencies[g.select("old")], (g.select("new"),))
        self.assertEqual(g.version, 1)

    def test_lockfile_formats_and_bom(self):
        for version in (1, 2, 3, 4):
            self.assertEqual(Lockfile({"version": version, "package": [row("app")]}).version,
                             version)
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "Cargo.lock"
            file.write_text('\ufeff[[package]]\nname="app"\nversion="1.0.0"\n', encoding="utf-8")
            self.assertEqual(Lockfile.load(file).root(None).name, "app")

    def test_invalid_records_rejected_even_outside_root(self):
        cases = [
            {}, {"package": {}}, {"package": [True]}, {"package": [{}]},
            {"package": [row("app"), row("app")]},
            {"package": [row("app"), row("other", dependencies=["missing"])]},
            {"package": [row("app", dependencies=12)]},
            {"package": [row("app", dependencies=[None])]},
            {"package": [row("a", dependencies=["a 1.0.0 broken"])]},
            {"package": [row("app", dependencies=["a"]), row("a"), row("a", "2.0.0")]},
            {"package": [row("app", dependencies=["b"], replace="b"), row("b")]},
            {"package": [row("lib", source=12)]}, {"package": [row("lib", checksum=[])]},
            {"package": [row("invalid name")]}, {"package": [row("aa", "not-semver")]},
            {"package": [row("lib", source="registry+invisible\u001bdata")]},
            {"package": [row("app")], "version": True},
            {"package": [row("app")], "version": 5},
        ]
        for case in cases:
            with self.subTest(raw=case), self.assertRaises(InputError):
                Lockfile(case)

    def test_semver_order_and_build_label_tiebreak(self):
        versions = [
            "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta",
            "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0",
            "1.0.0+abc", "1.0.0+xyz", "1.2.4", "1.10.2", "2.0.0", "10.0.0",
        ]
        self.assertEqual(sorted(reversed(versions), key=version_key), versions)
        for bad in ("1.0", "01.0.0", "1.0.0-alpha..beta", "1.0.0-02", "1.0.0+"):
            with self.subTest(version=bad), self.assertRaises(InputError):
                version_key(bad)

    def test_selectors_are_unambiguous(self):
        g = Lockfile({"package": [row("app"), row("app", "1.2.3+dev")]})
        self.assertEqual(g.select("app@1.2.3+dev::local").version, "1.2.3+dev")
        for bad in ("", "app", "@", "app@", "app::", "app@0.0.1", "no-package"):
            with self.subTest(selector=bad), self.assertRaises(InputError):
                g.select(bad)
