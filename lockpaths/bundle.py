"""Write one deterministic, self-contained archive for a manual review."""

from __future__ import annotations

from hashlib import file_digest, sha256
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Iterable
import zipfile
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from . import __version__
from .comparison import Comparison, comparison_report, full_report
from .delta import comparison_graph, diff_dot
from .markdown import markdown
from .model import OutputError
from .sources import alias_sources
from .table_diff import ComparisonTable


def _guide(rooted: bool, alias: bool, limit: int | None) -> str:
    context = (
        "The review includes both selected roots, direct branches, duplicate overlaps, shortest routes, "
        "package removals and reachability bridges."
        if rooted else
        "The review covers both whole files. Root-specific analyses are omitted."
    )
    sources = (
        "Source labels are aliases shared by every file in this archive. "
        "Package names, versions and checksum text are preserved."
        if alias else "These reports preserve source strings from the input files."
    )
    bound = ("All review rows are included." if limit is None else
             f"The display limit is {limit} per bounded review section. "
             "The ordinary diff and both CSV tables are complete.")
    return f"""# Cargo.lock review bundle

Start with [the comparison](review.md). {context} {bound}

| File | How to use it |
| --- | --- |
| [diff.json](diff.json) | Exact identity, link, version, role and recorded checksum changes with requested traces |
| [packages.csv](packages.csv) | One row per package ID in the union of the selected graphs |
| [edges.csv](edges.csv) | Join `dependent_id` and `dependency_id` to `package_id` in the package table |
| [changes.dot](changes.dot) | Directed graph of changed IDs and links with one hop of context |
| [manifest.json](manifest.json) | Scope, options, byte lengths and SHA-256 digests for the six report files |

To revisit the original ZIP with Lockpaths, replace `review.zip` with the path to this archive.

```sh
python3 -m lockpaths verify review.zip
python3 -m lockpaths stats review.zip --snapshot before
python3 -m lockpaths diff review.zip --from-bundle --impact
python3 -m lockpaths export review.zip --from-bundle --table edges --changes-only
```

The graph uses its own node IDs. A path crossing edges from different snapshots may exist in neither build.
If Graphviz is installed locally, render the diagram with `dot -Tsvg changes.dot -o changes.svg`.

{sources} Review these fields before sharing. Import CSV columns as text to preserve their original values.

This archive contains reports derived from recorded dependencies. Target and feature choices can change which packages actually compile. Lockpaths {__version__} produced these reports offline.
"""


def _json(data: dict) -> str:
    return json.dumps(data, indent=2) + "\n"


def _write_entry(archive: ZipFile, name: str, text: str) -> dict:
    payload = text.encode("utf-8")
    info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    compression = ZIP_DEFLATED if getattr(zipfile, "zlib", None) is not None else ZIP_STORED
    archive.writestr(info, payload, compress_type=compression,
                     compresslevel=6 if compression == ZIP_DEFLATED else None)
    return {"name": name, "bytes": len(payload), "sha256": sha256(payload).hexdigest()}


def _contents(
    archive: ZipFile, delta: Comparison, *, alias: bool, trace: list[str], limit: int | None,
) -> list[dict]:
    rooted = delta.before.root is not None
    identities = delta.before.graph.dependencies.keys() | delta.after.graph.dependencies.keys()

    def display(report: dict) -> dict:
        return alias_sources(report, identities) if alias else report

    views = ["review", "impact"]
    if rooted:
        views.extend(("by_branch", "routes", "dominators", "bridges", "coexistence"))
    review = comparison_report(delta, trace=trace, limit=limit, **dict.fromkeys(views, True))
    members = [
        _write_entry(archive, "README.md", _guide(rooted, alias, limit)),
        _write_entry(archive, "review.md", markdown(display(review)) + "\n"),
    ]
    traces = review.get("traces")
    del review
    raw = full_report(delta, traces)
    data = {"schema_version": 1, "command": "diff", **display(raw)}
    members.append(_write_entry(archive, "diff.json", _json(data)))
    del data, raw, traces
    for name in ("packages", "edges"):
        with StringIO(newline="") as stream:
            ComparisonTable(delta, name, False).write_csv(stream, alias=alias)
            members.append(_write_entry(archive, name + ".csv", stream.getvalue()))
    graph = display(comparison_graph(delta, context=1))
    members.append(_write_entry(archive, "changes.dot", diff_dot(graph) + "\n"))
    sides = {"before": delta.before, "after": delta.after}
    defaults = {}
    for name, side in sides.items():
        preferred = side.root or side.graph.inferred_root()
        defaults[name] = display({"root": preferred.record() if preferred else None})["root"]
    manifest = {
        "schema_version": 1, "command": "bundle", "version": __version__,
        "sources_aliased": alias, **display(delta.summary()),
        "lock_versions": {name: side.graph.version for name, side in sides.items()},
        "default_roots": defaults,
        "views": views, "limit": limit, "trace": trace, "graph_context": 1,
        "files": members,
    }
    _write_entry(archive, "manifest.json", _json(manifest))
    return members


def bundle(
    delta: Comparison, output: Path, *, alias: bool = False,
    trace: Iterable[str] = (), limit: int | None = 20,
) -> dict:
    """Finish the ZIP in a sibling temporary file, then link it without replacing anything."""
    try:
        if os.path.lexists(output):
            raise FileExistsError
        with NamedTemporaryFile(dir=output.parent, prefix=".lockpaths-", suffix=".tmp") as tmp:
            with ZipFile(tmp, "w") as archive:
                members = _contents(archive, delta, alias=alias,
                                    trace=list(dict.fromkeys(trace)), limit=limit)
            size = tmp.tell()
            tmp.flush()
            tmp.seek(0)
            digest = file_digest(tmp, "sha256").hexdigest()
            # Atomic creation fails if another writer has claimed this path,
            # even if it is now a dangling symlink. The temporary name is private.
            os.link(tmp.name, output)
    except FileExistsError as exc:
        raise OutputError("output already exists. Choose a new --output path") from exc
    except FileNotFoundError as exc:
        raise OutputError("output directory does not exist") from exc
    except OSError as exc:
        raise OutputError(f"cannot create the review bundle: {exc.strerror or 'write failed'}") from exc
    return {
        "output": str(output), "bytes": size, "sha256": digest,
        "file_count": len(members) + 1, "changed": delta.summary()["changed"],
        "sources_aliased": alias,
    }
