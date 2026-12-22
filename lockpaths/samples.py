"""The portable demo uses the same synthetic files and report functions as the CLI."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .model import Package

# The builder reads this allowlist. Unrelated lockfiles never enter the release.
SAMPLES = {
    "before": "Initial build with two codec versions",
    "trial": "Temporary beta version and extra dependency",
    "after": "Final build with a changed Git source",
    "branches": "Longer first-hop routes to several codec IDs",
    "coexist-before": "Versions split across branches with a pair of same-version sources",
    "coexist-after": "A new overlap and two branches exchanging a source variant",
    "consumers": "Direct and transitive reverse dependencies",
    "cover": "Two interchangeable first-hop pairs, one required edge and two covered links",
    "cycles": "Disconnected components and cycles",
    "cycle-cuts": "A self-loop and two independent returns sharing an intermediate package",
    "cycles-next": "Cycles regroup, disappear and form",
    "detours": "Mandatory links and alternative paths",
    "disjoint": "Independent links through a shared parser and a direct import",
    "impact-before": "A shared asset and a cycle before a dependency edit",
    "impact-after": "The same asset after a single edge is removed",
    "layers": "Two longest dependency chains, a cyclic parser and a self-loop",
    "layers-extended": "A longer prerequisite path that leaves every previous link intact",
    "layers-next": "One longest chain rerouted through a theme and a new root version",
    "legacy": "A desk application with legacy metadata checksums",
    "loss-before": "Removal effects before a branch swap and a codec source change",
    "loss-after": "Equal-sized removals with different affected IDs",
    "modern": "The same desk graph with inline checksums",
    "owners-before": "A shared dependency and two direct source twins",
    "owners-after": "An upgraded branch and two first-hop moves",
    "removal": "Simulated cuts with surviving routes",
    "return": "Two tied cycles, two detours and a mandatory return link",
    "review-before": "Two input versions using different source variants",
    "review-after": "Rewired source variants and an updated renderer",
    "routes-before": "Two shortest paths through camera and editor",
    "routes-after": "A different pair of shortest paths with one route retained",
    "sources": "Source groups and cross-source links",
    "split-before": "Two tools using different codec versions",
    "split-after": "Two tools switching codec versions",
    "suite": "Three applications sharing dependencies",
    "suite-next": "A renamed client, a retired worker and a new importer",
    "workspace": "Local and registry variants of one version",
}


def read_sample(name: str) -> bytes:
    from importlib.resources import files

    from .model import InputError

    if name not in SAMPLES:
        raise InputError(f"unknown bundled example {name!r}")
    filename = f"{name}.lock"
    # In a zipapp use the embedded resources even if there are similarly named
    # files in the working directory. In source builds use the public fixtures.
    bundled = files("lockpaths").joinpath("_examples").joinpath(filename)
    try:
        if bundled.is_file():
            return bundled.read_bytes()
        return (Path(__file__).resolve().parents[1] / "examples" / filename).read_bytes()
    except OSError as exc:
        raise InputError(f"cannot read bundled example {filename}: {exc}") from exc


def demo() -> tuple[dict, set[Package]]:
    from . import reports
    from .model import Lockfile

    before = Lockfile.from_bytes(read_sample("before"), "before.lock")
    after = Lockfile.from_bytes(read_sample("after"), "after.lock")
    root = before.select("app")
    results = {
        "deps": reports.deps(before, root),
        "why": reports.why(before, root, before.select("codec@1.0.0"), 20),
        "duplicates": reports.duplicates(before, root, explain=True),
        "diff": reports.diff(before, after, root, after.select("app"), summary=True),
    }
    return {"reports": results}, before.dependencies.keys() | after.dependencies.keys()
