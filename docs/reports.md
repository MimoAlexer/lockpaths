# Report semantics

## Identity and resolution

Package IDs are triples of the name, the complete resolved version and the exact source string or null. The Git commit fragment and SemVer build suffix remain part of the key. Version lists use SemVer precedence with a lexical tiebreaker for build labels. Text labels show the source for Git packages or whenever sources collide. JSON always includes it.

Lockfiles can refer to a package using its name, its name and version separated by a space, or a name and version followed by a parenthesized source. A source-less version-qualified dependency prefers the unique local package when a registry crate has the same name and version. A source-qualified Git dependency may omit the precise commit if the base source, including its query, matches one package. An incorrect explicit revision fails. CLI selectors require a unique match. For a target with several matches, a selected root narrows the candidates to reachable IDs when possible.

The parser validates graph structure, ID fields and reference resolution for all packages before computing a scope. It rejects unsupported lockfile versions, duplicate full IDs, unresolved references and ambiguous dependency names. Repeated edges collapse to one edge. A legacy `replace` record supplies a forwarding edge. Unrelated metadata and unused patches are ignored. This reader is intentionally narrower than Cargo's manifest and lockfile validation.

### Recorded checksum text

An inline `checksum` on a package takes precedence. For a sourced package that lacks one, Lockpaths looks up the exact `[metadata]` key `"checksum NAME VERSION (SOURCE)"`. A Git source may omit the commit fragment only when its base including any query identifies exactly one revision for that name and version. Exact keys win. An ambiguous short key is ignored, as are stale keys and keys without a source.

The metadata marker `"<none>"` means no recorded value. Other matched values must be nonempty printable strings. All comparison views use the same field and treat it as opaque text. No file contents are checked against these values.

### Reading snapshots

All input files and standard input use UTF-8, with or without an initial byte order mark. The reader preserves original line endings for TOML parsing. LF and CRLF work. A bare carriage return that violates TOML is rejected. Names with Unicode identifier characters, including combining marks, keep their exact spelling throughout reference resolution and output. Canonically equivalent strings can therefore describe different recorded IDs.

## JSON schema version 1

The top level has `schema_version: 1` and a `command` string. All package objects include `name`, `version` and `source`. A missing scope root means the whole lockfile.

