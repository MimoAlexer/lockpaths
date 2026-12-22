"""Check a trusted Lockpaths release ZIP. This executes its Python code."""

import argparse
from contextlib import closing
import csv
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path, PurePosixPath
import runpy
import sqlite3
import stat
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = runpy.run_path(str(ROOT / "lockpaths" / "__init__.py"))["__version__"]
TOP = f"lockpaths-{VERSION}"
BEFORE = "examples/before.lock"
AFTER = "examples/after.lock"
JUNK = {
    "__pycache__", "__macosx", ".git", ".svn", ".hg", ".venv", ".tox",
    ".pytest_cache", ".ruff_cache", ".mypy_cache", ".ds_store", ".coverage",
    ".env", "build", "dist",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unpack(archive, destination):
    """Check archive layout before extracting into a new temporary directory."""
    seen = set()
    with zipfile.ZipFile(archive) as bundle:
        for entry in bundle.infolist():
            name = entry.filename
            path = PurePosixPath(name)
            require(
                path.parts and path.parts[0] == TOP
                and ".." not in path.parts and "\\" not in name and ":" not in name
                and str(path) + ("/" if entry.is_dir() else "") == name,
                f"unexpected path in ZIP: {name!r} (expected {TOP}/)",
            )
            kind = stat.S_IFMT(entry.external_attr >> 16)
            require(kind in (0, stat.S_IFDIR, stat.S_IFREG), f"special file: {name!r}")
            key = str(path).casefold()
            require(key not in seen, f"duplicate path: {name!r}")
            seen.add(key)
            for part in PurePosixPath(key).parts:
                require(
                    part not in JUNK and not part.endswith((".pyc", ".pyo", ".egg-info", ".zip")),
                    f"unwanted release artifact: {name!r}",
                )
        bundle.extractall(destination)

    root = destination / TOP
    for file in ("README.md", "lockpaths/__init__.py", "lockpaths/__main__.py", BEFORE, AFTER):
        target = root / file
        require(target.is_file() and target.stat().st_size, f"missing or empty {file}")
    require(any((root / "tests").glob("test_*.py")), "missing tests/test_*.py")
    return root


def clean_environment(home):
    # Avoid inheriting user package paths, settings, or external tool configuration.
    environment = {
        "HOME": str(home), "PATH": os.defpath, "TMP": str(home),
        "TEMP": str(home), "TMPDIR": str(home), "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1", "PIP_CONFIG_FILE": os.devnull,
        "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    }
    if "SYSTEMROOT" in os.environ:
        environment["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    return environment


def check_cli(root, app=None, launcher=None):
    environment = clean_environment(root.parent)
    command_base = [sys.executable, "-B", "-S", "-X", "utf8"]
    cwd = root
    if launcher is not None:
        cwd = root.parent / "outside installed environment"
        cwd.mkdir()
        command_base = [str(launcher)]
    elif app is None:
        command_base.extend(["-m", "lockpaths"])
    else:
        cwd = root.parent / "outside checkout"
        cwd.mkdir()
        command_base.extend(["-I", str(app.resolve())])

    def run(*args, expected=0, stdin=""):
        actual = [str(root / arg) if arg.startswith("examples/") else arg for arg in args]
        result = subprocess.run(
            command_base + actual,
            cwd=cwd, env=environment, encoding="utf-8", input=stdin,
            capture_output=True, timeout=20,
        )
        command = " ".join(command_base + actual)
        require(
            result.returncode == expected,
            f"{command} exited {result.returncode}, expected {expected}\n"
            f"{result.stderr or result.stdout}",
        )
        if expected == 2:
            require(result.stderr.strip() and not result.stdout.strip(),
                    f"{command} must send diagnostics only to stderr")
            require("Traceback" not in result.stderr, f"{command} leaked a traceback")
        else:
            require(result.stdout.strip(), f"{command} produced no output")
            require(not result.stderr.strip(), f"{command} emitted diagnostics: {result.stderr}")
        return result.stdout

    def example(*args, labels=(), selected="app"):
        rendered = run(*args, "--root", selected)
        for label in labels:
            require(label in rendered, f"{args[0]} text is missing {label!r}")
        report = json.loads(run(*args, "--root", selected, "--json"))
        require(isinstance(report, dict), f"{args[0]} must produce a JSON object")
        return report

    require(run("--version").strip() == f"lockpaths {VERSION}", "incorrect CLI version")
    help_text = run("--help")
    for action in ("demo", "roots", "stats", "order", "deps", "footprint", "cover", "dominators", "tree", "why", "cycle", "disjoint", "impact", "simulate", "graph",
                   "workspace", "workspace-diff", "export", "sources", "duplicates", "diff", "graph-diff", "path-diff", "chain-diff", "history", "bundle", "verify"):
        require(action in help_text, f"missing {action} in --help")

    entry_name = "console" if launcher else "portable" if app else "source"
    output = root.parent / (entry_name + " review.zip")
    receipt = json.loads(run("bundle", BEFORE, AFTER, "--root", "app", "--alias-sources",
                             "--trace", "codec", "--output", str(output), "--json",
                             "--exit-code", expected=1))
    require(receipt["file_count"] == 7 and receipt["sha256"] == sha256(output.read_bytes()).hexdigest(),
            "incorrect review ZIP receipt")
    with zipfile.ZipFile(output) as reports:
        require(reports.testzip() is None and len(reports.namelist()) == 7, "invalid review ZIP")
        require(reports.read("diff.json").decode("utf-8") ==
                run("diff", BEFORE, AFTER, "--root", "app", "--trace", "codec", "--alias-sources",
                    "--json"), "bundle contents differ from standalone diff")
        require(b"## Reachability bridges" in reports.read("review.md"),
                "missing rooted comparison in review")
    verified = json.loads(run("verify", str(output), "--json"))
    require(verified["consistent"] and verified["files_checked"] == 6
            and verified["archive_sources_aliased"], "invalid bundle verification")
    saved = json.loads(run("why", str(output), "codec@1.0.0", "--snapshot", "before", "--json"))
    require(saved["archive_sources_aliased"] and saved["snapshot"] == "before"
            and len(saved["paths"]) == 2 and saved["distance"] == 2,
            "unable to query the saved graph")
    run("why", str(output), "codec@1.0.0", "--snapshot", "after", expected=2)
    replay = json.loads(run("diff", str(output), "--from-bundle", "--routes", "--trace", "codec",
                            "--json", "--exit-code", expected=1))
    require(replay["from_bundle"] and replay["counts"] == verified["counts"] and
            replay["traces"][0]["name"] == "codec" and "routes" in replay,
            "saved comparison did not preserve the original selection")
    with zipfile.ZipFile(output) as reports:
        csv_data = run("export", str(output), "--from-bundle", "--table", "edges")
        require(csv_data.splitlines() == reports.read("edges.csv").decode().splitlines(),
                "saved edge IDs changed in export")
    page = json.loads(run("path-diff", str(output), "--from-bundle", "--target", "codec@1.0.0",
                          "--limit", "1", "--offset", "1", "--json", "--exit-code", expected=1))
    require(page["lost"] == "2" and page["next_offset"] is None and
            page["paths"][0][1]["name"] == "export", "wrong second lost route")
    require("Retained paths" in run("path-diff", BEFORE, AFTER, "--root", "app", "--target", "export",
                                    "--kind", "retained", "--markdown", "--exit-code"),
            "missing retained route")
    overlap = json.loads(run("diff", "examples/coexist-before.lock", "examples/coexist-after.lock",
                             "--root", "studio", "--trace", "codec", "--coexistence", "--json"))
    require(overlap["coexistence"]["changes"]["total"] == 3 and
            overlap["coexistence"]["multi_version"]["gained"] == 1,
            "branch duplicate comparison disagrees with both inputs")
    require("Duplicate dependencies within each branch" in
            run("diff", str(output), "--from-bundle", "--coexistence", "--markdown"),
            "missing duplicate comparison in the Markdown output")
    cycles = ("diff", "examples/cycles.lock", "examples/cycles-next.lock", "--cycles")
    structure = json.loads(run(*cycles, "--cycle-exit-code", "--json", expected=1))["cycles"]
    require(structure["states"]["merged"] == 1 and structure["edges"]["became_cyclic"] == 1
            and structure["edges"]["ceased_cyclic"] == 1, "wrong cycle transitions")
    require("Cycles through traced packages" in run(*cycles, "--trace", "b", "--markdown"),
            "missing anchored cycle in the Markdown report")
    run("diff", str(output), "--from-bundle", "--cycles", "--cycle-exit-code")
    run("verify", BEFORE, expected=2)
    paired = ("path-diff", str(output), "--from-bundle", "--target", "codec@1.0.0",
              "--after-target", "codec@2.0.0", "--kind", "gained")
    gained = json.loads(run(*paired, "--json", "--exit-code", expected=1))
    require(gained["target_changed"] and gained["changed"] and gained["retained"] == "2"
            and gained["gained"] == "1" and gained["paths"][0][-1] == gained["after_target"],
            "wrong paired route change")
    group = json.loads(run(*paired, "--consumers", "all", "--json"))
    require(group["retained"] == "4" and group["gained"] == "2", "wrong paired consumer counts")
    pin = json.loads(run("path-diff", BEFORE, AFTER, "--root", "app", "--target", "stamp",
                         "--after-target", "stamp", "--json", "--exit-code", "--alias-sources"))
    require(pin["target_changed"] and not pin["changed"], "pin change counted as rerouting")
    route_changes = ("path-diff", "examples/routes-before.lock", "examples/routes-after.lock",
                     "--target", "pixels", "--root", "studio", "--consumers", "all")
    final = json.loads(run(*route_changes, "--kind", "lost", "--offset", "1", "--limit", "1",
                           "--json", "--exit-code", expected=1))
    require([final[k] for k in ("lost", "retained", "gained")] == ["2", "3", "2"]
            and final["next_offset"] is None and final["consumers"]["changed"] == 3
            and [p["name"] for p in final["paths"][0]] == ["editor", "filter", "pixels"],
            "reverse route comparison gave the wrong consumer page")
    require("Changed consumers 3 of 5" in run(*route_changes, "--markdown"),
            "missing consumer changes in Markdown")
    lost = json.loads(run("path-diff", str(output), "--from-bundle", "--consumers", "all",
                          "--target", "codec@1.0.0", "--paths-only", "--json"))
    require(lost["lost"] == "4" and lost["after"]["count"] == "0" and
            "rows" not in lost["consumers"], "incorrect saved consumer changes")
    run("bundle", BEFORE, AFTER, "--output", str(output), expected=2)
    require(sha256(output.read_bytes()).hexdigest() == receipt["sha256"], "existing ZIP was changed")
    check_demo(run, root)
    roots = json.loads(run("roots", BEFORE, "--json"))
    require(roots["inferred"]["name"] == "app", "bad inferred root")
    deps = example("deps", BEFORE)
    direct = packages(deps["direct"])
    transitive = packages(deps["transitive"])
    require(set(direct).isdisjoint(transitive), "dependency groups overlap")
    require(all(name != "app" for name, _, _ in direct + transitive), "root in dependencies")
    versions = {version for name, version, _ in direct + transitive if name == "codec"}
    require(versions == {"1.0.0", "2.0.0"}, "missing expected codec dependencies")

    independent = ("cycle", "examples/cycle-cuts.lock", "editor", "--disjoint")
    edges = json.loads(run(*independent, "edges", "--limit", "1", "--json"))
    nodes = json.loads(run(*independent, "packages", "--json"))
    require(edges["maximum"] == len(edges["cut"]["edges"]) == 3 and edges["omitted"] == 2
            and nodes["maximum"] == 2 and nodes["self_loop"]
            and [p["name"] for p in nodes["cut"]["packages"]] == ["gate"],
            "incorrect independent cycle counts or cuts")
    require("No return path" in run(*independent, "packages", "--avoid", "gate",
                                    "--avoid-edge", "editor", "editor"), "cycle cut failed on replay")
    cycle = ("cycle", "examples/return.lock", "editor", "--root", "studio")
    drawing = json.loads(run(*cycle, "--diagram", "--json"))
    require(drawing["shortest_count"] == "2" and len(drawing["edges"]) == 10
            and sum(e["mandatory"] for e in drawing["edges"]) == 1
            and sum(e["shortest"] for e in drawing["edges"]) == 5, "incorrect cycle graph")
    picture = run(*cycle, "--diagram", "--avoid-edge", "dispatch", "editor")
    require(picture.startswith("digraph lockpaths") and 'label="cut"' in picture
            and "No return path" in picture, "lost cycle context after an omission")
    paths = json.loads(run(*cycle, "--alternatives", "--mandatory", "--branches", "--json"))
    require([len(p) - 1 for p in paths["paths"]] == [3, 3, 4, 5]
            and paths["branches"]["reaching"] == 3 and paths["shortest_count"] == "2"
            and [p["name"] for p in paths["mandatory"]["packages"]] == ["dispatch"],
            "wrong cycles, detour lengths or mandatory IDs")
    require("No return path" in run(*cycle, "--avoid-edge", "dispatch", "editor"),
            "one cut should remove every cycle through the editor")
    why = example("why", BEFORE, "codec@1.0.0")
    require(why["paths"], "no paths to codec@1.0.0")
    for path in why["paths"]:
        chain = packages(path)
        require(chain[0][0] == "app" and chain[-1][:2] == ("codec", "1.0.0"),
                f"incorrect path endpoints: {chain!r}")
        require(chain[1] in direct and all(node in transitive for node in chain[2:]),
                f"path disagrees with dependency groups: {chain!r}")

    streamed = run("diff", BEFORE, "-", "--root", "app", "--json", "--exit-code",
                   stdin=(root / AFTER).read_text(encoding="utf-8"), expected=1)
    require(streamed == run("diff", BEFORE, AFTER, "--root", "app", "--json"),
            "piped diff does not match file input")
    run("history", "-", BEFORE, "-", expected=2)
    branch = example("diff", "examples/owners-before.lock", "examples/owners-after.lock",
                     "--by-branch", "--trace", "share", "--alias-sources",
                     labels=("moved 2", "coverage changed 1", "First-hop paths before (2 of 2)"))
    require(branch["by_branch"]["counts"]["identity_only"] == 1 and
            len(branch["by_branch"]["witnesses"]["after"]["paths"]) == 1,
            "incorrect branch comparison")
    markdown = run("diff", BEFORE, AFTER, "--root", "app", "--markdown", "--alias-sources",
                   "--trace", "codec", "--exit-code", expected=1)
    require(markdown == (root / "docs/review.md").read_text(encoding="utf-8"),
            "the Markdown review does not match the bundled report")
    review = example("diff", "examples/review-before.lock", "examples/review-after.lock",
                     "--review", "--alias-sources", labels=("same IDs, different links",))
    require(review["review"]["relationships"]["counts"]["rewired"] == 1 and
            review["review"]["checksums"]["total"] == 1, "incorrect review sections")
    losses = example("diff", "examples/loss-before.lock", "examples/loss-after.lock",
                     "--dominators", "--trace", "capture", "--limit", "1", selected="studio",
                     labels=("lost in both 1", "Before only 2", "3 more removal effects"))
    change = losses["dominators"]["changes"]["rows"][0]
    require(change["state"] == "mixed" and change["before"] == change["after"] == 3 and
            change["lost_in_both"] == 1, "missed swap within equal-size loss sets")
    routes = example("diff", "examples/routes-before.lock", "examples/routes-after.lock",
                     "--routes", "--trace", "pixels", "--limit", "1", selected="studio",
                     labels=("rerouted 2", "Shortest path changes for pixels@1.0.0"))
    route = routes["routes"]["witnesses"]["rows"][0]
    require(route["lost"][1]["name"] == "editor" and route["gained"][1]["name"] == "export",
            "wrong exclusive shortest paths")
    bridge = example("diff", "examples/impact-before.lock", "examples/impact-after.lock",
                     "--bridges", "--trace", "asset", "--limit", "1", selected="studio",
                     labels=("became bridge 1", "Before bypass for viewer@1.0.0"))
    bypass = bridge["bridges"]["bypasses"]["rows"][0]
    require(bypass["side"] == "before" and [p["name"] for p in bypass["path"]] ==
            ["studio", "editor", "render", "brush", "asset"], "wrong alternate route")
    affected = example("diff", "examples/impact-before.lock", "examples/impact-after.lock",
                       "--impact", "--limit", "1", "--alias-sources", selected="studio",
                       labels=("upstream consumers 3 | unaffected 2", "Paths to nearest change"))
    require(affected["impact"]["before"]["sites"]["total"] == 1 and
            affected["impact"]["after"]["consumers"]["omitted"] == 2,
            "root cycle leaked into upstream impact")
    converted = json.loads(run("diff", "examples/legacy.lock", "examples/modern.lock",
                               "--root", "desk", "--exit-code", "--json", "--trace", "filter"))
    require(not converted["changed"] and
            converted["traces"][0]["before"]["packages"][0]["checksum"] == "synthetic-value-42",
            "equivalent legacy checksum metadata was lost")
    check_delta(example)
    check_footprint(example)
    cover = example("cover", "examples/cover.lock", "--target", "canvas",
                    labels=("Minimum 3 of 7 direct links", "With draw@1.0.0 selected instead"))
    require(cover["plan_count"] == "4" and cover["target"]["selected_in"] == "2"
            and [r["name"] for r in cover["selected"]]
            == ["canvas", "engine", "image"]
            and [r["name"] for r in cover["target"]["alternative"]["path"]]
            == ["app", "draw", "canvas"], "incorrect minimum direct edge cover")
    run("cover", "examples/cover.lock", "--target", "canvas", expected=2)
    check_history(run, root.parent / (entry_name + " builds.sqlite"))
    ordering = ("order", "examples/layers.lock", "--root", "album", "--target", "theme")
    levels = json.loads(run(*ordering, "--json"))
    require(levels["longest_count"] == "2" and levels["longest_chain"] == [2, 5, 3, 1]
            and levels["focus"]["slack"] == 2 and levels["cyclic_group_count"] == 2,
            "incorrect prerequisite layers or critical groups")
    require("Layer 2" in run(*ordering, "--critical"), "missing dependency layers")
    run(*ordering, "--layer", "5", expected=2)
    page = json.loads(run(*ordering, "--chains", "--json"))
    require(page["chains"] == [[6, 1]] and page["chain_length"] == 2
            and page["chain_count"] == "1" and page["longest_count"] == "2",
            "slack target did not select the best chain through its own group")
    require("#2 -> #5 -> #4 -> #1" in run(*ordering[:4], "--chains", "--offset", "1"),
            "incorrect second chain")
    run(*ordering, "--offset", "0", expected=2)
    drawing = json.loads(run(*ordering, "--diagram", "--hide-context", "--json"))
    require([n["group_id"] for n in drawing["nodes"]] == [1, 6] and len(drawing["edges"]) == 1
            and drawing["edges"][0]["from"] == "g6" and drawing["edges"][0]["every_chain"],
            "incorrect longest chain through the self-loop")
    require("g2 -> g5" in run(*ordering[:4], "--diagram"), "incorrect dependency arrow")
    pair = ("diff", "examples/layers.lock", "examples/layers-next.lock", "--root", "album",
            "--order", "--trace", "export")
    shifts = json.loads(run(*pair, "--order-exit-code", "--json", expected=1))["order"]
    witness = shifts["traced"]["rows"][0]
    require((shifts["lost"], shifts["retained"], shifts["gained"]) == ("1", "1", "1")
            and witness["state"] == "unchanged" and witness["retained"] == "0",
            "failed to distinguish chain changes from layer changes")
    require("Global longest chains containing traced packages" in run(*pair, "--markdown"),
            "missing dependency order table")
    run("diff", BEFORE, AFTER, "--order-exit-code", expected=2)
    chain = ("chain-diff", "examples/layers.lock", "examples/layers-next.lock", "--root", "album")
    page = json.loads(run(*chain, "--kind", "gained", "--json", "--exit-code", expected=1))
    require(page["chains"] == [[2, 6, 4, 1]] and page["side"] == "after"
            and page["retained"] == page["lost"] == page["gained"] == "1",
            "incorrect gained longest chain")
    require("#2 -> #5 -> #4 -> #1" in run(*chain), "missing lost longest chain")
    require("#2 -> #5 -> #3 -> #1" in run(*chain, "--kind", "retained", "--markdown"),
            "missing retained longest chain")
    run(*chain, "--offset", "-1", expected=2)
    reason = json.loads(run(*chain, "--explain", "--json"))["explanations"][0]
    require(reason["state"] == "links_changed" and reason["missing_links"] == [
        {"from": 5, "to": 4, "other_from": 5, "other_to": 4}], "incorrect missing group link")
    require("no counterpart" in run(*chain, "--explain", "--markdown"), "missing chain explanation")
    longer = json.loads(run(*chain[:2], "examples/layers-extended.lock", *chain[3:], "--explain", "--json"))
    require([row["length_gap"] for row in longer["explanations"]] == [1, 1],
            "failed to identify intact chains below the new maximum")
    run(*ordering, "--diagram", "--chains", expected=2)
    check_stats(example)
    check_tree(run)
    check_workspace(run)
    selection = ("export", "examples/workspace.lock", "--root", "plugin", "--alias-sources")
    inventory = list(csv.DictReader(StringIO(run(*selection))))
    pairs = list(csv.DictReader(StringIO(run(*selection, "--table", "edges"))))
    require([row["package_id"] for row in inventory] == ["1", "2", "4"] and
            [(r["dependent_id"], r["dependency_id"]) for r in pairs] == [("4", "1"), ("4", "2")],
            "CSV tables do not join on scoped IDs")
    require(json.loads(run(*selection, "--json"))["root_id"] == 4,
            "wrong JSON root ID")
    comparison = ("export", "examples/split-before.lock", "--compare", "examples/split-after.lock",
                  "--root", "app", "--changes-only", "--exit-code")
    changed_ids = {r["package_id"] for r in csv.DictReader(StringIO(run(*comparison, expected=1)))}
    links = json.loads(run(*comparison, "--table", "edges", "--json", expected=1))["rows"]
    require(len(links) == 5 and all({str(e["dependent_id"]), str(e["dependency_id"])} <= changed_ids
                                   for e in links), "two-build exports lost an endpoint")
    scope = ("workspace-diff", "examples/split-before.lock", "examples/split-after.lock",
             "--root", "app", "--root", "exporter", "--trace", "codec")
    changes = json.loads(run(*scope, "--json", "--exit-code", expected=1))
    require(changes["counts"]["moved"] == 3 and changes["edges"]["total"] == 8,
            "wrong application changes")
    require("Trace codec" in run(*scope, "--summary"), "missing per-root trace")
    review = run("workspace-diff", "examples/suite.lock", "examples/suite-next.lock",
                 "--pair", "desktop", "client", "--root", "server", "--removed-root", "worker",
                 "--added-root", "importer", "--trace", "store", "--alias-sources", "--markdown")
    require(review == (root / "docs/workspace-review.md").read_text(encoding="utf-8"),
            "incorrect workspace Markdown review")
    check_sources(example)
    check_diagrams(run)
    check_simulation(example)
    check_trace(example)
    page = example("why", BEFORE, "bits", "--offset", "2", "--limit", "1",
                   labels=("Shortest path count: 3 | offset 2", "preview@0.2.0"))
    require(page["next_offset"] is None and page["paths"][0][1]["name"] == "preview",
            "wrong last shortest-path page")
    routes = example("why", "examples/detours.lock", "sink", "--alternatives",
                     "--max-extra-hops", "1", labels=("Simple paths", "[depth 5]"))
    require([len(path) - 1 for path in routes["paths"]] == [4, 5, 5] and not routes["truncated"],
            "hop-limited path enumeration was incomplete")
    selected = example("why", "examples/branches.lock", "codec@2.0.0", "--via", "tools",
                       "--branches", "--mandatory", labels=("First hops reaching target: 2 of 3",))
    require(selected["distance"] == 3 and selected["unrestricted_distance"] == 2 and
            selected["branches"]["rows"][1]["extra_hops"] == 1,
            "a longer branch route was lost")
    ranked = example("dominators", "examples/removal.lock", "--target", "x", "--limit", "1",
                     labels=("Other IDs lost", "Focus on x@1.0.0", "Other IDs disconnected (1)"))
    require(ranked["rows"][0]["package"]["name"] == "plugin" and
            ranked["rows"][0]["disconnected"] == 3 and ranked["omitted"] == 8,
            "wrong dominator ranking")
    require([p["name"] for p in ranked["target"]["ancestors"]] == ["app", "plugin"] and
            [p["name"] for p in ranked["target"]["disconnected"]] == ["y"],
            "wrong focused dominator report")
    bridges = example("dominators", "examples/removal.lock", "--limit", "1", "--edge", "app", "shared",
                      labels=("Target depth 1 -> 2", "all IDs remain reachable", "Surviving route"))
    require(bridges["rows"][0]["disconnected"] == 4 and
            [p["name"] for p in bridges["edge"]["alternate"]] == ["app", "plugin", "shared"],
            "wrong bridge ranking or surviving witness")
    separated = example("disjoint", "examples/disjoint.lock", "sink", "--mode", "packages",
                        "--limit", "1", labels=("Maximum routes sharing no intermediate packages: 3",
                                              "Minimum separating cut (3)"))
    require(separated["omitted"] == 2 and len(separated["cut"]["packages"]) == 2 and
            len(separated["cut"]["edges"]) == 1, "wrong separator with a direct link")
    check_routes(example)
    check_impact(example)
    consumers = ("impact", "examples/consumers.lock", "wire@1.0.0", "--routes", "entries")
    page = json.loads(run(*consumers, "--paths-only", "--limit", "1", "--offset", "2", "--json"))
    require(page["route_page"]["shortest_count"] == "3" and not page["truncated"]
            and [p["name"] for p in page["paths"][0]] == ["viewer", "packet", "wire"],
            "wrong final reverse path")
    run(*consumers, "--consumer", "viewer", expected=2)
    selected = json.loads(run("impact", str(output), "codec@1.0.0", "--snapshot", "before",
                              "--consumer", "app", "--json"))
    require(selected["route_page"]["shortest_count"] == "2" and len(selected["paths"]) == 2,
            "saved impact selection lost a tied route")
    explained = example("duplicates", "examples/branches.lock", "--explain", "--limit", "1",
                        "--alias-sources", labels=("tools@1.0.0 reaches versions 1.0.0, 2.0.0",))
    require(explained["omitted_paths"] == 2 and
            len(explained["explanations"][0]["overlaps"]) == 2, "incomplete duplicate analysis")
    duplicates = example("duplicates", BEFORE)["duplicates"]
    require(any(group["name"] == "codec" and set(group["versions"]) == versions
                for group in duplicates), "wrong duplicate versions for codec")
    require(example("diff", BEFORE, AFTER)["changed"] is True, "missing build changes")
    same = json.loads(run("diff", BEFORE, BEFORE, "--root", "app", "--json"))
    require(same["changed"] is False, "identical lockfiles reported as different")

    malformed = root.parent / "malformed.lock"
    malformed.write_text('[[package]]\nname = "unfinished\n', encoding="utf-8")
    run("deps", str(malformed), "--root", "app", "--json", expected=2)
    run("deps", BEFORE, "--root", "app@", "--json", expected=2)


def check_demo(run, root):
    names = {r["name"] for r in json.loads(run("demo", "--list", "--json"))["examples"]}
    require(names == {path.stem for path in (root / "examples").glob("*.lock")},
            "the packaged sample list differs from the source fixtures")
    rendered = run("demo", "--alias-sources")
    require("[why]" in rendered and "before.lock" in rendered and ".invalid" not in rendered,
            "portable demo text is incomplete or contains raw sources")
    demo = json.loads(run("demo", "--json"))["reports"]
    require(len(demo["why"]["paths"]) == 2 and demo["diff"]["counts"]["edges_added"] == 4,
            "unexpected built-in demo data")
    raw = run("demo", "--emit", "branches")
    require(raw == (root / "examples/branches.lock").read_text(encoding="utf-8"),
            "incorrect portable fixture")
    report = json.loads(run("duplicates", "-", "--root", "app", "--explain", "--json", stdin=raw))
    require(len(report["explanations"][0]["packages"]) == 3, "demo lockfile was unreadable")


def check_delta(example):
    data = example("graph-diff", BEFORE, AFTER, "--context", "1", "--alias-sources",
                   labels=("digraph lockpaths", "transitive to direct", "git+source-1"))
    require((len(data["nodes"]), len(data["edges"])) == (9, 13), "incorrect union topology")
    require([n["name"] for n in data["nodes"] if n["role_changed"]] == ["bits"],
            "missing dependency role change")
    require(".invalid" not in json.dumps(data), "raw source in aliased comparison")


def check_footprint(example):
    data = example("footprint", "examples/removal.lock", "--summary", "--target", "shared",
                   labels=("exclusive 6 | shared 3", "branch retained", "via 3 direct edges"))
    require([r["exclusive"] for r in data["branches"]] == [2, 4, 0, 0],
            "wrong exclusive dependency counts")
    require([len(path) for path in data["target"]["paths"]] == [2, 3, 4],
            "missing paths through longer branches")


def check_history(run, database):
    args = ("history", BEFORE, "examples/trial.lock", AFTER, "--root", "app", "--trace", "codec")
    require("Temporary IDs (2)" in run(*args), "temporary packages missing")
    data = json.loads(run(*args, "--json"))
    require({p["name"] for p in data["transient"]} == {"codec", "probe"}
            and [p["name"] for p in data["reintroduced"]] == ["export"],
            "wrong package presence across snapshots")
    require(len(data["traces"][0]["snapshots"]) == 3, "missing trace entries")
    view = json.loads(run(*args, "--lifetimes", "--name", "export", "--limit", "1", "--json"))
    links = view["lifetimes"]["edges"]
    require(links["total"] == 5 and links["omitted"] == 4 and
            links["rows"][0]["spans"] == [{"first": 1, "last": 1}, {"first": 3, "last": 3}],
            "wrong lifetime for a reintroduced link")
    renamed = json.loads(run("history", "examples/suite.lock", "examples/suite-next.lock",
                             "examples/suite.lock", "--root", "desktop", "--root-at", "2", "client",
                             "--events", "--name", "store", "--json", "--exit-code", expected=1))
    require(renamed["returned_to_baseline"] and renamed["events"]["total"] == 4 and
            renamed["events"]["counts"]["role_changes"] == 2,
            "wrong event history for a renamed application")
    ordering = ("history", "examples/layers.lock", "examples/layers-next.lock", "examples/layers.lock",
                "--root", "album", "--order", "--name", "export")
    movement = json.loads(run(*ordering, "--order-exit-code", "--json", expected=1))["order_history"]
    require(movement["continuous"] == movement["restored"] == "1" and movement["changed_steps"] == 2
            and movement["returned_to_baseline"] and movement["events"]["matching"] == 2
            and not movement["net"]["changed"], "incorrect continuous or restored longest chains")
    require("Continuous longest chains 1 | restored 1" in run(*ordering, "--summary"),
            "missing order history in text")
    cyclic = ("history", "examples/cycles.lock", "examples/cycles-next.lock", "examples/cycles.lock",
              "--cycles", "--name", "lab")
    view = json.loads(run(*cyclic, "--json", "--cycle-exit-code", expected=1))["cycle_history"]
    require(view["returned_to_baseline"] and view["changed_steps"] == 2
            and view["lifetimes"]["edges"]["counts"]["interrupted"] == 2
            and view["totals"]["states"]["merged"] == view["totals"]["states"]["split"] == 1,
            "wrong cycle rollback or exact link intervals")
    require("Cyclic dependencies across builds" in run(*cyclic, "--summary"),
            "missing cyclic history in text")
    roll = ("history", "examples/routes-before.lock", "examples/routes-after.lock",
            "examples/routes-before.lock", "--root", "studio", "--routes", "pixels")
    trace = json.loads(run(*roll, "--route-exit-code", "--json", expected=1))["route_history"]
    require(trace["returned_to_baseline"] and trace["continuous"] == trace["restored"] == "1"
            and trace["continuous_path"][1]["name"] == "camera"
            and trace["restored_path"][1]["name"] == "editor", "wrong route rollback")
    pins = json.loads(run("history", BEFORE, AFTER, "--root", "app", "--routes", "stamp",
                          "--route-exit-code", "--json", "--alias-sources", "--summary"))
    require(pins["changed"] and not pins["route_history"]["changed"]
            and pins["route_history"]["totals"]["target_changes"] == 1, "pin-only route status")
    run(*roll, "--target-at", "4", "pixels", expected=2)
    pooled = json.loads(run(*roll, "--consumers", "all", "--limit", "1", "--json"))["route_history"]
    group = pooled["consumers"]
    require(pooled["continuous"] == "3" and pooled["restored"] == "2"
            and group["total"] == 5 and group["changed"] == 3 and group["omitted"] == 4
            and group["rows"][0]["selected_root"], "wrong consumer route history")
    sequence = ("history", BEFORE, "examples/trial.lock", AFTER)
    compact = json.loads(run(*sequence, "--routes", "bits", "--consumers", "all", "--json",
                             "--summary", "--route-exit-code", expected=1))["route_history"]
    require(compact["consumers"]["always_reaching"] == 4 and compact["consumers"]["continuous"] == 2
            and "rows" not in compact["consumers"], "wrong continuity across whole-file consumers")
    sequence = ("history", BEFORE, "examples/trial.lock", AFTER, "--root", "app", "--table")
    packages = json.loads(run(*sequence, "packages", "--json"))["rows"]
    export_id = next(p["package_id"] for p in packages if p["name"] == "export")
    spans = json.loads(run(*sequence, "memberships", "--json"))["rows"]
    require([(r["first"], r["last"]) for r in spans if r["package_id"] == export_id]
            == [(1, 1), (3, 3)], "history export lost a gap")
    require(run(*sequence, "edges").startswith("dependent_id,dependency_id,first,last"),
            "missing interval table header")
    export = (*sequence[:-1], "--database", str(database), "--alias-sources")
    saved = json.loads(run(*export, "--exit-code", "--json", expected=1))
    require(saved["rows"] == {"snapshots": 3, "packages": 11, "memberships": 13, "edges": 17}
            and saved["sha256"] == sha256(database.read_bytes()).hexdigest(),
            "wrong SQLite history receipt")
    beta = json.loads(run("why", str(database), "codec@3.0.0-beta.1", "--build", "2", "--json"))
    require([p["name"] for p in beta["paths"][0]] == ["app", "preview", "probe", "codec"]
            and beta["build"] == 2 and beta["database_sources_aliased"], "wrong selected build")
    final = json.loads(run("export", str(database), "--build", "3", "--alias-sources", "--json"))
    require(any(r["source"] == "git+source-2" for r in final["rows"]), "changed history aliases")
    run("stats", str(database), "--build", "4", expected=2)
    compare = (str(database), "--from-history", "1", "3")
    endpoints = json.loads(run("diff", *compare, "--summary", "--exit-code", "--json", expected=1))
    require(endpoints["counts"]["removed"] == 2 and endpoints["counts"]["added"] == 1
            and endpoints["before_build"] == 1 and endpoints["after_build"] == 3,
            "nonadjacent comparison used intermediate changes")
    reverse = json.loads(run("path-diff", str(database), "--from-history", "3", "1",
                             "--target", "bits", "--kind", "lost", "--json"))
    require((reverse["lost"], reverse["gained"]) == ("1", "3"), "reverse comparison order")
    run("diff", str(database), "--from-history", "2", "2", "--exit-code")
    changes = run("export", *compare, "--changes-only")
    require("11,stamp," in changes and "git+source-2" in changes, "history IDs or alias lost")
    checked = json.loads(run("verify", str(database), "--history", "--list-builds", "--json"))
    require(checked["consistent"] and checked["rows"] == saved["rows"]
            and checked["changed_transitions"] == 2
            and [row["edges"] for row in checked["builds"]] == [9, 8, 9],
            "SQLite history consistency check or build index failed")
    run("verify", str(database), expected=2)
    replay = ("history", str(database), "--from-history")
    rollback = json.loads(run(*replay, "--build", "3", "--build", "2", "--build", "3", "--routes",
                              "probe", "--route-exit-code", "--json", expected=1))
    require(rollback["source_builds"] == [3, 2, 3] and rollback["returned_to_baseline"]
            and rollback["route_history"]["changed_steps"] == 2, "wrong saved rollback")
    restored = json.loads(run(*replay, "--table", "snapshots", "--json"))
    require(restored["rows"][2]["edges_added"] == 4, "wrong saved sequence changes")
    projected = database.with_name(database.stem + " selected.sqlite")
    derive = (*replay, "--build", "3", "--build", "2", "--build", "3", "--database", str(projected))
    receipt = json.loads(run(*derive, "--json"))
    require(receipt["lineage"][0]["sha256"] == saved["sha256"]
            and receipt["sources_aliased"] and receipt["returned_to_baseline"], "lost source history")
    index = json.loads(run("verify", str(projected), "--history", "--list-builds", "--json"))
    require(index["lineage"][0]["source_builds"] == [3, 2, 3], "wrong source positions")
    matched = json.loads(run("verify", str(projected), "--history", "--against", str(database), "--json"))
    require(matched["verified_generations"] == 1 and matched["source_checks"][0]["builds_checked"] == 3,
            "source graph check incomplete")
    run("verify", str(projected), "--history", "--against", str(projected), expected=2)
    run(*derive, expected=2)
    require(receipt["sha256"] == sha256(projected.read_bytes()).hexdigest(), "saved selection changed")
    require(saved["sha256"] == sha256(database.read_bytes()).hexdigest(), "history was modified")
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        names = db.execute("SELECT snapshot_id FROM package_history WHERE name='export' ORDER BY 1")
        require(names.fetchall() == [(1,), (3,)], "SQLite history lost a membership gap")
        count = db.execute("SELECT count(*) FROM edge_history WHERE snapshot_id=2")
        require(count.fetchone() == (8,), "SQLite history lost a link")
        details = db.execute("SELECT step, name, version, kind FROM version_changes ORDER BY 1, 2, 3")
        require(details.fetchall() == [(1, "codec", "1.0.0", "removed"),
                                       (1, "codec", "3.0.0-beta.1", "added"),
                                       (2, "codec", "3.0.0-beta.1", "removed")],
                "SQLite history version set differs from the recorded builds")
        counts = db.execute("SELECT step, COUNT(*) FROM change_events GROUP BY step ORDER BY 1")
        require(counts.fetchall() == [(1, 15), (2, 13)], "SQLite history lost a transition")
    run(*export, expected=2)
    reverted = json.loads(run("history", BEFORE, AFTER, BEFORE, "--root", "app",
                              "--summary", "--json", "--exit-code", expected=1))
    require(reverted["returned_to_baseline"] and not reverted["net"]["changed"]
            and reverted["totals"]["edges_removed"] == 8, "wrong rollback result")


def check_stats(example):
    data = example("stats", "examples/cycles.lock", "--top", "2",
                   labels=("Cyclic groups: 2", "a@1.0.0 -> c@1.0.0 -> a@1.0.0"))
    require(data["cyclic_packages"] == 4 and data["strong_components"] == 3,
            "incorrect strongly connected components")
    require(len(data["top_dependencies"]) == 2, "degree rankings ignore --top")


def check_tree(run):
    args = ("tree", "examples/detours.lock")
    text = run(*args)
    require("bulk@1.0.0 [cycle]" in text and "wire@1.0.0 [shared]" in text, "tree markers missing")
    data = json.loads(run(*args, "--depth", "0", "--json"))
    require(data["omitted_edges"] == 10 and data["omitted_packages"] == 7,
            "unexpected depth-zero tree omissions")
    reverse = run("tree", "examples/consumers.lock", "--invert", "wire@1.0.0", "--ascii")
    require("viewer@" in reverse and "collector@" in reverse and reverse.isascii(),
            "incomplete reverse ASCII tree")


def check_workspace(run):
    args = ("workspace", "examples/suite.lock", "--root", "desktop", "--root", "server",
            "--root", "worker", "--trace", "codec")
    require("D  T  D  store@0.3.0" in run(*args), "wrong direct/transitive matrix")
    data = json.loads(run(*args, "--summary", "--json"))
    require([data["counts"][k] for k in ("common", "partial", "exclusive")] == [2, 3, 4],
            "incorrect workspace overlap")
    require([len(r["packages"]) for r in data["traces"][0]["roots"]] == [2, 1, 1],
            "incorrect per-root trace paths")


def check_sources(example):
    data = example("sources", "examples/sources.lock", "--alias-sources",
                   labels=("git+source-1", "git+source-2", "Cross-source links (8)"))
    require(data["source_count"] == 5 and data["package_count"] == 7, "wrong source totals")
    require(".invalid" not in json.dumps(data), "unaliased source in structured output")
    require(sum(x["incoming_edges"] for x in data["groups"]) == 8, "wrong source links")


def check_diagrams(run):
    args = ("graph", "examples/detours.lock", "--root", "app", "--target", "sink")
    source = run(*args)
    require(source.startswith("digraph lockpaths {") and source.count(" -> ") == 10,
            "unexpected DOT graph structure")
    report = json.loads(run(*args, "--json"))
    require(len(report["nodes"]) == 8 and len(report["edges"]) == 10,
            "graph JSON and DOT disagree")
    must = {n["name"] for n in report["nodes"] if n["mandatory"]}
    require(must == {"gateway", "wire"}, "wrong mandatory packages on diagram")


def check_simulation(example):
    report = example("simulate", "examples/removal.lock", "--avoid", "plugin",
                     "--avoid-edge", "app", "shared", labels=("resolved", "disconnected", "shared@"))
    require(report["after"]["packages"] == 6 and report["after"]["edges"] == 7,
            "simulation returned incorrect totals")
    require(report["counts"]["lost"] == 4 and report["counts"]["retained"] == 2,
            "lost and retained dependencies are inconsistent")
    require(report["duplicate_changes"][0]["status"] == "resolved", "wrong duplicate transition")


def check_trace(example):
    data = example("diff", "examples/split-before.lock", "examples/split-after.lock",
                   "--summary", "--trace", "codec", "--trace", "spell", "--trace", "old-map",
                   labels=("Trace codec", "outside scope", "absent"))
    groups = {item["name"]: item for item in data["traces"]}
    require("edges_added" not in data and data["counts"]["edges_added"] == 2,
            "summary must suppress detailed edges and preserve exact counts")
    require(groups["spell"]["after"]["state"] == "outside_scope" and
            groups["old-map"]["after"]["state"] == "absent", "incorrect scoped trace states")
    link = groups["codec"]["consumer_changes"][0]
    require(link["consumer"]["name"] == "view" and
            link["before"][0]["version"] == "1.0.0" and link["after"][0]["version"] == "2.0.0",
            "incorrect version switch in trace")


def check_routes(example):
    args = ("why", "examples/detours.lock", "sink", "--mandatory")
    baseline = example(*args, labels=("On every route", "gateway@", "wire@"))
    require([p["name"] for p in baseline["mandatory"]["packages"]] == ["gateway", "wire"],
            "a longer bypass must make fast optional")
    detour = example(*args, "--avoid", "fast", "--avoid-edge", "wire", "sink",
                     labels=("Original depth: 4", "depth 6"))
    require(detour["distance"] == 6 and detour["baseline_distance"] == 4, "wrong detour depths")
    require([p["name"] for p in detour["paths"][0]] ==
            ["app", "gateway", "bulk", "adapter", "wire", "shim", "sink"],
            "wrong route after excluding a package and an edge")


def check_impact(example):
    """One local route per dependent, even when app has two shortest routes."""
    args = ("impact", BEFORE, "codec@1.0.0")
    report = example(*args, labels=("codec@1.0.0", "capture@", "export@", "app@", "3 of 3"))
    direct = packages(report["direct"])
    transitive = packages(report["transitive"])
    require(sorted(p[0] for p in direct) == ["capture", "export"], "wrong direct dependents")
    require([p[0] for p in transitive] == ["app"], "wrong transitive dependents")
    require(report["target_in_scope"] is True and report["local_count"] == 3,
            "wrong impact scope or local count")
    require(report["truncated"] is False and report["omitted"] == 0 and len(report["paths"]) == 3,
            "expected three untruncated impact paths")
    chains = [packages(path) for path in report["paths"]]
    require({chain[0] for chain in chains} == set(direct + transitive),
            "expected one impact path from each local dependent")
    for chain in chains:
        expected_length = 2 if chain[0] in direct else 3
        require(len(chain) == expected_length and chain[-2] in direct
                and chain[-1][:2] == ("codec", "1.0.0"),
                f"incorrect impact path: {chain!r}")

    limited = example(*args, "--limit", "1", labels=("codec@1.0.0", "1 of 3", "--limit"))
    require(limited["truncated"] is True and limited["omitted"] == 2
            and limited["paths"] == report["paths"][:1],
            "impact --limit 1 should return only the first path and flag truncation")
    for key in ("target_in_scope", "direct", "transitive", "local_count"):
        require(limited[key] == report[key], f"impact --limit 1 changed {key}")


def packages(items):
    require(isinstance(items, list) and items, "expected a nonempty package list")
    keys = [(p["name"], p["version"], p["source"]) for p in items]
    require(len(set(keys)) == len(keys), f"repeated package: {keys!r}")
    return keys


def install_and_check(root, wheel, app):
    """Exercise a trusted local wheel inside an isolated, disposable environment."""
    wheel = wheel.resolve()
    require(wheel.is_file() and wheel.name == f"{TOP}-py3-none-any.whl",
            f"expected a local {TOP}-py3-none-any.whl")
    env_dir = root.parent / "wheel environment"
    cwd = root.parent / "wheel check"
    cwd.mkdir()
    environment = clean_environment(root.parent)
    scripts = env_dir / ("Scripts" if os.name == "nt" else "bin")
    python = str(scripts / ("python.exe" if os.name == "nt" else "python"))
    launcher = scripts / ("lockpaths.exe" if os.name == "nt" else "lockpaths")

    def invoke(args, expected=0):
        result = subprocess.run(args, cwd=cwd, env=environment, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=90)
        require(result.returncode == expected, f"failed {args}: "
                + (result.stderr or result.stdout).decode("utf-8", errors="replace"))
        return result.stdout, result.stderr

    invoke([sys.executable, "-I", "-B", "-m", "venv", "--without-pip", str(env_dir)])
    invoke([python, "-I", "-B", "-m", "ensurepip", "--default-pip"])
    invoke([python, "-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check",
            "--no-input", "install", "--no-index", "--no-cache-dir", "--no-deps",
            "--only-binary=:all:", "--no-compile", str(wheel)])
    invoke([python, "-I", "-B", "-c",
            "from pathlib import Path; import sys, lockpaths; "
            "assert Path(lockpaths.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())"])
    require(launcher.is_file(), "installation did not create the lockpaths command")
    for status, arguments in (
        (0, ["demo", "--json", "--alias-sources"]),
        (1, ["diff", str(root / BEFORE), str(root / AFTER), "--json", "--exit-code"]),
        (2, ["deps", str(root / BEFORE), "--root", "unknown"]),
    ):
        standard = invoke([python, "-I", "-B", "-m", "lockpaths", *arguments], status)
        require(invoke([str(launcher), *arguments], status) == standard,
                f"installed command and module differ on {arguments[0]}")
        if app:
            isolated = invoke([sys.executable, "-I", "-B", "-S", str(app.resolve()), *arguments],
                              status)
            require(standard == isolated, f"wheel and zipapp differ on {arguments[0]}")
    check_cli(root, launcher=launcher)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help=f"source ZIP containing {TOP}/")
    parser.add_argument("--app", type=Path, help="also test this trusted zipapp in isolation")
    parser.add_argument("--wheel", type=Path,
                        help="install the trusted local wheel offline in a temporary venv and test it")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="lockpaths release ") as tmp:
            root = unpack(args.archive, Path(tmp).resolve())
            check_cli(root)
            if args.app:
                check_cli(root, args.app)
            if args.wheel:
                install_and_check(root, args.wheel, args.app)
    except (OSError, zipfile.BadZipFile, ValueError, KeyError, IndexError, TypeError,
            subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"release check failed: {exc}\n")
    targets = " + ".join(p.name for p in (args.archive, args.app, args.wheel) if p)
    print(f"PASS {targets} | clean extraction, help, version, "
          "all commands, JSON, text, DOT, rollback and input errors")


if __name__ == "__main__":
    main()
