# Graph export

To produce a DOT file, redirect the command's standard output. Graphviz is optional and runs separately.

```sh
python3 -m lockpaths graph examples/detours.lock --root app --target sink > route.dot
dot -Tsvg route.dot -o route.svg
python3 -m lockpaths graph examples/removal.lock --root app --avoid plugin --avoid-edge app shared > cuts.dot
dot -Tsvg cuts.dot -o cuts.svg
```

For structured graph data, append `--json`. This format supports other offline renderers without parsing DOT. The command has no external runtime dependency.

## Scope

The default graph includes every package in a single file. `--root` selects the forward closure of one package. `--target` selects a package with all its reverse dependencies within the original scope. Using both selectors intersects the two closures. A cycle can put a node within both closures even if no simple root-to-target path visits it. An out-of-scope target is an error.

Exclusions work like `simulate` and require a selected or inferred root. The graph keeps the original nodes and edges in view. It recomputes reachability and route annotations after all exclusions. If a target filter hides a cut elsewhere in the original root, that cut remains in the JSON exclusion lists.

## JSON

`root` and `target` are full identity records or null. `distance` is the shortest remaining distance when both endpoints are selected and connected. Otherwise it is null. The top-level arrays `excluded_packages` and `excluded_edges` give the exact omissions.

`nodes` contains one object per displayed package. Node IDs such as `n3` are assigned by sorting every package in the original snapshot. They are stable under input reordering and filtering. Across snapshots, compare the full package identity instead. Each node carries the following attributes.

| Field | Meaning |
| --- | --- |
| `name`, `version`, `source` | Exact identity |
| `root`, `target` | Endpoint flags |
| `state` | `active`, explicitly `excluded`, `disconnected` from the root, or `retained` after losing an incoming edge |
| `mandatory` | Intermediate package on every surviving route between the selected endpoints |
| `multiple_versions` | The original scope contains several versions of this name |
| `source_variant` | The original scope contains multiple sources for this name and version |

`edges` uses `from` and `to` node IDs. Edges point from consumer to dependency. An explicit exclusion has `state` equal to `cut`. Other unavailable edges are `disconnected`, and surviving links are `active`. The `shortest` flag identifies every edge that occurs in at least one shortest route. The `mandatory` flag means the edge lies on every route. These flags are false when there is no connected root-target pair.