| Command | Extra fields |
| --- | --- |
| `demo` | `reports` with `deps`, `why`, `duplicates` and `diff` result bodies or, for `--list`, `examples` with `name` and `description` |
| `order` | See [dependency order](#dependency-order) for prerequisite layers, slack, cycle groups and exact longest-chain counts, plus [layer diagrams](graphs.md#dependency-layer-diagrams) |
| `stats` | See [topology statistics](#topology-statistics) for components, degree rankings and cycles |
| `roots` | `lock_version`, `package_count`, `inferred`, `local` with incoming counts in `required_by` |
| `deps` | `root`, `direct`, `transitive` with minimum `distance`, `outside_scope` count |
| `dominators` | `root`, `mode`, `dependencies`, `with_losses`, `rows`, `omitted` and optional [package](#dominator-tree) or [link](#link-removal-rankings) details |
| `cover` | [Smallest sets of direct links](#minimum-direct-link-covers) preserving every reachable package ID |
| `footprint` | See [direct dependency footprints](#direct-dependency-footprints) for branch membership and target routes |
| `tree` | See [tree reports](#tree-reports) for rows, scope and limits |
| `cycle` | `root`, `anchor`, `distance`, `returning`, `shortest_count`, `paths` and optional [branch and mandatory details](#cycles-through-a-package), [independent cycles and a cut](#independent-cycles) or a [cycle diagram](graphs.md#cycle-diagrams) |
| `why` | `root`, `target`, `distance`, `required_by`, `paths`, `truncated` |
| `disjoint` | `root`, `target`, `mode`, `distance`, `direct`, `maximum`, `paths`, `omitted` and [`cut`](#disjoint-routes) |
| `impact` | `root`, `target`, `target_in_scope`, `direct`, `transitive`, `local_count`, `paths`, `truncated` and either `omitted` or [`route_page`](#reverse-route-pages) |
| `graph` | See the [graph export guide](graphs.md) for node IDs, edge states and path annotations |
| `simulate` | See [removal simulation](#removal-simulation) for losses, surviving paths and changed depths |
| `workspace-diff` | See [workspace changes](#workspace-changes) for mappings, ID movements and edges across two builds |
| `export` | `table`, `columns` and `rows` for [one snapshot](#table-exports) or [a pair of builds](#comparison-table-exports) |
| `workspace` | See [workspace comparison](#workspace-comparison) for exact overlap, role and version differences |
| `sources` | See [source reporting](#source-reporting) for groups and cross-source edges |
| `duplicates` | `root`, `package_count`, `duplicates` and `source_variants` with optional [branch explanations](#duplicate-explanations) |
| `bundle` | A [review archive receipt](#offline-review-bundles) with `changed`, `output`, `bytes`, `file_count`, `sha256` and `sources_aliased` |
| `verify` | See [checking review archives](#checking-review-archives) or [checking a history database](#checking-a-history-database) for the consistency result and its scope |
| `graph-diff` | See [build comparison diagrams](graphs.md#build-comparison-diagrams) for scoped union nodes, edges and omitted counts |
| `chain-diff` | [Pages of lost, retained or gained longest chains](#paging-longest-chain-changes), with member and counterpart IDs |
| `path-diff` | [Lost, retained or gained shortest routes](#paging-route-changes) and optional [consumer comparisons](#consumer-route-comparisons) |
| `history` | See [history reports](#history-reports) for ordered snapshots, change counts, package timelines, [dependency order history](#dependency-order-history) and [cycle history](#cycle-history) |
| `diff` | `changed`, `before` and `after` scope statistics, `added`, `removed`, `version_changes`, `checksum_changes`, `role_changes`, `edges_added` and `edges_removed`. Optional views include [dependency order](#dependency-order-comparisons), [cycle comparisons](#cycle-comparisons), [upstream impact](#upstream-impact), [shortest routes](#shortest-route-comparisons), [package removals](#comparing-package-removals), [bridges](#bridge-comparisons) and [branch comparisons](#direct-branch-comparisons) |

Duplicate groups contain `name`, distinct `versions` and `packages`. A source variant group uses a single `version`. In each group, every package carries its immediate `required_by` list within the selected scope.

A diff reports exact node and edge changes, including changes in pinned Git revisions. Each edge has `from` and `to` package objects. A retained name with a different version set gets `before` and `after` arrays, avoiding arbitrary pairings when several versions coexist. Added and removed names appear in the package lists. Only matching package IDs are eligible for a change in [recorded checksum text](#recorded-checksum-text). Missing values are null. When roots are explicit, a shared dependency switching between direct and transitive appears in `role_changes`.

The change flag reflects the selected root ID, the package set, the edge set and recorded checksum values. File order, comments, whitespace and lock format alone have no effect. Switching a root version changes that node and its incident edges.

## Graph algorithms

An edge points from a package to its dependency. The parser builds forward and reverse adjacency lists sorted by name, SemVer and source. A breadth-first search finds minimum distance. A direct dependency wins when the same package is reachable by a longer path. A cycle cannot reclassify the root as a dependency.

For `why`, reverse breadth-first search from the target yields the remaining distance for each ancestor. An iterative depth-first walk from the root follows only edges that decrease this distance by one, in deterministic order. The walk stops after the requested limit plus one. This detects truncation even if the total path count is exponential. The target itself has a zero-edge path from itself. Immediate dependents are filtered by root reachability and can include a longer route or a cycle.

Once adjacency lists are built, reachability takes O(V + E) time and O(V) auxiliary space. Each returned path needs space proportional to its depth. A diff uses sets of nodes and edges, then sorts the reported differences for deterministic output. Inputs and JSON documents are held in memory.

## Consumer analysis

`impact` performs one reverse breadth-first search inside the selected scope and excludes the target itself, even in a cycle. `direct` contains the distance-one parents. `transitive` contains other ancestors. Within each group, entries are ordered by distance and then full ID. Every record adds its minimum `distance` and `next_hop`. The next hop is the first dependency by canonical order whose distance is one less. Following these fields reconstructs one shortest path for any consumer, including a non-local one.

`paths` expands at most `--limit` local paths (default 20). A local package has no source. Workspace membership and build activity cannot be inferred from this field. `local_count` always counts every local ancestor. `omitted` counts how many local paths are left out. `target_in_scope` distinguishes a known package outside the selected graph from a package with no consumers.

## Reverse route pages

Use `impact FILE TARGET --routes MODE` to list all tied shortest paths from each eligible starting point. Every starting package has its own minimum distance. A route runs from the consumer toward the target. The target is excluded as a starting point, including in a cycle.

| Selection | Starting points |
| --- | --- |
| `--routes local` | Consumer IDs without a source |
| `--routes entries` | Consumers with no incoming links from any ID in scope, including themselves. A closed cycle can have zero entries. |
| `--routes all` | All direct and transitive consumers |
| `--consumer SELECTOR` | One or more distinct, explicit in-scope IDs. Repeat the option for additional IDs. Use this separately from `--routes`. |

Apply `--root` or a recorded bundle selection before identifying consumers. A selected consumer outside that scope is an error. An in-scope selected ID with no path appears in `route_page.unreachable`. Intermediate packages may be outside the starting-point selection.

- Consumer order is increasing distance then exact package ID. Within each consumer, route order follows `why`. `--offset` is zero-based across the entire selection. `--limit` is 1–1,000 paths, default 20. Both `--offset` and `--paths-only` select local route mode if neither starting-point option is given.
- `route_page` gives `origins` (`local`, `entries`, `all` or `selected`), `consumer_count` for matching consumers with paths, `unreachable`, `shortest_count`, `offset`, `limit` and `next_offset`. Route counts and offsets are exact decimal strings. `next_offset` is null on or past the last page. `paths` holds the requested page, `truncated` indicates a later page and `omitted` is absent.
- `direct_count`, `transitive_count` and `local_count` always cover all consumers in scope. Each `direct` and `transitive` row adds its own `shortest_count` and first global `path_offset`, null when excluded. `--paths-only` omits these two arrays, retaining counts and the paths.
- A single reverse breadth-first traversal supplies distances. Dynamic programming sums shortest suffix counts in increasing distance order. Paging skips whole consumers and child subtrees. Counts use arbitrary precision, and traversal uses an explicit stack.

## Alternate routes and mandatory dependencies

`why --avoid PACKAGE` removes a vertex and its incident edges in memory. `--avoid-edge FROM TO` removes only the indicated edge. Each option may repeat. All exclusions must be reachable from the selected root in the original snapshot. An unknown edge or an exclusion of a route endpoint is an input error. If any exclusions are present, JSON includes `excluded_packages`, `excluded_edges` and `baseline_distance`. The regular path and parent fields describe the filtered graph.

With `--mandatory` the result includes `mandatory.packages` (intermediate IDs only) and `mandatory.edges` in path order. This field is null if the target is unreachable. The path display limit has no effect on this analysis.

### Why one witness is enough

Let P be any simple route from the root to the target. Every required vertex and edge must occur on P. An alternative segment that leaves P at index i and rejoins at j > i skips all interior vertices from i+1 to j−1 and the edges from i to j−1. Ignore the selected edge itself. Conversely, if a route avoids a candidate, consider its first visit to P strictly beyond that candidate and its previous visit to P. That segment provides a bypass. This argument also works when a route makes backward jumps.

The implementation scans P in order. For each origin it explores every new off-path vertex without crossing back onto P. A visited vertex is assigned to its earliest possible origin. Any later origin would yield a shorter covered interval with the same endpoint. One running maximum records the furthest point of reentry. Test the current vertex before processing its detours and its outgoing edge afterward. Each off-path vertex is visited at most once. The extra analysis takes O(V + E) time and O(V) memory even when the number of possible paths is exponential.

## Disjoint routes

`disjoint FILE TARGET` takes a selected or inferred root distinct from the target. It finds one largest set of simultaneous routes and one smallest collection of obstacles that disconnects the endpoints.

- `--mode edges` is the default. Each directed dependency may appear in at most one path. Routes may meet at any package. `cut.edges` lists the separating links as `from` and `to` records.
- `--mode packages` allows only the endpoints to be shared. `cut.packages` lists intermediate package IDs. When `direct` is true the single direct dependency also appears in `cut.edges`. No intermediate can block a direct link. Remove that link first to interpret the remaining package cut.

`maximum` equals `cut.size`, the combined lengths of `cut.packages` and `cut.edges`. The two counts certify each other. A smaller cut would leave at least one of the displayed or omitted independent routes intact. A larger set of independent paths would require more distinct cut items. Other maximum sets and minimum cuts can exist.

Each `paths` element is a simple root-to-target path. Display order is by length and then package order within this particular maximum set. `distance` is the shortest possible length across **all** routes. It can be shorter than every displayed path when the shortest route would block two independent alternatives. The default `--limit 20` caps displayed paths, with `omitted` giving the rest. Use `--limit all` for every witness. Counts and cut contents are always complete.

Repeat `--avoid PACKAGE` and `--avoid-edge FROM TO` to simulate exclusions before solving. JSON then includes `excluded_packages`, `excluded_edges` and the original `baseline_distance`. For an unreachable target, `distance` is null, `maximum` is zero and the path and cut lists are empty.

### How the cut is computed

Intersect the root's forward closure with the target's reverse closure. Give each edge unit capacity in edge mode. In package mode, split each intermediate into an entry and exit connected by a unit-capacity arc. Give ordinary dependencies capacity greater than the number of packages and the direct link capacity one. Iterative Dinic search reroutes earlier choices through residual arcs as needed. A real dependency in the opposite direction has its own residual pair.

The final residual search gives the reachable side of the cut. Decomposing positive flow into routes erases any circulation. Both the flow network and the unrolled witnesses fit in space linear in the scoped graph. Display limits reduce output without changing the optimization.

## Focused diffs

`counts` contains the lengths of all seven global change lists. With `diff --summary` the lists themselves are omitted. A change of selected root alone can still make `changed` true. This matters if the two roots belong to one cycle and reach exactly the same packages.

Each `--trace NAME` adds one entry to `traces`, deduplicated in argument order. Names are exact and cover all versions and sources, including an absent name. Each side supplies `packages` for visible matches, `outside_scope` for the other IDs in that snapshot, and a `state`. A visible match gives `present`. Otherwise `outside_scope` means one or more IDs exist elsewhere in the file, while `absent` means no ID with this name exists anywhere in that file.

Visible records include the package's own checksum, its `required_by` and `dependencies` lists, and its `role`, `distance` and `path`. The last three are null in whole-file comparisons. A rooted trace uses one breadth-first predecessor map per snapshot and expands a deterministic shortest path, counting the root itself as distance zero. The `consumer_changes` array contains each exact parent ID for which the selected child set changed and the corresponding `before` and `after` arrays. A parent that changed its own version or source appears as two distinct IDs.

All traces describe the same scope as the comparison. A link can leave a root's scope while it remains in the underlying file. The full-scope change flag is independent of the particular names traced.

## Dominator tree

A package dominates another when every route from the chosen root to the second package visits the first. Every reachable non-root package has one closest strict dominator. These parent links form a tree, even in the presence of circular dependencies.

`dominators` considers each reachable dependency individually. `dependencies` excludes the root. `with_losses` counts packages whose removal would make at least one **other** dependency unreachable. `rows` contains `package`, `immediate_dominator`, the shortest `distance` from the root and `disconnected`, the number of strict descendants in the dominator tree. The removed package is excluded from this count. The immediate dominator can be the root and need not have a direct edge to the package.

Rows sort by decreasing `disconnected`, then by package order. `--limit` defaults to 20 rows. `--limit all` includes every dependency, even those with zero losses. `omitted` counts rows outside the display. `--target` requires a reachable non-root ID. Its full `target` object remains present even when the selected package falls outside the ranking limit.

- `package` identifies the selected dependency.
- `ancestors` lists every strict dominator in order from the root to the immediate dominator. Consecutive entries can have other packages between them in the graph.
- `disconnected` lists the exact IDs that lose reachability if the selected ID is omitted, sorted by package order.

The implementation uses iterative Lengauer–Tarjan with simple linking and path compression. A depth-first traversal numbers reachable IDs and excludes outside predecessors. The reverse pass computes semidominators, then a forward correction pass determines tree parents. Subtree sizes accumulate in reverse traversal order. All ranking counts use a single tree and linear working storage. For joint removals, recompute reachability using [simulation](#removal-simulation) because counts can overlap and alternative paths can disappear together.

## Link removal rankings

`dominators --edges` ranks every directed dependency with a reachable consumer. `mode` switches from `packages` to `edges`. The `edges` count includes self-loops and links back to the root. `with_losses` is the number of links whose individual omission disconnects any IDs. Each `rows` entry has `from`, `to` and `disconnected`. Losing a link can disconnect its destination and all packages dominated by that destination. The count includes the destination. Tie order uses the source package ID, then the destination ID.

Select `--edge FROM TO` to enable this view and see the full `edge` detail. The link must be present in the selected scope. The package-focused `--target` option cannot be combined with this view. The focused result includes `from`, `to`, the destination's `before_distance` and `after_distance`, and the sorted `disconnected` IDs. If the destination survives, `alternate` gives one shortest route after the omission, including both endpoints of that route. Otherwise `after_distance` and `alternate` are null.

To enter a dependency for the first time, a path must arrive from a reachable consumer outside the dependency's dominator subtree. If there is exactly one such incoming link, removing it disconnects the entire subtree. If there are several, a path to any other outside consumer avoids the destination and supplies an alternate entrance. Links inside the subtree, including self-loops, cannot supply the first visit. Preorder intervals test containment in constant time. A single pass over the incoming links suffices after constructing the tree, and at most one link per dependency can disconnect anything. Only a focused surviving link needs another traversal to find an example route.

## Removal simulation

`simulate` evaluates all `--avoid` and `--avoid-edge` choices together. Each selector is resolved against the original rooted graph. An empty scenario, removing the root, naming an out-of-scope package or cutting a nonexistent edge is an input error. Repeated entries collapse. A cut edge incident to an explicitly excluded node is also listed in `redundant_edges`.

Two breadth-first traversals determine minimum distances from the chosen root before and after the exclusions. The report counts a disconnected cycle as lost, even though its members still refer to each other. The `before` and `after` statistics include the root in `packages`. Direct and transitive dependency counts exclude the root. `edges` counts all reachable directed links, including back edges in cycles. `duplicate_names` counts names with at least two distinct versions.

- `lost` includes every formerly reachable ID that left the graph. Each reason is `excluded` or `disconnected`.
- `retained` lists non-root packages that lost at least one original in-scope parent but remain reachable. `lost_parents` gives the exact IDs. The order is increasing new depth and then package ID. `paths` contains one shortest surviving path per retained package, up to `--limit`. `truncated` and `omitted` apply to this list alone.
- `depth_changes` covers every surviving ID whose minimum distance increased. This includes descendants that kept all immediate parents.
- `duplicate_changes` records distinct version sets. A group is `reduced` if several versions still exist, `resolved` if one remains and `removed` if none remain. Two sources with the same version count once.
- `--summary` keeps the root, both sets of statistics, specified exclusions, redundant edges and `counts`. It omits individual outcome lists and paths.

This query models missing vertices and edges in a fixed graph. It does not resolve a new Cargo.lock or determine whether a build would succeed.

## Source reporting

`sources` groups by the entire recorded source string. Every query string and pinned Git commit stays part of that identity. The null source is grouped as local or unspecified. The lockfile alone cannot tell which local paths are workspace members. `kind_counts` counts packages by the literal prefixes `registry+`, `sparse+` and `git+`, plus `local` and `other`. No URL is opened or normalized.

`source_count` counts distinct identifiers. `package_count` includes the selected root. With `--root`, each source group counts direct and transitive dependencies without the root. Otherwise these two fields are null. Every edge has one consumer and one dependency. If they have the same source the edge contributes to `internal_edges` once. Otherwise it contributes to one group's `outgoing_edges`, another's `incoming_edges`, and one ordered pair in `links`. The sum of incoming counts and the sum of outgoing counts each equal `cross_source_edges`.

`split_names` contains names with two or more different sources even if they have the same version. Several versions from one source do not qualify. `--summary` omits per-package lists while keeping source counts, links and split-name totals.

### Source aliases

With `--alias-sources`, Lockpaths sorts the union of exact source strings across all supplied files, before filtering by scope. Each distinct nonlocal source gets a one-based number within its kind. These labels replace source fields only after matching and graph analysis. JSON includes `sources_aliased: true`, and null remains null. DOT tooltips and labels follow the same mapping. The command emits no reverse lookup table.

The mapping belongs to one invocation. Treat labels as display values. Adding or removing another source may renumber them. Input diagnostics are shortened in alias mode. This option does not anonymize package names, checksums, versions, filenames, shell history or argument parsing errors. Review the output before sharing.

## Table exports

`export FILE` defaults to `--table packages` and `--csv`. Use `--table edges` for directed links. The CSV uses UTF-8 without a byte order mark, comma separators, double-quote escaping and CRLF record endings. Header names are fixed even when there are no records. Empty optional fields represent null. Values are exported literally, so choose text columns when importing arbitrary strings into a spreadsheet. The graph and selector are validated before the header is written. CSV rows are generated incrementally.

`--json` returns the same rows as structured objects. `columns` lists keys in CSV order. Numeric IDs, distances and counts are integers, missing fields are null and versions are strings. `root` is a package object and `root_id` is its numeric ID, or both are null for a whole-file report.

`package_id` is one-based within **one snapshot**, ordered by name, resolved version and source as in the other reports. It is assigned before filtering or aliasing. Changing the root or the order of package tables in the same graph preserves identifiers. Adding a new ID in another build can renumber existing IDs.

| Package columns | Meaning |
| --- | --- |
| `package_id`, `name`, `version` | Join key and exact name and version. |
| `source_kind`, `source`, `checksum` | Origin kind, recorded origin or alias, and recorded checksum text. Local packages have a blank source. |
| `role`, `distance` | Whole-file rows use `unscoped` and null distance. With `--root`, distance is the minimum edge count and role is `root`, `direct` or `transitive`. |
| `required_by_count`, `dependency_count` | Distinct incoming and outgoing neighbors in the selected scope. A self-loop contributes once to each. |
| `version_count`, `source_count` | Number of distinct visible versions for the name, and distinct origins for that name and version. Source-less IDs are included. |

The edges table contains only `dependent_id` and `dependency_id`. Join both columns to `package_id` in the packages table. Each directed edge occurs once, sorted by its parent ID then its child ID. A selected root includes all reachable nodes and all edges among them, including cycles.

## Comparison table exports

`export BEFORE --compare AFTER` assigns numeric IDs to the full union of both snapshots in package order, then filters to the union of the selected scopes. Reversing the pair does not renumber the IDs. Use the same pair for both tables. ID assignments from separate single-file exports can differ. As with `diff`, use `--root` on both sides or `--root OLD --after-root NEW` to compare different root selectors.

The package table keeps `package_id`, `name`, `version`, `source_kind` and `source`. Its `state` is `added` or `removed` for a package visible on only one side. A retained package is `changed` if the recorded checksum, role, minimum distance, incoming edges or outgoing edges differ. Otherwise it is `unchanged`. This compares direct links and listed properties. For consumers farther upstream, see [impact](#upstream-impact).

| Extra columns | Meaning |
| --- | --- |
| `before_state` and `after_state` | `present` in the selected scope, `outside_scope` elsewhere in the file, or `absent` from that snapshot. |
| `before_role` and `after_role` | `root`, `direct`, `transitive` or `unscoped`. Empty for IDs outside the selection. |
| `before_distance` and `after_distance` | Minimum depth when a root is selected and the ID is in scope. |
| `before_checksum` and `after_checksum` | Exact recorded text where present and in scope. |
| `dependencies_added` and `dependencies_removed` | Counts of changed outgoing edges. |
| `dependents_added` and `dependents_removed` | Counts of changed incoming edges. |

The edge table contains `dependent_id`, `dependency_id` and `state` (`added`, `removed` or `unchanged`). `--changes-only` omits unchanged rows from either table. Both endpoints of a changed edge still appear in the filtered package table. A checksum edit can yield a changed package with no changed edges.

`--json` includes `changes_only`, both scopes under `before` and `after` with `root_id`, and the normal `diff` totals and `changed` flag. `--exit-code` returns 1 for a difference in the selected graphs even when the requested table has no changed rows. Use the comparison flags only with a second snapshot.

## Workspace changes

`workspace-diff BEFORE AFTER` compares at least two explicit selections in CLI order. `--root X` resolves X independently on each side. `--pair X Y` associates different selectors. `--removed-root X` selects X only in the first snapshot and `--added-root Y` selects Y only in the second. These last two options describe the requested scope even if a similarly named package exists in the opposite file. A package ID may occupy only one selection per side. Unknown or ambiguous selectors are errors.

Each `roots` entry has `before` and `after` with `root`, `direct`, `transitive` and `edges`, or null on a missing side. A package never counts as its own dependency, even in a cycle. A selected root may still be another application's dependency. Edges use exact endpoints, including self-loops and the selected application itself.

Per-root `counts` include dependency IDs `added` and `removed`, retained dependency `role_changes`, exact `edges_added` and `edges_removed`, and `checksum_changes` for retained IDs including the root. A different root ID or any nonzero count sets that row's `changed` flag. A single changed row sets top-level `changed` and produces status 1 with `--exit-code`. Edits outside every selection are ignored.

Top-level `counts.before` and `counts.after` count distinct dependency IDs, so shared packages count once per snapshot. `roots_changed` counts changed selections. Classify each ID in the combined dependency set by the first applicable row.

| State | Rule |
| --- | --- |
| `added`, `removed` | Used as a dependency by selected applications on one side only. |
| `moved` | Used on both sides, with no application index in common. |
| `coverage_changed` | Gains or loses a consuming application while retaining at least one. |
| `role_changed` | The same applications use this ID, with a direct or transitive switch. |
| `checksum_only` | Only the recorded checksum differs for this ID. |
| `unchanged` | Same applications, roles and checksum. Its outgoing edges may still differ. |

`dependencies_changed` counts the first six states. `dependencies.rows` supplies `package`, `state`, `checksum_changed` and both sets of `direct_in` and `transitive_in` indexes. A role switch can coincide with changed coverage. In that case the global count uses `coverage_changed` and the individual application still records its switch. A checksum edit can likewise coincide with any move between nonempty groups.

`edges_changed` counts exact links whose set of consuming applications differs. Each `edges.rows` entry records `from`, `to` and the `before` and `after` index lists. A link can remain in the file while changing these lists. Both detail sections are in package order, with `total` and `omitted` counts and independent `--limit` budgets (default 20, `all` for every row). `--summary` omits both sections. All counts and requested traces remain.

`--trace NAME` adds a `traces` entry. Each element of its ordered `roots` list has arrays of matching package records or null for an unselected side. An empty array means there was a root but no matching route. Each record contains `role`, `distance` and one shortest `path`.

`workspace-diff --markdown` prints the selected roots and per-application counts, a separate table of changed applications, and optional membership, link and trace tables. The application numbers follow the same zero-based order used in JSON. Each trace distinguishes a missing selection from an unmatched name. The output supports `--limit` or `--summary`, `--alias-sources` and `--exit-code`. It cannot be combined with `--json`.

The implementation propagates root membership bits through strongly connected components in each graph. A link inherits its parent's application mask. Per-root totals group identical masks before expanding their bits. Only traces require a separate breadth-first traversal per selected root.

## Workspace comparison

Select at least two distinct packages with repeated `--root`. Identical IDs are deduplicated in first-seen order. A root's dependencies include all reachable package IDs except itself. When a selected root depends on another selected root, that second package is still a dependency of the first. No manifest or workspace metadata is consulted.

`roots` records each selected package, its direct and transitive counts and its count of exclusive dependencies. `dependencies` has one entry for each package ID reached by at least one other package's selected traversal. Each row includes `package`, `sharing` and two lists of zero-based root indices, `direct_in` and `transitive_in`.

- `exclusive` means used by exactly one selected root.
- `partial` means used by at least two but fewer than all roots.
- `common` means used by every selected root.
- `mixed_roles` counts dependencies that are direct for some roots and transitive for others.
- `outside` lists packages unreachable from any selected root. The roots themselves are in scope.
- `variant_names` lists names with at least two different nonempty sets of exact package IDs across roots. One root using two versions by itself does not create a cross-root difference. Using the same version from different sources does.

`--summary` keeps per-root totals, aggregate counts, names with variant sets and requested traces. Repeated `--trace NAME` values expand one canonical shortest path per matching package and root. A name matching the selected root itself has a depth-zero trace with role `root`. It remains excluded from its own dependency counts.

The query runs a breadth-first traversal per root. It tracks per-ID ownership and direct use as variable-length bit masks. Only the traces expand actual paths. The text display uses a matrix for up to ten roots and lists relevant indices for wider selections.

## Tree reports

The `direction` is `forward` for a normal dependency tree or `reverse` with `--invert TARGET`. `start` is the first displayed package. In reverse mode, an optional `root` restricts eligible consumers to the original forward closure of the selected root. Each reverse tree edge leads from a dependency to a consumer.

A breadth-first traversal chooses a canonical parent for every reachable ID, with ties broken by the sorted adjacency lists. An iterative depth-first traversal then visits each selected edge once. Only the chosen parent expands a package. This guarantees one expansion at its minimum depth even if a longer branch is displayed first. `cycle` marks an edge back to an ancestor on the current display branch. Other nonexpanding references are `shared`. Cycle markers alone are not a complete inventory of strongly connected components.

Each item of `rows` contains `package`, its display `parent` (null on the first row), `depth`, `kind`, `last` and `hidden_children`. The first row has kind `root` even in a reverse tree. An expanded non-root row has kind `package`. The `last` flag refers to the final sibling in the untruncated ordering. `hidden_children` counts immediate links suppressed by the depth limit on an expandable row.

The `--depth` cap starts at zero. `--limit` counts rows including the first. Both accept `all`. `package_count` and `edge_count` describe the complete reachable graph. `omitted_packages` counts IDs with no visible occurrence. `omitted_edges` counts all unprinted links, including those below hidden subtrees. `truncated` is true whenever an edge was omitted. Full depth-first text can require substantial indentation on a long chain. The JSON rows avoid graphical padding.

## Topology statistics

`stats` operates on the whole lockfile or the forward closure of `--root`. Counts use distinct IDs and directed edges. The selected root is part of the scope. A scoped incoming degree ignores consumers outside the scope. `entry_count` counts IDs with no incoming edges, and `leaf_count` counts those with no outgoing edges. An isolated package qualifies for both counts.

Ignoring edge directions produces `weak_components` connected groups. `strong_components` counts groups whose members can all reach one another following the directions. A strongly connected group is cyclic if it contains more than one ID or a self-loop. `cycle_count` counts cyclic groups, not individual routes through them. `cyclic_packages` counts their distinct members.

`cycles` gives the full sorted member set for each cyclic group. It also reports internal, incoming and outgoing edge counts. The `witness` array begins and ends at the group's first canonical member. Reverse breadth-first search finds a shortest cycle through that anchor. It need not visit every group member. The component search uses two nonrecursive depth-first passes.

`top_dependencies` ranks packages by incoming edges. `top_consumers` ranks them by outgoing edges. Each list excludes zero counts and breaks ties by canonical package order. `--top N` controls the number shown in each list from 1 to 1,000, default 5.

With `--root`, `depths` counts IDs at each minimum distance, starting with one root at depth zero. `farthest_path` is a deterministic shortest route to an ID with maximum minimum distance. Both fields are null in whole-file mode.

## Dependency order

`order FILE` examines the complete graph or the dependencies reachable from `--root`. It contracts each strongly connected component into one group and collapses repeated links between the same two groups. A component with several members or a self-loop is cyclic. Its members have no individual dependency-first order. Each group occupies a single conceptual layer. These graph layers cannot predict actual Cargo compilation order, concurrency or duration.

- IDs start at 1 in order of the first canonical package in each group. The `groups` list is ordered by earliest layer and then group ID. Within each row, `dependencies` and `consumers` refer to other group IDs in this scope. `internal_edges` counts links within the group. `members` lists exact package identities.
- A group with no other prerequisites has `layer` 1. Otherwise, the earliest layer is one greater than the largest layer of a dependency. Let `H` be the largest layer and `U` the longest number of links from the group toward any consumer. Then `latest_layer` is `H − U`, and `slack` is latest minus earliest. `peak_width` counts groups in the widest earliest layer.
- `longest_count` counts distinct chains containing `H` groups. Counts are decimal strings. They distinguish group sequences, so several package links between two groups contribute one choice. `longest_chain` gives one example in dependency-first order, with the consumer last. This follows `order --diagram` arrows. The ordinary `graph` command draws arrows in the opposite direction.
- A `critical` group has zero slack. Its `longest_through` count is the number of longest prefixes ending there multiplied by the number of longest suffixes beginning there. All other groups have a count of zero. A `mandatory` group lies on every global longest chain.
- `--target SELECTOR` adds `focus` with the selected package and group. `max_length` and `max_count` describe the longest chains constrained to include that group. A group with positive slack has a shorter best chain. `chain` gives one example, with ties resolved by group ID at each step from the target.
- `--critical` and `--layer N` restrict the group list while retaining full-scope totals. `--summary` omits group lists, member lists, adjacency lists and examples. It works with `--target` alone. Saved [ZIP snapshots](#saved-graph-queries) and [SQLite builds](#numbered-build-queries) use their stored roots when available.

The two component passes and both longest-path passes use iterative traversal. Work is linear in vertices and links before deterministic sorting and large-integer arithmetic. Computing the totals requires no enumeration of all chains.

The layer and critical filters affect the displayed group list. A selected target, its chain, the global example and adjacency arrays still describe the full scope. Refer to the unfiltered report with the same root for the complete ID dictionary.

### Longest chain pages

`order FILE --chains` returns the longest group sequences in dependency-first order, sorted lexicographically by numeric group ID. With `--target SELECTOR`, it selects the longest sequences containing that package’s group. A target with slack can produce shorter chains than the global maximum. The ordinary `focus.chain` witness breaks ties locally from the target, so the first page may start with a different valid witness.

- `chain_length` counts groups. `chain_count` is the exact number of qualifying sequences as a decimal string. `longest_count` and `layer_count` always describe the full scope.
- `chains` contains arrays of group IDs. `chain_groups` lists exactly the IDs on this page, in numeric order, with each group’s `members`, `cyclic` flag and earliest `layer`. Remaining group lists and individual examples are omitted.
- `--limit N` selects 1 to 1,000 rows, default 10. `--offset N` skips N rows, default 0. `offset` and `next_offset` are decimal strings. A null `next_offset` marks the end. Offsets at or beyond the count give an empty page. Paging cannot be combined with `--layer`, `--critical` or `--summary`.

For a global page, the first choice is a leaf whose longest path to a consumer spans all layers. Each later choice shortens the remaining distance by one. For a target, a separate backwards pass propagates the number of qualifying suffixes from the target to its dependencies along longest prefixes only. The two parts meet at the target. At each fork a binary search in cumulative path counts skips whole blocks without enumerating the earlier chains. The count arithmetic and offsets use arbitrary precision.

## Dependency order comparisons

`diff BEFORE AFTER --order` compares [dependency-first groups](#dependency-order) and their longest chains. Select whole files, a pair of roots via `--root` and optionally `--after-root`, or [saved comparisons](#saved-comparisons). Output is available in terminal text, JSON and Markdown.

- `order.before` and `order.after` have the same totals as `order FILE --summary`. The main comparison’s identity, version and link counts remain exact.
- Groups match when their full member sets match. A change to internal links alone can preserve membership. When both roots are selected and neither occurs in the other scope, `roots_aligned` is true and matching treats them as one position. Every row still shows the actual IDs. Otherwise all matches require exact package IDs. Group numbers belong to individual builds.
- `lost`, `retained` and `gained` are exact decimal strings for the difference, intersection and reverse difference of the **global longest chain sets**. Each chain is a sequence of complete groups. Different layer counts imply no common chain. `chains_changed` is true if any chain was lost or gained, even with identical layer totals and positions.
- `states` counts packages, including the aligned roots as one pair. `added` and `removed` entries exist on just one side. `earlier` and `later` compare earliest layers. `adjusted` covers a change in group membership, cyclic status, slack, number of global longest chains through the package or presence on every such chain, at the same earliest layer. All other matched positions are `unchanged`.
- `changes.rows` lists changed positions in canonical package order, using the earlier ID when available. Each row has `state`, `fields` and the `before` and `after` positions. A missing side is null. Each present side includes `package`, `group_id`, `member_count`, `cyclic`, `layer`, `latest_layer`, `slack`, `critical`, `mandatory` and `longest_through`. See `order FILE --target SELECTOR` for full group members.
- `--trace NAME` adds `traced.rows` for every matching position, even unchanged ones. It includes `lost`, `retained` and `gained` for the global longest chains containing that package. A package with positive slack is on none of those chains. Use `order --target SELECTOR --chains` to find its own best chains. Ordinary package traces remain available at the top level.
- `--limit N` caps `changes` and `traced` separately, default 20. `all` removes the cap. Each section gives `total` and `omitted`. Counts and exit statuses use the entire selection.
- `--order-exit-code` returns 1 when `order.changed` is true, for any changed package position or any lost or gained global longest chain. `--exit-code` follows top-level `changed`, including checksum edits and shortcuts. Choose one. Input errors still return 2.

The comparison retains zero-slack groups at equal positions and their shared links that advance exactly one layer. A full-height path through this intersection is a longest chain of both graphs. Forward and reverse passes count common chains and their participation in each group without enumerating sequences. Work is linear in graph size before package ordering and large-integer arithmetic.

## Paging longest chain changes

`chain-diff BEFORE AFTER` compares the global longest chain sets using the [order comparison rules](#dependency-order-comparisons). Use `--root` and optionally `--after-root` to select applications, or compare whole files. `--from-bundle` reads a saved pair. `--from-history A B` reads numbered builds from a SQLite file. Text, `--json` and `--markdown` are available.

- `before` and `after` summarize the scopes. `roots_aligned` follows the ordinary order comparison. `lost`, `retained` and `gained` are exact decimal strings. `changed` is true when either difference is nonempty. `--exit-code` returns 1 for such a change, regardless of which page is displayed. A change to a group outside the longest chains can leave this status at 0.
- `--kind lost` (default) and `--kind retained` use `side` equal to `before`. `--kind gained` uses `after`. `chain_length` is the full height of that side. `chains` uses dependency-first group IDs from that side, in [numeric lexicographic order](#longest-chain-pages). `chain_count` is the exact count in the requested set.
- `chain_groups` lists just the groups on the page. Each has its side’s `group_id`, `layer`, `members` and `cyclic` status plus `other_group_id` for a matching group in the other scope, or null. An existing group can participate in a lost chain even when every other group in the sequence also still exists.
- `--offset N` is zero-based, default 0. `--limit N` accepts 1 to 1,000, default 10. Use the decimal string `next_offset` to continue, stopping at null. A page past the end is empty and retains the same totals.

The pager remembers whether the current prefix still exists in both longest-chain graphs. While it does, the number of retained continuations at a branch is the shared suffix count. Subtract that from the branch’s full suffix count for an exclusive page. After a mismatch every continuation is exclusive. This lets the pager skip whole subtrees at any offset and handle paths that later rejoin.

### Longest chain explanations

Add `--explain` to test each chain against **all** groups and links in the opposite scope. Each entry of `explanations` corresponds to the same position of `chains`. Checks run only for the page being displayed and leave counts and exit codes unchanged.

| `state` | Evidence |
| --- | --- |
| `groups_changed` | At least one group has no full membership match. `unmatched_groups` lists page-side IDs in chain order. |
| `links_changed` | Every group matches, but at least one adjacent link is absent. |
| `shorter` | The sequence is intact. `length_gap` is how many more groups the opposite maximum has. |
| `retained` | The sequence is longest in both scopes. `length_gap` is zero. |

`missing_links` includes every absent dependency-to-consumer link where both endpoints have matches, even for `groups_changed`. Each entry has `from` and `to` on the displayed side and `other_from` and `other_to` in the opposite scope. A missing group or link gives a null `length_gap`.

For each unmatched `chain_groups` entry, `missing_members` lists member IDs absent from the opposite scope. `other_group_ids` lists the distinct locations of surviving members in numeric order. A group can split or merge without losing a single package. A selected, aligned root uses its counterpart when testing membership.

## Cycles through a package

`cycle FILE PACKAGE` finds simple directed cycles that begin and end at an exact package ID. The only repeated vertex is the anchor, at the end. A self-loop is a one-link cycle. An ordinary route in `why` from a root to itself has length zero. The optional `--root` restricts the anchor selection to that application's reachable graph. A saved `--snapshot` uses the recorded scope by default.

- `anchor` is the selected package. `distance` is the shortest positive return length, or null if there is no cycle. `shortest_count` is an exact decimal string. `returning` lists possible final predecessors after exclusions and first-hop selection. It includes the anchor itself for a self-loop.
- `paths` contains at most `--limit` closed paths (default 10, maximum 1,000). `--offset` and `next_offset` follow [shortest path paging](#indexed-shortest-paths). A page beyond the end is empty. `--alternatives` also includes [longer simple paths](#longer-route-search) ordered by length and canonical package order. Optional `--max-extra-hops` bounds that search relative to the shortest selected cycle. `--offset` applies only to shortest pages.
- `--branches` counts shortest returns for each outgoing link with a return path, including a self-loop. `--via ID` selects just one first hop. `unrestricted_distance` and the branch table describe the graph after exclusions and before this first-hop restriction.
- `--avoid ID` and `--avoid-edge FROM TO` omit packages and links from the anchor's reachable graph. The anchor itself must remain. `baseline_distance` is the shortest original cycle length before the omissions and any `--via` restriction. Nothing is written back to the lockfile.
- `--mandatory` reports intermediate packages and directed links on every eligible cycle, taking account of the exclusions and any branch selection. Longer cycles participate even when the display is limited to the shortest, to a single page or to a hop bound. A null result means no cycle exists. Empty lists mean there is a cycle but no common intermediate package or link.

The search splits the anchor into departure and return vertices internally. Outgoing links leave the departure and incoming links end at the return. The two vertices preserve the same original ID in every report. This turns each simple cycle into one simple path, allowing the same counting, paging and mandatory-link algorithms as `why`.

For a full component view with per-link shortest counts, use [`--diagram`](graphs.md#cycle-diagrams). It accepts the same root, first-hop and omission selectors.

## Independent cycles

`cycle FILE PACKAGE --disjoint edges` finds a maximum set of cycles through the anchor with no shared directed links. `--disjoint packages` allows shared endpoints only at the anchor. Each mode reports a matching minimum cut while preserving the anchor. An input `--avoid` or `--avoid-edge` is applied before solving, so the new cut is additional to those omissions. Reapply the returned packages and links to a `cycle` query to test the result.

- The departure and return vertices use the [same split](#cycles-through-a-package) as cycle pagination. A [disjoint route computation](#disjoint-routes) gives `maximum`, `paths`, `omitted` and a complete `cut`. The size of the cut equals `maximum`. Any smaller cut would leave at least one independent cycle intact. Several optimal cuts can exist. This is a result for cycles through the selected package only.
- `self_loop` is true if the selected graph still has a link from the anchor to itself. A self-loop has no intermediate package, so in package mode `cut.edges` contains that one link if present. All other cut items are package IDs in `cut.packages`. In edge mode every cut item is a directed link.
- `distance` is the shortest surviving cycle length or null. A maximum collection of disjoint cycles need not include an individually shortest cycle. `--limit` (default 10, or `all`) caps displayed paths only. This mode accepts `--root`, `--snapshot`, `--alias-sources` and exclusions. Paging, branch selection, alternatives and mandatory analysis use the ordinary cycle query.

## Cycle comparisons

`diff BEFORE AFTER --cycles` compares links on directed cycles in each selected graph. It accepts whole files, an explicit root pair or a [saved comparison](#saved-comparisons). Each group is a strongly connected component with multiple members or a single member with a self-loop. A group can contain many cycles. Every internal link lies on at least one directed cycle.

The `cycles` object contains these fields.

- `before` and `after` count cyclic groups, their distinct package IDs and their internal directed edges. `packages` and `edges` count gained, lost and retained identities. Comparing sets detects swaps even when all counts stay the same.
- `edges.gained` equals `added` plus `became_cyclic`. The former counts new links in the selected scope and the latter counts links present on both sides that gained a return route. Likewise, `lost` equals `removed` plus `ceased_cyclic`. The per-row `existing` flag identifies a surviving link. When `parent_in_both` is false, the edge's dependent occurs in only one scope. A rooted comparison cannot conclude from that alone whether the link changed in the entire lockfile.
- `states` counts changes by type. Two groups are connected across builds when they share a package ID. All groups connected through those overlaps form a single transition. Disjoint old and new IDs produce a dissolution and a formation, even if their names coincide. Two membership indexes avoid comparing every old group with every new group.
- `changes.total` counts changed transitions. `--trace NAME` selects transitions containing that name on either side. `matching` counts matches before `--limit` (default 20, or `all`) and `omitted` counts undisplayed matches. Each row includes every member, a shortest cycle through the first member of each group, and the package and link differences. `focus` gives a shortest closed walk through each matching ID, including unchanged groups. Acyclic IDs have `group_size` zero and a null witness. The limit applies separately to each side of this additional list.
- `--cycle-exit-code` returns 1 for a change to **any** cyclic link in scope, independent of trace names and row limits. `--exit-code` follows the ordinary comparison, including noncyclic links and checksum edits. Choose one. Top-level `changed` always describes the ordinary comparison. `cycles.changed` is the narrower result.

| Old groups | New groups | State |
| --- | --- | --- |
| None | One | `formed` |
| One | None | `dissolved` |
| One | Several | `split` |
| Several | One | `merged` |
| Several | Several | `regrouped` |
| One | One | `expanded` or `contracted` for a strict superset or subset of IDs, `exchanged` for gains and losses together |
| One | One | `rewired` for identical membership but different internal links, `unchanged` when both sets match |

Alignment uses exact IDs except for selected roots. If both selected root IDs are absent from the opposite scope, `roots_aligned` is true and the two roots share one comparison position, including any self-loops. If either root occurs on the opposite side, both keep their exact identities. Reports always show the original IDs of their own snapshot. Link direction, package source and version all participate in matching. No policy or validity judgment follows from a reported cycle.

## History reports

Supply two or more snapshots in the order you want to compare them. Lockpaths uses the argument order and ignores modification times. Each object in `snapshots` includes its one-based `index`, file basename, selected `root` or null, and counts for `packages`, `edges` and `duplicate_names` (names spanning several versions). Use `--root` to select a common application. Repeat `--root-at INDEX SELECTOR` for individual exceptions. The one-based override applies to exactly one snapshot. Without a default, supply an override for every index or none for a whole-file history. Duplicate or out-of-range indexes are errors. Each selector resolves against its own input. A rename changes the recorded root ID and the links attached to it.

Each `transitions` entry reports `from`, `to`, `changed` and the seven `counts` from a summary diff. `totals` adds each count across adjacent steps. The same package can be counted repeatedly. `net` compares the first and last snapshots directly. `changed` is true when any adjacent pair changed. `returned_to_baseline` is true only when an intermediate change occurred and `net.changed` is false.

A `transient` ID is present at least once but absent at both endpoints. A `reintroduced` ID occurs in two or more stretches separated by at least one missing snapshot. These sets can overlap. Both use exact in-scope package IDs, including versions and sources. The fields `transient_count` and `reintroduced_count` remain in `--summary` mode, which omits the two lists.

Each `--trace NAME` adds per-snapshot matches using the same state and path rules as [focused diffs](#focused-diffs). Aliases are assigned across all inputs. Lockpaths retains the first, previous and current graphs while recording ID presence, summaries and requested traces. A detailed trace can be large when it includes paths for many snapshots.

## Dependency order history

`history A B [C ...] --order` adds `order_history`. The same view works with `--from-history` and any ordered selection of saved builds. Each adjacent step and the first-to-last comparison use the [order comparison rules](#dependency-order-comparisons). All positions are one-based in the selected sequence.

- `snapshots` gives the per-build layer, group and longest-chain totals. `transitions` gives each adjacent step’s alignment, position states, position change count, and exact `lost`, `retained` and `gained` global longest-chain counts. `net` compares the first and last builds independently.
- `totals` adds the state counts and lost and gained chains across all steps. A chain can be counted repeatedly. `changed_steps` counts adjacent steps with a changed package position or longest-chain set. `changed` is true if any step changed. `returned_to_baseline` means at least one step changed and the net order comparison is unchanged.
- A `continuous` chain survives every adjacent comparison and maps to the same final group sequence under the direct first-to-last match. `restored` is the net retained count minus this uninterrupted count. Both are decimal strings. A group can move through several root replacements that are valid pairwise but do not match at the endpoints. The direct check excludes such chains from continuity.
- `events` counts one row per matching package per step with a changed position or at least one lost or gained global longest chain. A stable position can still see a reroute. Each row has `from`, `to`, the position pair, `state`, changed `fields` and per-package chain counts. A chain visiting multiple groups contributes to the event counts of several packages. Summing those rows would overcount the chains.
- `--name NAME` filters events by either side’s exact package name. Repeat it to accept more names. `total` counts all events and `matching` counts filtered events. `--limit N` keeps the first N matching rows across the sequence, default 20. Ties within each step use canonical package order. `--limit all` includes all matches. `omitted` counts matches left out. `--summary` omits the rows entirely. `--trace NAME` independently adds ordinary dependency traces.
- `--order-exit-code` reports any adjacent order change with exit 1. A rollback can produce this status even with identical endpoints. `--exit-code` uses ordinary graph differences instead. Output filters do not affect either status.

The implementation keeps the baseline and the most recent group graph between steps. For each new build it composes the surviving baseline group mapping and intersects its links with the new shared links. A final dynamic programming pass counts the full-height paths still present, without enumerating individual chains.

## Cycle history

`history A B [C ...] --cycles` adds `cycle_history` to the ordinary history. Lockpaths computes the strongly connected components once per snapshot and reuses that index for both adjacent and endpoint comparisons. It retains the first and preceding indexes while reading the next graph.

- `snapshots` contains the build index and counts of cyclic groups, package IDs and directed links. `transitions` and `net` use the [two-build cycle rules](#cycle-comparisons), including their root alignment. `totals` sums `states`, `packages` and `edges` over adjacent steps. A retained link can therefore count once per step. `changed_steps` counts steps with at least one changed cyclic link. `changed` and `--cycle-exit-code` reflect those steps, even if the last snapshot restores the initial cyclic links.
- `lifetimes` follows [intervals of exact identities](#package-and-link-lifetimes), counting only builds in which the package or link belongs to a cycle. A surviving link can be interrupted if the route back to its parent disappears and returns. `--name NAME` filters this section to matching packages and incident edges. The comparison totals and exit status always cover the entire selected scope. `--limit N` caps rows separately for packages and links. `--summary` omits rows and retains counts. `--trace NAME` still gives the ordinary package timeline.
- `--root-at INDEX SELECTOR` chooses a different application for one snapshot. Alignment for step counts is determined separately for each pair, including the endpoints. For example, an older root can disappear during a rename and then reappear as a library in the final build. Both adjacent pairs can align, while the endpoint pair keeps exact IDs. In that case `net.changed` may be true even with zero changed steps. Exact lifetimes always record distinct root IDs separately.

## Shortest route history

`history A B [C ...] --routes TARGET --root ROOT` compares the set of shortest routes to a dependency at every step. It adds `route_history` alongside the ordinary graph counts, replacing the lists of transient and reintroduced IDs. `--trace NAME` can still follow a name independently. The database, table, event, lifetime and name-filter options select other views. With `--consumers`, `--limit` bounds the consumer inventory.

- Choose a root for each snapshot using `--root` with optional `--root-at INDEX SELECTOR` overrides, or only `--root-at` for all snapshots. The default target resolves independently in each build. Disambiguate a name or choose a specific alternative with `--target-at INDEX SELECTOR`. An override must resolve to a dependency in its snapshot. The default target may be absent or outside the root in individual builds. At least one build must have a reachable target. Ambiguous in-scope targets and the selected root itself are errors.
- Each `snapshots` point includes `index`, `target`, `status` (`present`, `absent` or `outside_scope`), minimum `distance` and shortest-path `count`. Distance is null and the path set empty for a missing or out-of-scope dependency. The ID is null when the file contains no unique match.
- Paths match at the selected start and target by position. Intermediate package IDs must be identical. Each `transitions` row and the first-to-last `net` comparison hold `lost`, `retained`, `gained`, `state`, `target_changed` for different endpoints present on both sides, and `changed` for differences in shortest paths. The state is `unavailable` for two empty sets. Other states follow [route comparison categories](#shortest-route-comparisons).
- `changed_steps` counts transitions with different shortest paths. `totals` counts lost and gained routes across steps and the number of target identity changes. `returned_to_baseline` requires some route change and no net route change. A path may still exist in the graph while ceasing to be shortest.
- `continuous` counts normalized shortest paths present in **every** build. `restored` counts paths present in the first and last sets but missing from one or more intermediate sets. Their sum equals `net.retained`. A path that disappears and returns twice contributes once to `restored`. Route counts are exact decimal strings.
- A detailed report gives `continuous_path` and `restored_path` with the first build's IDs. A comparison's `witnesses.lost` and `witnesses.gained` give an earlier and later path respectively. Missing examples are null. `--summary` suppresses all four kinds of examples.
- Intersecting successive shortest-path graphs tracks the shared route set without enumerating paths. A reversed topological pass counts suffixes, and a witness walk skips whole branches covered by the intersection. Only the first, previous, current and cumulative route graphs are needed along with the output rows.
- `--route-exit-code` returns 1 for any changed route set, even if later restored. `--exit-code` continues to use ordinary graph changes. The two options are mutually exclusive. Pin changes can leave paths unchanged, and choosing a different target in the same file can change the paths without changing the file.

## Consumer route history

`history A B [C ...] --routes TARGET --consumers MODE` extends [shortest route history](#shortest-route-history) to every eligible consumer reaching the selected target. The default scope is each full lockfile. Optional roots select a smaller graph. The target must be present in at least one scope but can have zero consumers. When the root itself is the target, consumers reaching it through a cycle count. A target never starts its own route. Without `--consumers`, a same-named root is excluded before resolving the dependency selector.

Modes `local`, `entries` and `all` follow the [reverse route rules](#reverse-route-pages) independently per snapshot. Any selected application uses a shared starting position across root renames. Other starting packages and all intermediate IDs match by exact identity. Target overrides still match by position. An application used as an intermediate dependency keeps its exact ID there.

- Snapshot rows use `consumer_count`, `min_distance` and `max_distance` in place of `distance`. The distance range is null for an empty set. `count` adds each consumer's own shortest-path count. A switch between two nonempty sets with losses and gains is `rerouted`, irrespective of changes to individual consumer distances.
- `route_history.consumers` gives `origins`, `total` distinct starting positions, `changed` positions with at least one path change, `always_reaching` positions contributing in every snapshot, and `continuous` and `restored` counts of consumers with at least one such route. A single consumer may have both continuous and restored routes. These are consumer counts. The similarly named fields one level above count paths.
- `rows` lists the selected application first when applicable, followed by exact IDs in package order. Each row contains `selected_root`, `first` and `last` eligible build numbers, `first_consumer` and `last_consumer` at those positions, `present` contributing build count, `changed_steps`, cumulative `lost` and `gained`, plus `continuous` and `restored` path counts for that consumer.
- `--limit` bounds only the consumer rows, default 20 or `all` for an unlimited list. `limit` and `omitted` document the bound. `--summary` omits rows and example paths. `--route-exit-code` uses all selected paths regardless of the row limit.
- A reverse search indexes shortest suffixes once per build. A separate start position for each consumer preserves the identity of any package appearing at a later hop. Intersections track routes common to consecutive builds, the first and last builds, and every build in the sequence.

## History table exports

Select one `history --table` value per run. These exports are complete, including unchanged rows. The default CSV is UTF-8 with a header, CRLF endings and empty cells for null. JSON uses null and adds `columns`, `rows`, `table`, `snapshot_count`, `changed` and `returned_to_baseline`. The command reads and validates every input before writing a header. It retains compact intervals for the requested table and streams its CSV rows.

| Table | Row identity | Details |
| --- | --- | --- |
| `snapshots` | `snapshot_id` | One-based input position, `file` basename or `<stdin>`, `lock_version`, optional `root_id`, `packages`, `edges` and `duplicate_names`. The first row has null change fields. Subsequent rows include 0/1 `changed` and `root_changed` plus all seven counts for the incoming transition. |
| `packages` | `package_id` | Exact `name`, `version`, `source_kind` and `source`. `first` and `last` are inclusive bounds, `present` counts snapshots and `runs` counts stretches of presence. `state`, `additions` and `removals` use [lifetime rules](#package-and-link-lifetimes). |
| `memberships` | `package_id` and `first` | A maximal inclusive `first` through `last` interval with constant `role`, `distance` and recorded `checksum`. Gaps always split intervals. An unrooted build has role `unscoped` and null distance. |
| `edges` | `dependent_id`, `dependency_id` and `first` | A maximal inclusive `first` through `last` interval in which this directed link exists. Self-loops are included. |

Numeric package keys start at one and follow exact ID order across the full input union before selecting any root. Only packages selected in at least one build have inventory rows, so keys can have gaps. The same union produces the same IDs, including when sources are aliased. Adding an unrelated input can change the union. Reuse the same sequence and root choices for each table.

`--root-at`, `--alias-sources`, stdin, `--exit-code` and `--json` work on all four tables. `--csv` requests the default explicitly. Trace, summary, limit, event, lifetime and name filters are incompatible with table exports. A source alias affects display only. Treat CSV values as text when importing them into spreadsheet software.

## SQLite history database

`history A B [C ...] --database FILE` reads each snapshot once and stores all four [history tables](#history-table-exports). `--root`, `--root-at`, `--alias-sources`, stdin and `--exit-code` work as for table exports. Supply a new path in an existing directory. Filters, trace, summary, limit, events, lifetime, CSV and single-table options are incompatible. Add `--json` to return `database` (path), `database_version`, `bytes`, `sha256`, `rows` by table, `snapshot_count`, `sources_aliased`, `changed` and `returned_to_baseline`.

- SQLite `PRAGMA user_version` and `metadata.database_version` are 1. The single `metadata` row also stores `lockpaths_version`, `sources_aliased`, `changed` and `returned_to_baseline`. Booleans are integers 0 or 1. Missing values are SQL NULL. Versions and checksums are text.
- The `package_history` view expands memberships to one row per snapshot and exact package ID. It includes `snapshot_id`, `file`, `package_id`, `name`, `version`, `source_kind`, `source`, `role`, `distance` and `checksum`. The `edge_history` view provides `snapshot_id`, `file`, `dependent_id` and `dependency_id`. Filter by snapshot number because filenames can repeat.
- Memberships and links stay compressed as inclusive intervals on disk. The primary keys support package and outgoing-link lookup. An index on `(dependency_id, dependent_id, first)` assists reverse queries. Join using numeric IDs within one database, and request `ORDER BY` for stable output.
- Lockpaths checks each snapshot's membership and link counts, foreign keys and database integrity. It closes the temporary database before creating the final file with an exclusive hard link. The destination filesystem must support hard links. Before reading inputs and again before publication, Lockpaths checks for existing files, symlinks and leftover `-journal`, `-wal` or `-shm` companions. It also rejects destinations that would serve as a companion of an existing path. Use a dedicated output directory free of concurrent SQLite writers.
- When aliasing is enabled, the package table receives display labels in place of the original source strings. This leaves other fields intact. The digest describes the exact resulting file. SQLite versions can produce different bytes for equivalent data.

## Checking a history database

`verify FILE --history` checks an entire standalone SQLite export. It takes a named file. `--list-builds` adds the ordered build index and `--json` gives structured fields. Review ZIP verification remains the default without `--history`.

1. Check SQLite integrity, foreign keys and the expected table, index and view definitions for the writer. Earlier exports from 1.44 have the two original views. The checks use base tables and never rely on view results for their answers.
2. Read membership and edge intervals in start order. Apply each interval when it begins and remove it after its inclusive end. Reject overlaps, redundant splits, missing endpoints, invalid identity order and unused package IDs.
3. Reconstruct distances, roles, version sets and duplicate counts on numeric package keys. Check the recorded root and reachability on every selected graph. Compare adjacent snapshots to recompute all seven [transition counts](#history-table-exports) and root changes.
4. Recalculate per-package lifetimes, the overall change flag and whether the final build returned to the baseline after at least one change. This uses exact recorded identity, checksum text and link data.

Success returns 0 and yields `consistent`, `history_version`, `database_version`, `build_count`, `verified_transitions`, `changed_transitions`, four `rows` counts, `changed`, `returned_to_baseline` and alias flags. With `--list-builds`, each row of `builds` includes the snapshot fields and a resolved `root` or null. The report includes recorded filenames. Inconsistent input returns 2 with a diagnostic on stderr and no partial report. `--alias-sources` hides input details on failure.

The check establishes internal consistency. It cannot identify who produced the file or reconstruct missing data from an original lockfile. To verify the exact bytes against an earlier export, compare the file digest with a separately retained receipt.

From 1.58, indexes ordered by interval start let the verifier scan each interval stream in order. It holds the package index and lifetime counters, active intervals and at most three graph states. Listing adds one small record per build. Older files without the two new indexes can require SQLite to sort both interval streams in memory.

## Numbered build queries

Supply a closed [SQLite history database](#sqlite-history-database) as the file and pass `--build N` on any of the [single-graph commands](#saved-graph-queries). The index starts at 1. Filenames may repeat. Choose one input mode per invocation. `--build` cannot be combined with `--snapshot`, `--from-bundle` or `--compare`.

- A stored root becomes the default for rooted reports. Use `--root` to explore a smaller subgraph. `roots` still lists the recorded graph's entry points and `workspace` uses your explicit root list. If the database stored complete graphs, supply a root for commands that need one. A legacy `[root]` hint is not part of a whole-graph export.
- Membership and edge intervals use inclusive endpoints. Lockpaths restores exact versions, sources and checksum text, including gaps when a dependency disappears and returns. A package outside a captured scope cannot be recovered from that build. `export` keeps the database's numeric keys, which can have gaps.
- JSON adds `history_version` (writer version), `database_version`, `build_count`, `build`, `selected_root`, `database_sources_aliased` and `sources_aliased`. The last flag includes any display aliases requested on this query. Already stored aliases stay stable across builds. The database has no way to recover their original URLs.
- The reader expects a named file with the original version 1 table definitions and no journal, WAL or shared-memory companions. It opens a read-only SQLite connection and uses base tables only. Before reporting it checks the selected graph's package identities, links, counts, reachability, roles and shortest distances. It does not check unselected builds or recalculate every transition. Use a finished export with no concurrent writers.

## Comparing numbered builds

Use `--from-history A B` with `diff`, `graph-diff`, `path-diff`, `chain-diff`, `workspace-diff` or `export` and one named SQLite history. Each positive index selects a saved graph as for [numbered build queries](#numbered-build-queries). Pick any order, including the same index twice. Omit the second file, `--compare`, `--from-bundle`, `--snapshot` and `--build`.

- Lockpaths reads the two graphs and recalculates the comparison directly. The intervening builds and stored change totals do not contribute to the result. The status flags refer to this requested direction. CSV and JSON exports keep the original database keys, including any gaps.
- The stored roots apply by default. `--root` replaces both. `--after-root` with `--root` sets a separate second root. `workspace-diff` takes its own explicit application list. A selection cannot extend beyond the recorded packages.
- In a rooted history, a missing package may still exist elsewhere in the original file. A trace or export state of `not_recorded` reflects that uncertainty. `outside_scope` means the package was recorded and excluded by the narrower query. A whole-file capture can establish `absent`. Impact reasons `entered_capture` and `left_capture` describe changes in the recorded sets.
- JSON includes `from_history`, `before_build`, `after_build`, `selected_roots`, `capture_relative` and the database metadata described above. `capture_relative` is true for a history saved with root selections. Rooted `diff` queries list distinct traced names in `partial_trace_context`. Stored source aliases retain their database numbering. If you apply aliases to a raw history at query time, they cover just the selected pair.

## Saved timelines

Use `history FILE --from-history` with a closed SQLite history. The default input is the complete stored sequence. To choose a different sequence, supply `--build N` at least twice. Positions start at 1 and follow option order. Include a build multiple times to compare against an earlier state or model a rollback. Use [numbered build queries](#numbered-build-queries) for a single graph and [pair comparisons](#comparing-numbered-builds) for two-graph detail.

- The same event, cycle, route, lifetime, trace and table views are available. The analysis recomputes transitions and the first-to-last comparison from the selected graphs. A change confined to skipped builds cannot affect the result. `--exit-code`, `--route-exit-code` and `--cycle-exit-code` also use the new sequence.
- `--root-at` and `--target-at` use positions in this selection. A position-specific root takes precedence over `--root`, then the recorded root. Whole-graph captures need explicit roots for rooted analyses. A route or trace status of `not_recorded` means the saved selection cannot establish membership elsewhere in the original file.
- Text labels show both positions and original build numbers. JSON adds `from_history`, `source_builds` in requested order, `stored_roots`, `capture_relative` and [database metadata](#numbered-build-queries). `build_count` is the source length. Table `snapshot_count` is the number selected.
- `--table` exports CSV or JSON. Snapshot numbers and interval endpoints refer to the new positions. Package keys retain the source database’s numbering and any gaps. Aliases already recorded in the database keep their labels. Use `--alias-sources` on raw data for aliases derived from all selected builds.
- A complete replay visits each interval stream once. Selective reads retrieve individual builds. To recheck every derived field in the database, use [full verification](#checking-a-history-database).

## Saving a selected timeline

Combine `history SOURCE --from-history` with `--database NEW_FILE` to save a [selected timeline](#saved-timelines). The same exclusive destination rules apply. Use a finished source export and keep it closed to writers for the duration of the command. You can select, repeat, reverse or narrow builds and give the new file to a colleague who lacks the original lockfiles.

The output stores recalculated snapshots, package lifetimes, role and distance intervals, directed edges and transition counts. Package IDs keep their source values, including gaps. A stored alias remains unchanged, even if the source defining an earlier alias is omitted. Selecting `--alias-sources` on a raw database replaces sources using the selected graphs' source set. Filenames, package names, checksums, numeric keys and digests can still identify a project.

Since 1.60, two additional tables accompany the four analysis tables. These are empty for direct exports from lockfiles. They preserve the original version 1 definitions of the analysis tables.

- `history_sources` has one row per `generation`, starting with the immediate input at 1. Each row contains `sha256` of the source file, `history_version` of its writer, `build_count` and the source’s `sources_aliased` flag. No path to an ancestor database is stored.
- `source_builds` links each new `snapshot_id` to a `source_build` in each generation. It records selections using the positions in each ancestor’s own numbering. A repeat of the same position in one generation must lead to the same earlier position.
- A derived export’s JSON receipt includes `lineage`, ordered nearest source first. Each item contains the source metadata and a `source_builds` array. `verify FILE --history` reports `lineage_count` and `--list-builds` includes the mappings. The ordinary `rows` counts cover the four analysis tables.
- The verifier checks consecutive generations, position coverage, bounds, alias flags, digest format and consistent repeated positions. It works offline without reading ancestor files. The recorded digests allow independent comparison to a separately held source file. Internal consistency alone cannot confirm that an unavailable ancestor matches a recorded digest.

## Checking a history against its sources

Use `verify CHILD --history --against PARENT` to compare a [selected timeline](#saving-a-selected-timeline) to the immediate source file. Repeat `--against` with each older generation in turn. You may check a prefix of the chain. All inputs must be named, closed SQLite histories. Only files specified on the command line are opened.

- The standalone consistency checks run for each supplied file. At each step the tool checks the parent file digest, writer version, size in builds, alias flag and inherited source positions against the recorded mappings. A logically equivalent file with different bytes fails the digest comparison.
- All positions in each immediate child are checked, including intermediate builds left out of the final selection. A whole-file child must preserve every package in the corresponding whole-file source. A narrower graph must contain every dependency reachable from its chosen root.
- Source package IDs, checksum text, filename and lockfile format must agree. A raw-to-aliased export assigns labels over the selected parent graphs before narrowing. Existing aliases stay unchanged. An interval index checks membership and edges even when builds are repeated or reversed. Every edge must exist in the source. Every retained package must have exactly its source count of outgoing links. Together with the reachability check this establishes the full selected closure.
- JSON adds `verified_generations` and `source_checks`. Each item includes `generation`, `sha256`, `builds_checked`, `narrowed_builds` (positions with a different root ID, even when the reachable set stays the same) and `aliasing_applied`. Text reports how many recorded generations were examined.
- A mismatch, extra source or missing file returns 2 without a partial report. A match describes the supplied data. It cannot establish authorship or distinguish an author’s intent between identical saved builds.

## SQLite change views

Databases exported by Lockpaths 1.45.0 or newer include five additional read-only views. Each `step` is a transition from snapshot `step` to `step + 1`. The views derive changes from the intervals on demand. They have no display limit. An unchanged transition produces zero events.

| View | Meaning |
| --- | --- |
| `package_changes` | `step`, `kind`, `package_id`, `before_value`, `after_value`. Kinds are `added`, `removed`, `checksum_changes` and `role_changes`. The last two carry old and new values. A missing checksum is NULL. Roles only change between direct and transitive for retained, non-root IDs. |
| `edge_changes` | `step`, `kind` (`edges_added` or `edges_removed`), `dependent_id` and `dependency_id`. Each link points from a consumer to its dependency. |
| `root_changes` | `step`, `before_root_id` and `after_root_id`. A root-only change can occur without any changed link. |
| `version_changes` | `step`, `name`, `version` and `kind` (`added` or `removed`). Each row describes a distinct version gained or lost for a package name present on both sides. Replacing one source with another for the same version leaves that version present. |
| `change_events` | One row per [history event](#history-events) with `step` and `kind`. Package, edge and root events have the columns from their respective views. Each `version_changes` event has one `name`, regardless of how many versions changed. Unused fields are NULL. |

For changes of transit depth within the same role, compare `package_history.distance` across snapshots. A distance-only change can split a membership interval without changing package identity, role or checksum. See [example queries](examples.md#look-up-a-change-in-sql).

## History events

`history A B [C ...] --events` lists changes in chronological order. Each `events.rows` entry contains the one-based `step` from snapshot `step` to `step + 1`, a `kind`, and a `change` with the same shape as an entry in the corresponding ordinary diff list. A `root_changes` row holds the selected root IDs under `before` and `after`. It records the selection change in addition to ordinary ID and link changes.

Each step starts with the root change if applicable, followed by `added`, `removed`, `edges_added`, `edges_removed`, `version_changes`, `checksum_changes` and `role_changes`. Within a category, changes follow ordinary diff ordering. An unchanged step still occupies its position in the sequence. The endpoint comparison is never added as an extra step.

- `events.counts` and `events.total` describe the full matching event set. Each repeated `--name` selects an additional bare name. Either endpoint can match a link or root change. A change touching two selected names appears once.
- `--limit` caps all displayed events together (default 20, `all` for every match). `omitted` counts events after the cap. The implementation emits only the requested detailed rows while counting all remaining changes. `--summary` returns counts with an empty row list.
- The detailed event view replaces the ID lists and is mutually exclusive with `--lifetimes`. `--trace` remains available. Global step counts, endpoint changes and `--exit-code` always describe the entire selected history, even when no events match the name filter.

## Package and link lifetimes

`history A B [C ...] --lifetimes` indexes every in-scope package and directed link by exact identity. It replaces the two unbounded ID lists with a `lifetimes` object. Global history counts, the net result, name traces and `--exit-code` still cover the whole selection. A checksum or dependency-role change can affect the global report while leaving ID presence unchanged.

Each of `packages` and `edges` has `total`, `counts`, `reintroduced`, `additions`, `removals`, `rows` and `omitted`. The five exclusive states in `counts` also define display order. Ties sort by the number of runs descending, then exact ID or directed endpoint order.

| State | Present in the first build | Present in the last build | Other condition |
| --- | --- | --- | --- |
| `interrupted` | Yes | Yes | Missing in at least one intermediate build |
| `transient` | No | No | Observed in between |
| `introduced` | No | Yes | May have earlier gaps |
| `retired` | Yes | No | May have earlier gaps |
| `persistent` | Yes | Yes | Present throughout |

- Each row identifies a `package` or a link `from` one package `to` another. `spans` lists inclusive one-based `first` and `last` indexes for each contiguous run. `present` counts snapshots. `reintroduced` is true if the record has more than one span, independently of its state. The section's `reintroduced` total counts those records.
- `additions` and `removals` count transitions between adjacent builds. No events are inferred before the first build or after the last. Without a name filter these section totals reconcile with the ordinary history totals.
- Repeat `--name NAME` for a union of bare names. Packages match by name. Links match if either endpoint matches. Each matching link is counted once. This filter affects only the two lifetime sections.
- `--limit N` (default 20) applies separately to each section. `--limit all` removes both limits. `--summary` sets the limit to zero, omits all rows and avoids storing individual gaps.
- The inputs are consumed once. Persistent records occupy constant state per ID or link. Detailed runs store only gaps, then materialize spans for displayed rows.

## Minimum direct link covers

`cover FILE [--root SELECTOR]` holds every edge outside the root fixed. A plan is a subset of the root's direct links that leaves the same package IDs reachable. Only plans with the fewest links count. All changes are hypothetical. Lockfiles alone cannot establish whether imports, features, build scripts or targets still work.

- `dependencies` counts reachable IDs excluding the root. `direct` counts outgoing edges, including a self-link if present. `minimum` is the number of links per minimum plan. `plan_count` is their exact number as a decimal string. An isolated root has one empty plan.
- `counts` classifies direct edges. A `required` edge occurs in every minimum plan, a `choice` in some and a `covered` edge in none. The root is always reachable at zero hops.
- `groups` identifies each source component after removing the root. Numbering starts at one, in order of the smallest member. Each entry has `members`, the direct `candidates`, their `kind` and the first candidate `chosen`. `selected` lists those choices in package order. Each `branches` entry identifies the exact `branch` target, its `kind`, `selected` status and `group_id` (null for a covered link). `--summary` omits these three lists.
- `--target SELECTOR` adds a shortest `path` using only the selected first hops. The target has `package`, `kind`, `group_id` and `selected`. A direct target also gives `selected_in`, the exact number of minimum plans using that link. When the selected edge is interchangeable, `alternative` gives another first hop `instead` and the corresponding path. Other reachable IDs have kind `transitive` or `root`. A root with a self-link has kind `covered`.

**Why this is minimal.** First remove the root so a route cannot reuse the edge under examination. Group the remaining reachable packages into strongly connected components. In the resulting acyclic graph, every component with no incoming edge needs its own direct entry from the root. Any one such entry reaches the entire component. Every other component descends from at least one of those sources. Selecting one entry per source is therefore necessary and sufficient. Multiplying their candidate counts gives the exact number of plans without generating them. Graph traversal is linear before sorting, output and integer arithmetic.

## Direct dependency footprints

A branch is one distinct dependency edge of the selected `root`. A package belongs to a branch if a path starts with that edge and reaches the package without revisiting the root. `dependencies` counts reachable package IDs other than the root. The `exclusive` and `shared` counts partition this set according to whether one or several branches contribute the ID. All counts use exact name, version and source identities.

Each entry in `branches` gives the direct `branch` ID, its `total`, `exclusive` and `shared` counts, and `retained`. This last field is true when cutting just this direct edge would leave the branch package reachable. Multiple paths through one branch count once. Adding the branch totals can double-count shared packages. A root self-loop is listed with zero counts and `retained: true`. A later cycle through the root cannot give a branch credit for unrelated packages.

Unless `--summary` is set, `packages` lists each dependency and all contributing branches. With `--target SELECTOR`, `target` includes the selected `package`, its contributing `branches`, one shortest witness per branch under `paths`, and the number `omitted` by `--limit` (default 20, maximum 1,000). Shorter paths come first, then branch IDs in package order. The target must be a reachable dependency other than the root. The limit applies only to expanded paths.

For the calculation, remove the root and mark each direct dependency with a bit. Visit strongly connected components in topological order, unioning the bits of their members and predecessor components. All members of a component have the same contributors. Every reachable dependency has a simple path from the root. Losing one edge therefore disconnects exactly the packages carrying only its bit. The implementation processes the graph in two iterative component passes with variable-width integer masks, then aggregates counts for identical masks. An optional reverse traversal from the target supplies all path examples.

## Duplicate explanations

The ordinary `duplicates` list contains one group per name with multiple distinct versions. `source_variants` groups each name and version that has more than one recorded source. Both lists include exact package IDs and in-scope `required_by` records. A package may belong to both lists. Repeat `--name NAME` to filter the displayed groups to exact names. The optional `names` array records that filter. `package_count` always describes the full selected scope.

With `--explain --root SELECTOR`, `explanations` contains each matching name once across the two lists. Its `packages` array supplies a package ID, `role`, `distance`, `branches` and one shortest `path`. The latter may be null after `--limit` paths have been expanded across all names and IDs in package order. The default is 20 and the maximum is 1,000. `omitted_paths` counts the remaining examples.

Each branch is a possible first hop on a simple route to this ID. [Branch membership](#direct-dependency-footprints) covers longer routes, including ones that do not appear in the displayed shortest paths. The selected root itself has no first hops and its distance is zero. For any direct branch reaching several IDs of one name, `overlaps` records its exact `branch`, all `versions` it reaches and `source_variant_versions` reaching more than one source through that branch. These fields describe the locked graph. They cannot determine which constraints led Cargo to select those versions.

## Grouped review

`diff --review` keeps the global counts and replaces the exact change arrays with a `review` object. Use `--trace NAME` to add a focused comparison as usual. `--summary` and `--review` are separate display modes. Each review section contains `total`, `omitted` and `rows`. The positive `--limit` applies per section, with a default of 20. Use `all` for an unlimited result, recorded as null in `review.limit`. The row budget preserves all IDs or edges within each included row.

| Section | Grouping and meaning |
| --- | --- |
| `direct` | Direct dependency IDs by name, excluding a self-loop to the root. Null without selected roots. |
| `duplicates` | Names whose version sets changed and included at least two versions on one side. `introduced` means newly multiple, `changed` means still multiple, `resolved` means now one, and `removed` means now absent. |
| `sources` | Name and version pairs present in both builds with different exact source sets. |
| `checksums` | Exact IDs present on both sides with different recorded checksum fields. Missing values are null. |
| `roles` | Retained non-root IDs that switched between direct and transitive. |
| `packages` | All changed package ID sets by name, including the selected roots. |
| `relationships` | Pairs of consumer and dependency names whose exact directed edges changed. |

Within `relationships`, each row lists all edges under that name pair in `before` and `after`. A new pair is `added`. A missing pair is `removed`. For a pair present on both sides, compare the sets of consumer and dependency IDs. A changed consumer set alone gives `consumer_changed`. A changed dependency set alone gives `target_changed`. A change to both gives `both_changed`. If the endpoints are the same but the links between them differ, the state is `rewired`. The `counts` in this section totals every state before any row limit.

A package ID or edge may appear in several sections. Count changes using the ordinary top-level `counts`. No previous version is paired with a new version by guesswork, and these reports make no claim about Cargo's reasons for resolving a version.

## Markdown comparison

`diff --markdown` formats the [grouped review](#grouped-review) as GitHub-flavored Markdown. It accepts `--root`, `--after-root`, `--trace`, `--limit`, `--alias-sources` and `--exit-code` with the same comparison semantics. Pair `--markdown` with `--summary` to keep only scope statistics, counts and any requested traces. Summary mode has no row limit. `--markdown` and `--json` are mutually exclusive.

Each table uses literal code spans for package data. Backtick fences grow to fit the text, and pipe characters appear as numeric entities between spans. Expanded relationship rows list all links under a changed name pair. Package and relationship details use expandable sections in viewers that support them. The CLI never uploads or posts the report.

## Offline review bundles

`bundle BEFORE AFTER --output FILE` accepts the same `--root`, `--after-root`, repeated `--trace NAME`, `--alias-sources` and `--exit-code` selection as `diff`. Supply `-` for either input to read standard input once. The command emits a receipt and leaves the two lockfiles untouched.

| Member | Contents |
| --- | --- |
| `README.md` | Navigation, scope, limits and handling notes |
| `review.md` | Grouped review and upstream impact, plus first-hop, duplicate overlap, shortest-route and removal comparisons when a root is selected. Requested traces appear once. |
| `diff.json` | Complete ordinary `diff --json` using the same selection, trace names and source display |
| `packages.csv` and `edges.csv` | Complete [comparison tables](#comparison-table-exports) over the selected union, including unchanged rows |
| `changes.dot` | `graph-diff --context 1` for the selected graphs |
| `manifest.json` | Format and tool versions, scope, change counts, views, trace names, limit, graph context and per-file lengths and SHA-256 digests |

The manifest covers every other file. The external receipt covers the complete ZIP. These are byte comparisons. The command does not verify the checksum text stored in a Cargo.lock. The seven file names, their order, file modes and timestamps are fixed. For the same inputs and options, the same tool version and compression library can reproduce identical bytes at different output paths. The generated files omit raw input lockfiles, input filenames and command lines. Source strings are preserved unless `--alias-sources` is selected.

`--limit` defaults to 20 and applies independently to each bounded Markdown section. `--limit all` includes all details. The JSON and CSV members always carry complete results in the selected scope. The graph has a fixed one-hop context. All views share a selected comparison, and both removal views reuse the same dominator trees and intersection counts.

Use a new filename for `--output`. A trailing directory separator or the bare standard-stream marker `-` is rejected. Python builds without zlib store the members uncompressed. The ZIP is prepared in a temporary file next to the destination. A hard link places the completed file at the new path in one operation. An existing file, directory or symbolic link is never replaced, including when another process creates that path during generation. A filesystem that cannot create hard links reports an output error.

## Checking review archives

`verify FILE` reads the [seven-member ZIP](#offline-review-bundles) directly. It checks the file names, manifest format, byte lengths and SHA-256 digests, then independently rebuilds the two selected graphs using the table keys.

- IDs must be positive and unique. Gaps are valid because some IDs are outside both selected scopes. Each directed link must have two endpoints present on its side of the comparison.
- Exact package records and resolved links reconstruct both forward and reverse adjacency. Each snapshot includes only rows with state `present`. Numeric order preserves traversal ties when alias labels sort differently from the original sources.
- The selected roots must reach every package in their respective rooted graphs. Verification recomputes distances, roles, link counts, ordinary diff arrays and in-scope traces. Trace IDs outside both selected graphs can be named but have no reconstructable links.
- The guide, Markdown review and DOT diagram are checked against their recorded byte lengths and digests. Their displayed prose and layouts are not independently regenerated. A consistent archive can still come from an unknown author. A recorded Cargo checksum is treated as text.

The JSON result reports `consistent`, the producer `version`, `files_checked`, `before`, `after`, `counts` and `changed`. The latter describes the two recorded graphs. `archive_sources_aliased` describes the ZIP. `sources_aliased` describes the displayed result, so passing `--alias-sources` can conceal raw sources in the terminal without altering the saved files.

Starting in 1.36, the manifest includes `lock_versions` and `default_roots` for both sides. The selected root takes precedence over any inferred root. Archives written by 1.35 are supported. Their original Cargo lockfile format remains unknown, and a whole-file export may have lost a legacy root hint.

## Saved comparisons

Use `--from-bundle` with `diff`, `path-diff`, `chain-diff`, `graph-diff`, `workspace-diff` or `export`. Supply one ZIP path, or `-` for a ZIP on standard input. The command validates the archive, rebuilds both graphs and runs the requested view. It can change row limits, traces, context or scope without the original lockfiles. Omit the second file, `--compare` and `--snapshot`.

- A rooted archive retains its selected root pair. For whole-file archives, views such as `--routes` still require `--root`. Explicit `--root` replaces both roots. Add `--after-root` to change the later selection separately. Each root must be present in its saved graph.
- `workspace-diff` always needs at least two explicit selections. For complete access to applications, create a whole-file bundle.
- Both export tables keep their original numeric keys and gaps. `--changes-only` filters their rows. Source aliases keep their original labels and the package table preserves tie order for variants. `--alias-sources` can replace raw sources on output.
- An ID marked `outside_scope` in the table or an original trace is evidence of membership only. It has no selectable package record on that side. When a rooted ZIP lacks an original name trace, IDs outside both graphs can be unknown. In such a query, `absent` means absent from the recorded data. Text and Markdown flag the limitation.
- JSON adds `from_bundle`, `bundle_version`, `selected_roots`, `recorded_traces`, `archive_sources_aliased` and `sources_aliased`. Rooted `diff` queries also list names with limited outside information in `partial_trace_context`. `--exit-code` uses the newly selected comparison.

## Saved graph queries

Use `--snapshot before` or `--snapshot after` to read one side of a [checked review bundle](#checking-review-archives). The same public commands operate on the reconstructed graph. Supported commands are `roots`, `stats`, `order`, `deps`, `dominators`, `footprint`, `cover`, `tree`, `cycle`, `why`, `disjoint`, `impact`, `simulate`, `graph`, `export`, `workspace`, `sources` and `duplicates`. The `export --compare` form takes two lockfiles and cannot be combined with `--snapshot`.

- A rooted bundle uses its selected root by default for commands taking one root. `--root` can pick a different package inside that saved closure. `workspace` still takes multiple explicit roots. A whole-file bundle keeps each command's ordinary default behavior.
- Only packages recorded as present on the chosen side are queryable. A trace mentioning an outside ID cannot restore that package's links. Counts such as `outside_scope` refer only to the saved graph.
- Aliased bundles preserve their original display labels even when the selected side contains fewer sources. Use those labels in selectors such as `codec@1.0.0::registry+source-2`. The original source strings cannot be recovered. Two independently generated bundles can use the same alias for different sources.
- The single-snapshot `export` tables preserve the archive's numeric join keys, including gaps, even when a new `--root` narrows the selection.
- JSON reports add `snapshot`, `bundle_version`, `selected_root`, `archive_sources_aliased` and `sources_aliased`. The recorded root remains separate from a further root chosen for a query. An older bundle may report null for `lock_version`. CSV and DOT keep their usual formats.

## Comparing package removals

`diff BEFORE AFTER --root ROOT --dominators` compares the effects of removing one dependency at a time in each rooted graph. Use `--after-root` when the root selector changes. The `dominators` object has `before` and `after` dependency counts, `limit`, `counts`, `changes` and `examples`. The normal `changed` and `--exit-code` cover the underlying comparison. An edit can leave every loss set unchanged.

Each side excludes its own selected root. A package that is a root on only one side can be a dependency on the other. Candidate and affected IDs match by exact name, version and source. Each loss set contains all **other** IDs disconnected by omitting the candidate alone.

| Field | Meaning |
| --- | --- |
| `package` | Candidate for removal |
| `before`, `after` | Number of IDs disconnected on each side, or null when the candidate is absent from that dependency set |
| `lost_in_both` | Size of the exact intersection |
| `before_only` | `escaped` plus `left_scope` |
| `after_only` | `newly_dependent` plus `entered_scope` |
| `escaped`, `newly_dependent` | Affected only before or only after, among IDs that are dependencies on both sides |
| `left_scope`, `entered_scope` | Affected IDs that cease or start to be dependencies in this selection |

`counts` partitions all candidate IDs by `state`. A candidate present only in one dependency set is `added` or `removed`. For difference counts, its unavailable side contributes an empty set. Among retained candidates the states are `expanded` for strict growth, `reduced` for strict shrinkage, `mixed` for changes in both directions and `unchanged` for equal sets. Equal sizes can still give `mixed`.

`changes` contains the changed candidates in package order. `--trace NAME` adds `examples` for matching candidates, with each row identifying the `package`, `affected` ID and its `state` from the four detailed categories above. Examples use candidate order, then before-only followed by after-only IDs in each tree's deterministic preorder. Each section has `total`, `rows` and `omitted`. The display limit applies independently to each section. The example count measures removal and affected-ID pairs. The same affected ID can appear for several removals. Standard name traces are separate.

### Counting overlaps without listing every loss

Each [dominator tree](#dominator-tree) places the strict descendants of a candidate in a contiguous preorder interval. Each retained ID supplies a point with its two preorder positions. The points inside the candidate's pair of intervals are exactly the IDs lost on both sides. A sweep over the first order uses a Fenwick tree to count the matching positions in the second. Prefix sums count IDs absent from the opposite graph.

After constructing the trees, counting overlaps takes O(n log n) time and O(n) working space for n dependencies. Requested examples use a range index to skip subtrees whose IDs are all shared. Listing every example for many nested packages can produce quadratic output. Use a finite `--limit` to bound the displayed examples.

## Bridge comparisons

`diff --bridges --root ROOT` compares single-link loss sets. A [reachability bridge](#link-removal-rankings) disconnects its destination when omitted. Only links that are bridges in at least one selected graph are candidates. `bridges.before` and `bridges.after` count bridges on each side. Standard graph changes and `--exit-code` still cover the entire selected comparison.

Match directed endpoints by exact package ID, aligning the two selected roots as starting positions even if the application changes name or version. Treat a former root that is now a dependency as its own ID in that role. A link ending at the selected root cannot be a bridge.

Each `changes.rows` entry contains `before_link` and `after_link` with `from` and `to` records, or null if the link is absent on that side. Each corresponding loss count is null for an absent link and zero for a present link with a bypass. Positive counts include the destination itself. The shared loss count therefore includes the destination when the link is a bridge in both builds. The remaining difference fields use the [package comparison definitions](#comparing-package-removals).

- `added` and `removed` mean that a bridge link exists on only one side.
- `became_bridge` and `bypassed` mean that a link exists on both sides but only one build can reach the destination without it.
- `expanded`, `reduced`, `mixed` and `unchanged` compare two positive loss sets. The counts include unchanged bridges. Change rows omit them.

Direct links sort first, then other links by consumer ID. Within each group, destinations sort by ID. `--trace NAME` matches either endpoint on either side and adds `examples` for the affected IDs, plus `bypasses` for links gaining or losing an alternate entrance. Each bypass row identifies both links, the `side` with an alternate route, its shortest `distance` and its `path` after omitting the link. A bridge removed entirely has no comparable surviving link.

`changes`, `examples` and `bypasses` each have `total`, `rows` and `omitted`. The display limit applies separately to each. The comparison reuses the two dominator trees and the same interval counts as package removals. Each displayed bypass adds one breadth-first search. When many links match, use a finite limit to constrain that work.

## Shortest route comparisons

`diff --routes --root NAME` compares the sets of shortest paths to each exact dependency ID across two builds. Use `--after-root` to match a different root on the second side. The `routes` object replaces the detailed global arrays. Ordinary scope counts, `changed` and `--exit-code` retain their usual meanings, even when only a longer detour changes. Text, JSON and Markdown use the same result.

Omit the initial root from the path identity, then compare every package by full ID in order. A root version change alone leaves the shortest dependency routes intact. If a root from one snapshot occurs inside a path in the other snapshot, it remains an ordinary exact ID at that positive depth. `routes.before` and `routes.after` count distinct reachable dependencies excluding each side's own root.

`changes.rows` lists affected packages in package order. `before` and `after` contain the minimum `distance` in edges and the exact shortest path `count`. An ID outside that dependency set has a null distance and zero paths. The `retained`, `lost` and `gained` fields count the intersection and the two set differences. All path counts are exact decimal strings. A route no longer shortest is lost from this set even if it still exists in the graph.

`routes.counts` partitions the union of dependency IDs by the first applicable state.

| State | Meaning |
| --- | --- |
| `added` or `removed` | A dependency in one selected graph only. |
| `shorter` or `longer` | The minimum distance changed. No shortest route is shared. |
| `rerouted` | Equal distances, with at least one path lost and one gained. Counts can be identical. |
| `expanded` or `reduced` | Equal distances. One shortest set strictly contains the other. |
| `unchanged` | Exactly the same shortest route set. |

For each changed dependency matching `--trace NAME`, `witnesses.rows` contains the first `lost` path in the old graph and the first `gained` path in the new graph, or null for the missing kind. Paths include the actual roots and use lexicographic package order. Both sections have `total`, `omitted` and `rows` and separate limits of 20 by default. Use `--limit all` to show every changed ID and all requested examples. Ordinary traces are complete even when the route examples are limited. They can still describe the same retained route in both graphs.

The algorithm takes breadth-first distances from each root and follows only edges that increase depth by one. It counts shared and side-specific prefixes separately at every package. A shared prefix stays shared only if the other side has the corresponding edge at the same depth. Once a prefix differs, extending it cannot produce an identical path. At most two states per ID per side are needed. First arrival in breadth-first order with sorted children supplies a deterministic witness. Counting uses linear graph work apart from arbitrary-precision arithmetic, report ordering and output size.

## Paging route changes

`path-diff BEFORE AFTER --root R --target SELECTOR` compares shortest paths to one exact dependency in the union of the two selected scopes. `--after-root` can change the later application. `--from-bundle` supplies both saved graphs and reuses their recorded roots if present. For single-root paging, a whole-file ZIP needs `--root`. A package reachable as a dependency on just one side is a valid target. Ambiguous target names require version or source qualifiers.

`--kind lost` (the default) lists earlier shortest routes missing from the later shortest set. `--kind gained` reverses the direction. `--kind retained` lists shared routes with the earlier root. Matching skips only the starting application ID. Every later package must match exactly, in order. A path can leave the shortest set while remaining traversable. A selected root counts as a target only when reached as a dependency of the other build.

- `before` and `after` include the selected `root`, shortest `distance` or null, and exact decimal-string `count`. `target` is the exact package ID. `state` uses the [route comparison categories](#shortest-route-comparisons).
- `lost`, `retained` and `gained` are exact decimal strings independent of the page. `changed` is true if either exclusive set is nonempty. `--exit-code` returns 1 in that case, even on a page past the end. An unrelated difference in the lockfiles leaves the status at 0.
- `paths` contains at most `limit` paths in package order (1–1000, default 10). `offset` and `next_offset` are decimal strings starting at zero. A null `next_offset` marks the end. The offset applies to the selected `kind` only. A valid offset past the end gives an empty page.
- Two breadth-first traversals find the minimum depths. Reverse depth order counts shortest suffixes and the subset shared at matching depths. Once a prefix diverges, a later rejoin cannot make it shared. An iterative walk subtracts whole matching subtree counts to reach the offset. Its index takes linear graph space, with arbitrary-precision integers for the counts. It materializes only the requested paths.

## Paired route targets

With `path-diff --target OLD --after-target NEW`, the two selectors resolve independently against their respective selected graphs. This works with saved comparisons, `--after-root` and `--consumers`. Both IDs must be present in their corresponding scopes. For a single-root comparison, each must be a dependency distinct from that side's root. Omit `--after-target` to keep the usual one-ID comparison, including a package present on just one side.

- The two terminal IDs represent the same position by explicit request. Selected application roots also match by position at the beginning of a route. All intervening IDs, including versions and source pins, must match exactly in order. Occurrences of either endpoint elsewhere in the graph keep their original identities.
- `target` is the earlier ID, `after_target` is the later ID and `target_changed` compares those exact identities. The last two fields are present only when `--after-target` was supplied. A name or source change alone at the paired endpoint leaves `changed` false and `--exit-code` at 0. Use ordinary `diff` to compare the full set of IDs.
- Lost and retained paths show earlier IDs, while gained paths use later IDs. Matching always precedes source aliasing. The pairing is local to this query and makes no inference about compatibility or package lineage.

## Consumer route comparisons

`path-diff BEFORE AFTER --target ID --consumers MODE` compares the shortest routes from each consumer reaching a single package. The selected target must appear in at least one scope. It can have no consumers on either side. `MODE` is `all`, `local` or `entries` with the [reverse route selection rules](#reverse-route-pages). Apply the filter independently in each build. A consumer leaving the entry set loses its entry-mode routes even when its links stay in place.

- Without explicit or saved roots, compare whole files and align exact starting IDs. With roots, compare the selected applications in a separate first row if either is an eligible consumer. Then compare the remaining starting points by exact package ID in canonical order. An application used deeper in the opposite build keeps its own identity. In every mode a target cannot start a route to itself.
- `before` and `after` give `root`, `target_in_scope`, `consumer_count` and exact decimal-string path `count`. `consumers` gives `origins`, `total` aligned rows, `changed` row count, `states` by [route category](#shortest-route-comparisons) and `rows`. A row records `selected_root`, `state`, `lost`, `retained`, `gained`, and `before` and `after` points with `package`, `distance` and `count`. A missing or ineligible side is null. Each row's `offset` is the first position in the selected route set, or null when no such paths start here.
- `--kind` chooses the route set. Lost and retained routes use the earlier IDs and gained routes use the later ones. The order within a row is lexicographic by package ID. `--offset` skips across rows and `--limit` bounds paths. `--paths-only` keeps counts and the requested page while omitting `consumers.rows`. The same paths can appear as suffixes of other consumers' routes because starting IDs differ.
- Top-level `lost`, `retained` and `gained` sum all consumer routes. `changed` and `--exit-code` refer to any difference in these selected route sets, including outside the page. Routes that become longer than the new minimum may still exist in the lockfile.
- Reverse traversals compute distances and counts once per target and side. The overlap calculation follows equal-depth suffixes over shared links. Cumulative route counts select a consumer by binary search. Iterative traversal skips earlier branches within that consumer. This avoids enumerating the preceding paths and keeps the index linear in graph size, apart from integer precision.

## Upstream impact

`diff --impact` keeps the ordinary counts, `changed` and exit status. Its `impact` object replaces the detailed change lists. Select one detailed comparison view or `--summary` per invocation. Markdown and JSON both support this view. The result describes reachability in the recorded graphs. It predicts neither compilation nor runtime behavior.

Each of `impact.before` and `impact.after` partitions its own package set. The three counts `sites.total`, `consumers.total` and `unaffected` sum to the snapshot size.

| Group | Meaning |
| --- | --- |
| `sites` | A package visible on only one side, an exact ID with changed checksum text, or a package whose direct dependency set changed. |
| `consumers` | Other IDs with a path to a site without passing back through the selected root. |
| `unaffected` | Count of remaining IDs in this scope. |

A site's `reasons` list uses `added` or `removed` for a file-level change, `entered_scope` or `left_scope` for an ID present elsewhere in the other snapshot. Retained sites can have `checksum`, `dependencies` or both. An edited outgoing edge marks the parent on both sides. A child gaining or losing a parent is not a site for that reason alone.

`root_changed` compares selected root IDs. If both are present as selectors and neither occurs in the opposite scope, `roots_aligned` is true. Compare them as one position, including references back to that position. A root version bump alone then changes the exact diff with no dependency sites. If either ID survives in the opposite scope, compare every ID exactly. Merely switching roots within the same strongly connected component cannot create edited edges. Whole-file comparisons always use exact IDs.

A reverse breadth-first search from all sites marks each consumer once. The search stops at the selected root, which may itself be a consumer or site. For each consumer the report stores `distance` in edges, `next` for the first hop and `site` for the nearest change. Break ties by choosing the first eligible child in package order at each step. The resulting shortest paths use only edges from that side. With all rows included these links reconstruct paths without repeating long chains for every consumer.

The `witnesses` section expands one such `path` for the root and each traced ID that reaches a site. A site itself has a one-package path. Each witness includes the terminal reasons. Sections use separate `total`, `omitted` and `rows` fields, with the root first and other IDs in package order. `--limit` applies to each section and each side separately. Its default is 20 rows and `all` sets `impact.limit` to null. The standard name traces still include unaffected packages.

## Duplicate overlaps by branch

`diff BEFORE AFTER --root APP --coexistence` compares each direct dependency's reachable package IDs, grouped by package name. A [saved comparison](#saved-comparisons) can supply the root pair. The view uses the [same branch alignment](#direct-branch-comparisons) as `--by-branch`. Returning through the application never adds another first hop. A direct branch counts itself. A root self-loop contributes no branch.

Within `coexistence`, `names` counts distinct package names with an overlap on either side. `changed_names` counts those with at least one changed pair. These two groups count **pairs of a branch and a package name**. One pair can contribute to both.

| Group | When a pair counts |
| --- | --- |
| `multi_version` | At least two distinct versions of the name are reachable from that branch. |
| `source_twins` | At least one version of the name is reachable from that branch under multiple sources. Local counts as a source. |

Each group includes `before`, `after`, `gained`, `lost` and `retained`. The last value counts pairs with the corresponding overlap on both sides, even if the individual versions changed. A name globally present at two versions can have zero overlapping branches.

`changes` has `total`, `rows` and `omitted`. A row requires an overlap in at least one build and different sets of exact reached IDs. The row includes the `name`, branch `match`, `ambiguous` flag and the two overlap transitions (`gained`, `lost`, `retained` or `none`). Each side records the exact `branch` and the reached `packages`, `versions` and `source_twins` version list. A null side means the direct branch is missing. An existing branch with no IDs of this name has an empty list. A branch ID upgrade alone does not change its reachable IDs for an unrelated name.

- `--trace NAME` adds `witnesses.before` and `witnesses.after` for the changed pairs of that name. Each lists a shortest path through the specified branch for each reached ID, including retained variants. These paths may be longer than the application's shortest route.
- `--limit` bounds the change rows and each side's paths independently (20 by default, `all` for every row). Totals include omitted rows. `--exit-code` still tests the entire selected comparison.
- The implementation propagates first-hop bit sets through strongly connected components. Repeated bits across versions identify multiple versions. Repeated bits within a single version identify multiple sources. Comparing exact ID membership isolates changed pairs before the display limit is applied.

## Direct branch comparisons

`diff --by-branch --root NAME` compares which direct edges bring each exact dependency into scope. Use `--after-root` for a different selector in the second file. The command keeps the normal top-level diff counts and puts the breakdown in `by_branch`. This mode is an alternative to `--review` or `--summary`. It supports `--markdown`, `--json`, `--alias-sources` and `--exit-code`.

The `before` and `after` numbers count distinct reachable IDs excluding each selected root. Each non-self direct edge defines one branch, using the [footprint rules](#direct-dependency-footprints). Match exact branch IDs first. When a name has exactly one direct ID per snapshot and those IDs differ, the report aligns them as `unique_name`. This is a display convention. The lockfiles do not establish that one ID replaced the other.

For names with multiple direct variants, unmatched IDs stay separate as `removed` or `added`. If variants remain present under that name on both sides, `ambiguous` marks unpaired branches and the affected package rows. Even a single unmatched ID left on each side after exact matching stays unpaired.

Each `branches` row gives its `before` and `after` IDs, `match`, `ambiguous`, footprint sizes (`before_total` and `after_total`), exclusive counts (`before_exclusive` and `after_exclusive`), and exact counts `gained` and `lost` within that branch. Branches overlap, so adding their sizes may exceed the distinct dependency count.

The `counts` object partitions the union of the two dependency sets. An ID found on only one side is `added` or `removed`. For a retained ID, use the following rules in order.

| State | Test |
| --- | --- |
| `unchanged` | Both snapshots have the same exact first hops. |
| `identity_only` | The raw IDs differ but their aligned first-hop sets agree. |
| `moved` | The aligned sets have no branch in common. |
| `coverage_changed` | They keep at least one branch in common and differ elsewhere. |

`changes.rows` lists changed IDs with the original direct packages in `before` and `after`. The order is moved, coverage changed, added, removed and identity only. Each group uses package order. `changes.total` and `changes.omitted` describe the list before and after `--limit` (default 20 or `all`). Every direct branch remains in the totals.

Each `--trace NAME` also requests shortest witnesses through each contributing branch of changed IDs with that name. The `witnesses.before` and `witnesses.after` objects give `total`, `paths` and `omitted`. Each side has a separate path budget equal to `--limit` and considers changes even outside the visible rows. The standard `traces` field remains available for unchanged IDs and out-of-scope cases. A first-hop change can occur with constant dependency counts. Equally, an internal edge can change without changing first hops. The overall `changed` flag and exit status still use the full comparison.

## First-hop queries

`why FILE TARGET --branches` lists all direct dependencies that can reach the target without returning to the root. It implies `--count` for the normal shortest-path page. The `branches` object counts surviving non-self first hops in `total` and contributing first hops in `reaching`. Its `rows` are ordered by distance, then package order. Each row has a `branch` ID, the best `distance` in edges from the root through that branch, a decimal `shortest_count` at that branch's own minimum, and `extra_hops` above the global minimum. Only rows with zero extra hops contribute to the global shortest count. For a target equal to the root, the one zero-edge path uses no branch.

`--via SELECTOR` selects a direct dependency other than the root and requires it as the first hop. This can disambiguate the target name within the selected branch. The target selector is resolved in the original graph before exclusions. A known target outside the branch can still be named and will have no route through this first hop. The root itself cannot be a target with `--via`.

User exclusions apply first. Excluding the selected first hop or its direct edge is an input error. After exclusions the `branches` statistics and `unrestricted_distance` still refer to all surviving root edges. The `via` field names the chosen package. Its selection restricts `paths`, `distance`, `required_by`, `shortest_count`, offsets and `mandatory`. Sibling dependencies can still appear deeper in the route. A branch with no path has a null distance and, when requested, count zero.

Branch statistics use one reverse breadth-first traversal with the root excluded. The algorithm adds the counts from neighbors one step closer to the target. This permits comparison of longer first hops without enumerating their paths. To select one branch, remove only the other outgoing edges of the root from the in-memory graph.

## Longer route search

`why --alternatives` returns simple paths in increasing edge count, breaking ties by the sequence of package IDs in package order. A simple path never repeats a vertex. The shortest distance still appears in `distance`, with null for an unreachable target. `shortest_count` is the exact decimal number of **shortest** paths only. `paths` can now contain longer routes. To find each one's length, subtract one from its number of packages.

`--max-extra-hops N` includes paths no more than N edges longer than the shortest surviving path. The default has no hop bound. Zero keeps only shortest paths. `--limit` still applies, with 20 rows by default and a maximum of 1,000. `truncated` means more paths satisfy the hop bound. JSON sets `alternatives` to true and `max_extra_hops` to the requested integer or null. Offset paging is available only in the [shortest-path mode](#indexed-shortest-paths).

Exclusions and `--via` first determine the graph. The hop allowance then starts at its minimum depth. `--mandatory` still reports what every route uses, including those outside the listed lengths. For a target equal to the selected root there is only the zero-edge path. A small limit can be filled entirely by shortest paths.

### How alternatives are bounded

When the exact shortest count exceeds the limit, use the regular shortest-path iterator. Otherwise, start with the first shortest route. Each pending group has a fixed prefix and a set of forbidden next hops. After taking the best path in a group, partition the remaining paths by their first deviation from that path. These subgroups are disjoint. For each deviation, a sorted breadth-first search finds the least permitted suffix while blocking vertices earlier in the prefix. Original reverse distances are lower bounds for pruning.

Only the best pending paths needed to fill the remaining rows and detect one extra eligible path are retained. A discarded subgroup cannot contain an earlier path than its own best path. Spur searches can be costly on long, highly connected graphs. With K displayed paths and V and E scoped vertices and edges, at most (K + 1) × V searches are needed, each visiting at most the scoped graph. Sorting and candidate comparisons add work. Intermediate graph data and retained paths use O(V + E + KV) storage. Tight limits and hop allowances help with large inputs.

## Indexed shortest paths

`why --count` adds the exact number of shortest paths to its ordinary output. `--offset N` implies counting and skips the first N paths, starting at zero. `--limit` controls the number returned from that point, up to 1,000. The order is the normal traversal order, choosing the next neighbor by package order at each step.

In JSON, `shortest_count`, `offset` and a non-null `next_offset` are decimal strings to preserve precision in clients with limited numeric ranges. The next offset is null when no later page exists. `truncated` tells whether more paths follow this page. An offset at or beyond the total yields an empty page with the original distance. An unreachable target instead has a null distance and a count of zero. A route from a package to itself has distance zero and count one. Exclusions apply before counting. `--mandatory` remains independent of pagination.

The algorithm assigns one suffix to the target. Working outward in reverse breadth-first order, each package on a shortest route gets the sum of the counts of its neighbors one step closer to the target. A neighbor's count is the size of the contiguous block of paths that begin with that choice. Skip the block by subtracting its size or descend into it if the offset lies inside. This avoids enumerating earlier pages. Computing the counts requires one pass over the shortest-path subgraph. Larger counts need wider integers, and producing a page still costs at least the size of its paths.