With a root and target, a shortest edge from p to q satisfies `depth(p) + 1 + remaining(q) = distance`, where the two distance maps are computed in opposite directions. The mandatory analysis uses the [bypass algorithm](reports.md#why-one-witness-is-enough).

## Dependency layer diagrams

```sh
python3 -m lockpaths order examples/layers.lock --root album --diagram > layers.dot
dot -Tsvg layers.dot -o layers.svg
python3 -m lockpaths order examples/layers.lock --target parser --diagram --hide-context --json
```

The [album example](examples.md#draw-dependency-layers) shows [dependency groups](reports.md#dependency-order) in prerequisite order. An arrow points **from a dependency to its consumer**. Each double border marks a group containing a cycle. A purple link belongs to every selected chain. Teal links show the other selected choices, with fractions for small graphs. Dashed links and gray nodes give context. The selected target has a dark background.

The selection includes all longest chains in the current scope, or all longest chains passing through `--target`. Use `--hide-context` to keep only their union, including only the links the chains actually traverse. All counts cover the entire selection. To page through individual chains, use [`--chains`](reports.md#longest-chain-pages) separately. Diagram mode excludes paging, layer filters and `--summary`.

- JSON adds `diagram`, `direction`, `target`, `hide_context`, `chain_count`, `chain_length`, `nodes` and `edges` to the full-scope totals. The selection can have a shorter length than `layer_count` if the target has slack.
- Each node’s `id` is `g` followed by its `group_id`. Use the same lockfile and root to join the order report. `members` lists exact identities in canonical order. `root` and `target` indicate the corresponding groups. `layer`, `latest_layer`, `slack`, `cyclic` and `internal_edges` describe the original group.
- An edge connects `from` to `to` using node IDs. `package_links` counts distinct dependency edges crossing this boundary. It does not multiply the number of group chains.
- For both nodes and edges, `selected` means at least one qualifying chain traverses it. `every_chain` means all do. `chain_count` gives the exact number as a decimal string. DOT can abbreviate long counts and labels. For large cycles it shows up to four members, giving the target and root priority, plus the remaining count. Each node’s `variant_indices` follows canonical member order. Zero marks a unique name and version. Positive numbers distinguish source variants in the original scope, even with context hidden.
- A dependency-first pass counts eligible prefixes from qualifying leaves. Multiplying the prefix count by the number of remaining choices gives node participation. For an edge, multiply the prefix count at its starting node by the remaining choices at its destination. A shortcut may join two required groups without participating in any selected chain.

## Cycle diagrams

```sh
python3 -m lockpaths cycle examples/return.lock editor --diagram > returns.dot
dot -Tsvg returns.dot -o returns.svg
python3 -m lockpaths cycle examples/return.lock editor --diagram --via capture --json
```

The example [shows two shortest cycles](examples.md#draw-cycles-through-a-package). `--diagram` displays the anchor's original strongly connected component and every internal link. An originally acyclic package appears alone. Package IDs stay stable across first-hop selections and omissions on the same input. Dependencies elsewhere do not appear in the drawing. The JSON exclusion arrays retain even omissions outside the component.

The anchor appears once in the drawing. Internally, the analyzer [separates departure and return](reports.md#cycles-through-a-package), applies `--avoid` and `--avoid-edge`, then selects the first hop if `--via` is given. One forward and one reverse breadth-first traversal yield minimum lengths. Exact shortest path counts to and from each vertex give the number of shortest cycles crossing each link. A separate traversal finds links and packages needed even when longer returns are allowed.

- The JSON contains `diagram`, `root`, `anchor`, `via`, `distance`, `shortest_count`, `nodes`, `edges`, `excluded_packages` and `excluded_edges`. A missing return produces a null distance and zero counts. All counts are decimal strings. Large labels may be abbreviated in DOT.
- Each node and edge has `shortest_count` and `shortest` for its participation in shortest returns. A closed path counts its anchor once. `mandatory` applies to **all** eligible cycles, including longer returns, and excludes the anchor node itself. A link can appear on every shortest cycle yet be avoidable on a longer cycle. In a compact drawing the fractions give each optional link's share of the shortest cycles. Purple marks required links and intermediate packages.
- Nodes retain the full identity, `anchor`, `source_variant` and `multiple_versions`. `from_anchor` and `to_anchor` give the minimum outbound and return distances, or null when that direction is unavailable. Each is zero at the anchor. A skipped node is `excluded`. Other non-anchor nodes missing either direction are `disconnected`. The remaining nodes are `active`.
- Edge states, in precedence order, are `cut`, `excluded` for a skipped endpoint, `other_branch` for a different first hop, `disconnected` for a missing outward or return route, and `active`. `return_link` is true when the destination is the anchor. A gray link gives context. Active links can belong to a walk that revisits a package. A simple cycle through the anchor need not traverse each of them.
- `--root` selects the original scope, including the saved root of a `--snapshot`. `--diagram` includes mandatory status automatically. It cannot be combined with paging, `--branches`, `--alternatives` or `--disjoint`.

## Build comparison diagrams

```sh
python3 -m lockpaths graph-diff examples/before.lock examples/after.lock --root app --context 1 --alias-sources > changes.dot
dot -Tsvg changes.dot -o changes.svg
```

![Comparison of the two demo builds. A dashed edge to codec 1 disappears, bits becomes direct and stamp switches Git revision.](changes.svg)

The graph combines two snapshots in the same scope as `diff`. The first step selects each root and its reachable packages independently or uses both whole files. The diagram is the union of these scoped graphs. An ID removed from the selected root can still exist elsewhere in the lockfile.

By default the visible set includes added or removed IDs, both endpoints of every changed edge, shared IDs with changed checksums or direct/transitive roles, and the two roots if they differ. `--context N` extends this set by N hops in either direction through union edges. `--context all` includes all packages, even disconnected ones. An identical pair has no visible nodes at any finite context. The drawing includes all directed union edges between visible nodes. A route drawn through a mix of added and removed edges need not exist in either individual build.

In JSON, `changed`, `counts`, `before` and `after` have the same meaning as `diff --summary`, regardless of the context setting. `context` is an integer or null for `all`. `omitted_packages` and `omitted_edges` count hidden parts of the full union.

- `nodes` contain `id`, a full package identity, and a `state` of `added`, `removed` or `unchanged`. This state measures membership only. `checksum_changed` and `role_changed` are independent of it. `role_before` and `role_after` are `root`, `direct` or `transitive` for a rooted snapshot containing the package and null otherwise. `context_only` marks nodes added to the view by `--context`. `source_variant` marks multiple sources at one name and version across the union.
- `edges` have `from` and `to` node IDs and the same three possible membership states. IDs follow package order over the entire scoped union, so increasing context or swapping the inputs preserves IDs for the same union.

Solid green and dashed orange mark additions and removals. Changes of role, root or checksum are labeled on shared packages. Exact sources for same-version twins are visible unless replaced by aliases. `--exit-code` uses the same statuses as `diff`.

## Bundled examples

```sh
python3 tools/render_examples.py --out regenerated
```

The optional script calls Graphviz on the five synthetic examples, verifies their topology and writes self-contained SVG files to a fresh directory. Rendering can differ across Graphviz versions and fonts. The standard tests still check the bundled SVGs without a renderer.
