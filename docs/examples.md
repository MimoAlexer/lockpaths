# Lockpaths walkthroughs

Run these examples from the unpacked source directory with Python 3.11 or later. The [quick start](../README.md) also shows how to build a portable command.

## Try the portable demo

```sh
python3 -m lockpaths demo
python3 -m lockpaths demo --list
python3 -m lockpaths demo --json --alias-sources
python3 -m lockpaths demo --emit before
```

`demo` runs the dependency list, reverse paths, duplicate explanations and a summary comparison for the synthetic `before` and `after` builds. The same samples are embedded in the single-file application. Run `demo --list` to find their names. `demo --emit NAME` writes the original TOML bytes to standard output.

After running the [build command](../README.md#run-against-your-own-lockfile), set a short command for the current POSIX shell session. Start in the source directory. The first line records an absolute path. You can then change directories and keep using the function.

```sh
lockpaths_app="$PWD/dist/lockpaths-1.69.0.pyz"
run_lockpaths() {
    python3 -I -S "$lockpaths_app" "$@"
}
run_lockpaths demo --emit branches | run_lockpaths duplicates - --root app --explain --alias-sources
```

The same portable file works with Python 3.11 or later. On Windows, invoke it with `py -3` followed by the quoted path to the `.pyz` and your arguments. The app reads the embedded samples without a checkout or installation.

## Install the optional wheel

The [build command](../README.md#run-against-your-own-lockfile) also writes an installable wheel. It contains the same package code and synthetic examples as the `.pyz`. For a local installation, run these commands from the source directory in a POSIX shell with Python 3.11 or newer and bundled pip.

```sh
python3 -m venv .venv
.venv/bin/python -m pip --disable-pip-version-check install --no-index --no-deps dist/lockpaths-1.69.0-py3-none-any.whl
.venv/bin/lockpaths demo --alias-sources
.venv/bin/lockpaths why examples/before.lock codec@1.0.0 --root app --count
```

With that virtual environment active, use `lockpaths` directly. For Windows installations the equivalent paths use `.venv\Scripts\python.exe` and `.venv\Scripts\lockpaths.exe`. If your Python distribution omits pip or virtual environment support, run `python3 dist/lockpaths-1.69.0.pyz demo`.

The following optional check builds its own temporary environment using bundled `ensurepip`. It installs only the named local wheel, disables package indexes and dependency downloads, and runs the command outside the source tree. Use it only with trusted archives.

```sh
python3 tools/smoke_release.py dist/lockpaths-1.69.0.zip --app dist/lockpaths-1.69.0.pyz --wheel dist/lockpaths-1.69.0-py3-none-any.whl
```

## Choose the right package

A selector can be `NAME`, `NAME@VERSION` or `NAME@VERSION::SOURCE`. Omit the version when the name and source are unique. Use `::local` for a source-less package. Quote selectors with shell metacharacters. Ambiguous selectors list matching full IDs.

```sh
python3 -m lockpaths roots examples/workspace.lock
python3 -m lockpaths deps examples/workspace.lock --root plugin
python3 -m lockpaths why examples/workspace.lock "bridge@1.0.0::local" --root plugin
python3 -m lockpaths why examples/workspace.lock "bridge@1.0.0::registry+https://packages.invalid/index" --root editor
python3 -m lockpaths duplicates examples/workspace.lock --json
```

The workspace example contains two local entry points. Only `plugin` uses both sources of `bridge@1.0.0`. The two sources represent one version and two distinct package IDs.

For `deps`, `footprint`, `why` and `simulate`, an explicit `--root` is always accepted when it identifies one package. Otherwise Lockpaths uses a legacy `[root]` entry, a single local package with no incoming edges, or the only local package in a cycle. If that fails, choose a root explicitly. Automatic selection is a heuristic. A lockfile alone cannot identify workspace membership.

## Read a snapshot from standard input

In a POSIX shell or Windows Command Prompt, redirect a lockfile into any one file position.

```sh
python3 -m lockpaths why - codec@1.0.0 --root app < examples/before.lock
python3 -m lockpaths diff examples/before.lock - --root app --summary --json < examples/after.lock
python3 -m lockpaths history examples/before.lock - examples/after.lock --root app --summary < examples/trial.lock
```

The first example produces the same paths as the [quick start](../README.md). The second reads the newer build from the input stream. The last places the input stream between two files. End the stream after one complete UTF-8 lockfile. Lockpaths reads the entire snapshot before producing a report. Each command can read standard input once. Use an absolute path for a literal file named `-`.

A comparison reports which side failed to resolve a selector. The history report numbers inputs starting at 1 and uses `<stdin>` as the filename of the piped snapshot. The `workspace` command takes several roots. Other commands that accept a root take one `--root`, and `diff` permits one additional `--after-root`.

## Explain duplicate versions

```sh
python3 -m lockpaths duplicates examples/branches.lock --root app --name codec --alias-sources --explain
python3 -m lockpaths duplicates examples/branches.lock --root app --explain --limit 1 --json
python3 -m lockpaths duplicates examples/workspace.lock --root plugin --explain --name bridge
```

The first command finds three IDs under one name. Both versions of `codec` are reachable through `tools`, even though the two shorter paths use `alpha` and `beta`. The `alpha` branch also reaches two sources at version 1.0.0.

```text
Scope: app@1.0.0 | 8 packages
Names: codec
Names with multiple versions: 1 | versions with multiple sources: 1
codec (3 package IDs)
  codec@1.0.0::git+source-1  transitive via alpha@1.0.0
    app@1.0.0 -> alpha@1.0.0 -> codec@1.0.0::git+source-1
  codec@1.0.0::registry+source-1  transitive via alpha@1.0.0, tools@1.0.0
    app@1.0.0 -> alpha@1.0.0 -> codec@1.0.0::registry+source-1
  codec@2.0.0  transitive via beta@1.0.0, tools@1.0.0
    app@1.0.0 -> beta@1.0.0 -> codec@2.0.0
  alpha@1.0.0 reaches multiple sources of 1.0.0
  tools@1.0.0 reaches versions 1.0.0, 2.0.0
```

The second example limits expanded paths while preserving all contributing branches. The third shows a single version of `bridge` from two sources. Explanations need a selected `--root`. Repeat `--name NAME` to filter the groups. For a separate witness through each branch of one ID, use [footprint with a target](#measure-each-direct-dependency).

## Get the shape of a lockfile

```sh
python3 -m lockpaths stats examples/cycles.lock
python3 -m lockpaths stats examples/cycles.lock --root app --top 2
python3 -m lockpaths stats examples/before.lock --root app --json
```

The first command reports three disconnected groups. The second examines the five packages reachable from `app`. Four belong to cyclic groups. The report gives a closed route through each group and shows which packages have the most direct dependents and dependencies.

A rooted overview also reports counts by minimum depth and one shortest path to a farthest package. See [topology statistics](reports.md#topology-statistics) for the exact definitions.

## Put dependencies first

In this example, both `capture` and `export` depend on a parser. The parser and lexer require each other, so their group occupies a single layer. The independent `theme` package has a self-loop.

```sh
python3 -m lockpaths order examples/layers.lock --root album --target theme
```

```text
Dependency order | album@1.0.0
7 packages | 6 groups | 4 layers | widest layer 2
Longest chains 2 | critical groups 5 | mandatory groups 3
2 cyclic groups have no internal dependency order.
Layer 1
  #2  bytes@1.0.0 | on every longest chain
  #6  theme@1.0.0 | cycle | slack 2
Layer 2
  #5  lexer@1.0.0, parser@1.0.0 | cycle | on every longest chain
Layer 3
  #3  capture@1.0.0 | on 1 of 2 longest chains
  #4  export@1.0.0 | on 1 of 2 longest chains
Layer 4
  #1  album@1.0.0 | on every longest chain
One longest chain, dependencies first
  #2 -> #5 -> #3 -> #1
theme@1.0.0 | group #6 | earliest 1 | latest 3 | slack 2
  On 0 of 2 longest chains in scope
  Longest through this group | length 2 | count 1
  #6 -> #1
```

Both longest chains start at `bytes` and end at `album`. They differ at layer 3. The `theme` group could occupy layer 1, 2 or 3 without making the four-layer ordering longer. Slack measures that freedom in whole layers. Cargo can make different scheduling choices based on features, targets and build scripts.

```sh
python3 -m lockpaths order examples/layers.lock --layer 3
python3 -m lockpaths order examples/layers.lock --critical --target parser --json
python3 -m lockpaths order examples/cycles.lock --root app --summary
```

Use [the layer definitions](reports.md#dependency-order) when joining group IDs. They identify components within this report. Numeric IDs in the package tables have a different scope.

### Page through longest chains

In the album example, ask for just the first chain. The last section lists every group on the page. Group 5 includes both the lexer and the parser because they depend on each other.

```sh
python3 -m lockpaths order examples/layers.lock --root album --chains --limit 1
```

```text
Dependency order | album@1.0.0
7 packages | 6 groups | 4 layers | widest layer 2
Longest chains 2 | critical groups 5 | mandatory groups 3
2 cyclic groups have no internal dependency order.
Longest chains, dependencies first | length 4 | showing 1 of 2 | offset 0
  #2 -> #5 -> #3 -> #1
Next page with --offset 1
Groups on this page
  #1  album@1.0.0
  #2  bytes@1.0.0
  #3  capture@1.0.0
  #5  lexer@1.0.0, parser@1.0.0 | cycle
```

The next chain goes through `export` at group 4. Selecting `theme` instead asks for the best chain that includes group 6. That chain contains two groups, `theme` followed by `album`. It counts even though it falls two layers short of the longest chains in the whole graph.

```sh
python3 -m lockpaths order examples/layers.lock --root album --chains --offset 1 --limit 1
python3 -m lockpaths order examples/layers.lock --target theme --chains
python3 -m lockpaths order examples/layers.lock --target parser --chains --json
```

For large selections, copy `next_offset` as a string and stop when it is null. Keep the same lockfile, root and target while paging. [See the ordering rules](reports.md#longest-chain-pages).

### Draw dependency layers

```sh
python3 -m lockpaths order examples/layers.lock --root album --diagram
python3 -m lockpaths order examples/layers.lock --target parser --diagram --hide-context
python3 -m lockpaths order examples/layers.lock --target theme --diagram --hide-context --json
```

![The bytes group feeds a parser and lexer cycle. Capture and export each appear on one of two longest chains. A dashed shortcut goes from bytes straight to album.](layers.svg)

Read left to right. The arrow from `bytes` to group 5 represents two package links. Both `lexer` and `parser` depend on `bytes`. They form one cyclic group, so crossing that boundary counts once per chain. The direct link from `bytes` to `album` is a shortcut. Both endpoints are on every longest chain and the shortcut is on none.

The last command selects `theme`. It leaves just two groups and one arrow, from `theme` to `album`. [See the diagram fields and rendering commands](graphs.md#dependency-layer-diagrams).

## Compare dependency order

The second album release sends `export` through the theme instead of the parser. Both releases have four layers and two longest chains. Did they keep both chains?

```sh
python3 -m lockpaths diff examples/layers.lock examples/layers-next.lock --root album --order --limit 1
```

```text
Before: album@1.0.0 | 7 packages, 12 edges
After: album@1.1.0 | 7 packages, 12 edges
Packages (-1, +1) | edges (-6, +6)
Version sets changed: 1 | roles: 0 | checksums: 0
Dependency order | layers 4 -> 4 | groups 6 -> 6 | longest chains 2 -> 2
Longest chains lost 1 | retained 1 | gained 1
The selected roots share a position in the order comparison.
Package positions | later 1 | adjusted 2 | unchanged 4
Changed positions
  lexer@1.0.0 | adjusted (chain count, on every chain) | layer 2, slack 0, cycle of 2, 2 chains (all) -> layer 2, slack 0, cycle of 2, 1 chain
2 more rows (use --limit all)
```

Only the `capture` chain survived. The parser and lexer still form one group in layer 2, but now that group lies on just one longest chain. The theme moved from layer 1 to layer 2 and lost its self-loop. `export` remained in layer 3. Tracing it shows one chain lost, none retained and one gained.

```sh
python3 -m lockpaths diff examples/layers.lock examples/layers-next.lock --root album --order --trace export
python3 -m lockpaths diff examples/layers.lock examples/layers-next.lock --root album --order --trace parser --markdown
python3 -m lockpaths diff examples/layers.lock examples/layers-next.lock --order --limit all --json
```

The last command compares whole files. Without selected roots, the two versions of `album` count as distinct packages. Every longest chain ends at the changed package, so none survive that comparison. See [root matching and order changes](reports.md#dependency-order-comparisons).

## Page through changed longest chains

Use `chain-diff` after [comparing dependency order](#compare-dependency-order) to see which exact group chains changed. The default selection is lost chains.

```sh
python3 -m lockpaths chain-diff examples/layers.lock examples/layers-next.lock --root album
```

```text
Before | album@1.0.0 | 4 layers | longest chains 2
After | album@1.1.0 | 4 layers | longest chains 2
Lost 1 | retained 1 | gained 1
Selected roots share a position when comparing groups.
Lost chains
Group IDs from before | length 4 | showing 1 of 1 | offset 0
  #2 -> #5 -> #4 -> #1
Groups on this page
  #1  album@1.0.0 | layer 4 | after #1
  #2  bytes@1.0.0 | layer 1 | after #2
  #4  export@1.0.0 | layer 3 | after #4
  #5 (cycle)  lexer@1.0.0, parser@1.0.0 | layer 2 | after #5
```

Every group still has a matching group in the later build. The link between the parser cycle and `export` disappeared. The gained chain replaces the parser cycle with `theme`. The retained chain goes through `capture`.

```sh
python3 -m lockpaths chain-diff examples/layers.lock examples/layers-next.lock --root album --kind gained --markdown
python3 -m lockpaths chain-diff examples/layers.lock examples/layers-next.lock --root album --kind retained --json
python3 -m lockpaths chain-diff examples/layers.lock examples/layers-next.lock --limit 1 --offset 1
```

The final command omits `--root`, so both chains ending at the earlier version of `album` count as lost. It jumps to the second one. [See the page format](reports.md#paging-longest-chain-changes) for group matching, empty pages and exit status.

## Explain why a chain changed

A lost longest chain can still exist. In this pair `capture` gains a `buffer` prerequisite. Both earlier chains remain valid, but the new path through `buffer` is one group longer.

```sh
python3 -m lockpaths chain-diff examples/layers.lock examples/layers-extended.lock --root album --explain --limit 1
```

```text
Before | album@1.0.0 | 4 layers | longest chains 2
After | album@1.0.0 | 5 layers | longest chains 1
Lost 2 | retained 0 | gained 1
Lost chains
Group IDs from before | length 4 | showing 1 of 2 | offset 0
  #2 -> #5 -> #3 -> #1
    This sequence is present in the second build. Its longest chains have 1 more group.
Next page with --offset 1
Groups on this page
  #1  album@1.0.0 | layer 4 | after #1
  #2  bytes@1.0.0 | layer 1 | after #3
  #3  capture@1.0.0 | layer 3 | after #4
  #5 (cycle)  lexer@1.0.0, parser@1.0.0 | layer 2 | after #6
```

Reverse the question with `--kind gained` to see which group contains the new prerequisite. In the rerouted example, `export` changes which group it depends on, and the explanation identifies the missing link. Group numbers are local to each build.

```sh
python3 -m lockpaths chain-diff examples/layers.lock examples/layers-extended.lock --root album --kind gained --explain --json
python3 -m lockpaths chain-diff examples/layers.lock examples/layers-next.lock --root album --explain --markdown
python3 -m lockpaths chain-diff examples/layers.lock examples/layers-next.lock --root album --kind retained --explain
```

See the [explanation fields](reports.md#longest-chain-explanations) for split or merged cycles.

## Explain cycles through one package

The synthetic editor has four direct dependencies. Three of them eventually lead back to the editor. A cycle must return to its starting package after at least one link.

```sh
python3 -m lockpaths cycle examples/return.lock editor --branches --mandatory --alternatives
python3 -m lockpaths cycle examples/return.lock editor --offset 1 --limit 1
python3 -m lockpaths cycle examples/return.lock editor --via filter --mandatory
python3 -m lockpaths cycle examples/return.lock editor --avoid-edge dispatch editor
python3 -m lockpaths cycle examples/cycles-next.lock sink --alternatives --mandatory
```

Two shortest cycles have length three, through `capture` and `preview`. Adding longer alternatives reveals two more cycles of lengths four and five. All four go through `dispatch` and its link back to `editor`. Omitting that link eliminates every cycle through the editor. The separate loop between `filter` and `render` still exists.

The second command selects just the cycle through `preview`. The third restricts the first hop to `filter`, so its mandatory packages apply only to that branch. The last command shows a self-loop with two longer alternatives. Removing the self-loop alone would leave both alternatives. See [cycle path fields](reports.md#cycles-through-a-package) for details.

## Draw cycles through a package

```sh
python3 -m lockpaths cycle examples/return.lock editor --diagram
python3 -m lockpaths cycle examples/return.lock editor --diagram --via capture --json
python3 -m lockpaths cycle examples/return.lock editor --diagram --avoid-edge dispatch editor
```

![The editor returns through capture or preview in three links. A longer detour through filter and render also needs the purple dispatch-to-editor link.](returns.svg)

Each green link is used by one of the two shortest cycles. Both cycles and every longer return use the purple link. The first command emits DOT. See [cycle diagrams](graphs.md#cycle-diagrams) for optional rendering instructions.

Starting with `capture` leaves one shortest cycle. Its link to `dispatch` can still be bypassed by a longer route through `filter` and `render`. In the JSON for that link, `shortest_count` is `"1"` and `mandatory` is false. The third command simulates cutting the common return link. All six original package nodes stay in view, with no surviving return path.

## Separate independent cycles

```sh
python3 -m lockpaths cycle examples/cycle-cuts.lock editor --disjoint edges
python3 -m lockpaths cycle examples/cycle-cuts.lock editor --disjoint packages --limit 1 --json
python3 -m lockpaths cycle examples/cycle-cuts.lock editor --disjoint packages --avoid-edge editor editor
python3 -m lockpaths cycle examples/cycle-cuts.lock editor --avoid gate --avoid-edge editor editor
python3 -m lockpaths cycle examples/cycle-cuts.lock left --avoid gate --mandatory
```

The editor has three cycles that share no directed links. One is a self-loop and the other two both pass through `gate`. Requiring separate intermediate packages reduces the maximum to two. The second command prints one example and still gives the full cut. Omitting `gate` and the self-loop removes every return through `editor`.

The last example shows why the choice of anchor matters. Even without `gate`, `left` and `right` can still depend on each other. See [independent cycles](reports.md#independent-cycles) for the scope of this result.

## Compare dependency cycles

```sh
python3 -m lockpaths diff examples/cycles.lock examples/cycles-next.lock --cycles
python3 -m lockpaths diff examples/cycles.lock examples/cycles-next.lock --root app --cycles --trace b --markdown
python3 -m lockpaths diff examples/cycles.lock examples/cycles-next.lock --root test --cycles
python3 -m lockpaths diff examples/cycles-next.lock examples/cycles.lock --cycles --limit 1 --json
```

The two lockfiles have identical package IDs. In the first comparison, two cycle groups merge. The existing link from `c` to `sink` becomes cyclic because there is now a route back to `c`. A self-loop forms at `lonely`. The cycle between `lab` and `test` dissolves when `test` drops `lab`.

Focusing on `app` shows only the merge. Tracing `b` gives a shortest cycle through that dependency on each side. Initially `b` returns through `c`. In the second build it returns through `sink`.

With `test` as root, `lab` leaves the scope. The report distinguishes the lost reachability of `lab → test` from the removal of `test → lab`. The reverse comparison shows the matching split. See [cycle comparison fields](reports.md#cycle-comparisons) for matching, limits and exit codes.

## Measure each direct dependency

```sh
python3 -m lockpaths footprint examples/removal.lock --root app
python3 -m lockpaths footprint examples/removal.lock --target shared --summary
python3 -m lockpaths footprint examples/removal.lock --target leaf --summary --limit 1 --json
```

Six of the nine dependencies come through just one direct edge. The `plugin` branch has four exclusive packages, including `plugin` itself. Removing that one edge would disconnect all four. The direct edge to `shared` has zero exclusive packages. The other branches through `plugin` and `keep` still reach it.

```text
Direct dependency footprints of app@1.0.0
Distinct dependencies: 9 | exclusive 6 | shared 3
Exclusive IDs lose all routes if only that direct edge is removed.
  keep@1.0.0  total 5 | exclusive 2 | shared 3 | branch lost
  plugin@1.0.0  total 6 | exclusive 4 | shared 2 | branch lost
  shared@1.0.0  total 2 | exclusive 0 | shared 2 | branch retained
  util@1.0.0  total 2 | exclusive 0 | shared 2 | branch retained
Routes to shared@1.0.0 via 3 direct edges
  app@1.0.0 -> shared@1.0.0
  app@1.0.0 -> plugin@1.0.0 -> shared@1.0.0
  app@1.0.0 -> keep@1.0.0 -> bridge@1.0.0 -> shared@1.0.0
```

`--target` gives one shortest path for **each** contributing direct edge. The last example prints one of four paths to `leaf` and preserves all four branch IDs in JSON. Use [removal simulation](#simulate-removing-a-dependency) for a combination of changes. See the [footprint fields](reports.md#direct-dependency-footprints) for counting rules.

## Preserve reachability with fewer direct links

`footprint` checks the contribution of one branch at a time. `cover` asks which direct links can preserve the entire reachable set **together**. This is a graph experiment. A Rust program may need a direct crate import even if the crate is reachable via another dependency.

```sh
python3 -m lockpaths cover examples/cover.lock --root app --target canvas
```

```text
Reachability cover of app@1.0.0 | 7 dependencies
Minimum 3 of 7 direct links | minimum plans 4
Required 1 | interchangeable 4 | already covered 2
One minimum selection
  canvas@1.0.0, engine@1.0.0, image@1.0.0
  #1  choose one of  canvas@1.0.0, draw@1.0.0
  #2  require  engine@1.0.0
  #3  choose one of  image@1.0.0, ink@1.0.0
Already reachable without these direct links
  app@1.0.0, shared@1.0.0
Target canvas@1.0.0 | choice
  Direct link used in 2 of 4 minimum plans
  app@1.0.0 -> canvas@1.0.0
With draw@1.0.0 selected instead
  app@1.0.0 -> draw@1.0.0 -> canvas@1.0.0
Reachability only. A build may still need every direct dependency.
```

Exactly one entry to each pair suffices. The graph also needs the direct link to `engine`. Try the four omitted edges together in `simulate`. All eight package IDs remain, including `app`. The direct link count in `cover` includes the root self-link. The direct dependency count in `simulate` excludes the root itself.

```sh
python3 -m lockpaths simulate examples/cover.lock --root app --avoid-edge app app --avoid-edge app draw --avoid-edge app ink --avoid-edge app shared
python3 -m lockpaths cover examples/cover.lock --root app --summary --target tile --json
python3 -m lockpaths cover examples/workspace.lock --root plugin --alias-sources
```

The [cover fields and proof](reports.md#minimum-direct-link-covers) explain how to read choice groups and paths.

## Read a tree in the terminal

```sh
python3 -m lockpaths tree examples/detours.lock
python3 -m lockpaths tree examples/consumers.lock --invert wire@1.0.0 --ascii
python3 -m lockpaths tree examples/before.lock --depth 1 --limit 8 --json
```

The first example contains a cycle and several routes to the same package.

```text
app@1.0.0
└── gateway@1.0.0
    ├── bulk@1.0.0
    │   └── adapter@1.0.0
    │       ├── bulk@1.0.0 [cycle]
    │       └── wire@1.0.0 [shared]
    └── fast@1.0.0
        └── wire@1.0.0
            ├── shim@1.0.0
            │   └── sink@1.0.0 [shared]
            └── sink@1.0.0
```

Each package expands under one shortest route. A shared reference may appear earlier than that expansion. A cycle marker points to a package already on the same branch. Reverse trees show consumers. Add `--root` to restrict them to a particular application's dependencies.

The default display stops at depth 20 or 2,000 rows. Use `--depth all --limit all` for a complete tree. Truncated reports count omitted links and unseen packages. See [tree reports](reports.md#tree-reports) for JSON fields.

## Compare several applications

```sh
python3 -m lockpaths workspace examples/suite.lock --root desktop --root server --root worker --trace codec
python3 -m lockpaths workspace examples/suite.lock --root desktop --root server --root worker --summary --json
```

The three applications use nine distinct dependency IDs. Two are common to all three, three are shared by some of them and four are exclusive to one. The `store` row reads `D  T  D` because the desktop and worker depend on it directly, while the server reaches it through `engine`. The codec trace shows that desktop pulls in both versions, server uses version 2 and worker uses version 1.

Repeat `--root` for the packages you want to compare. `--trace NAME` adds one shortest path per matching ID and root. This works even for selected packages that are also dependencies of each other. [Workspace report fields](reports.md#workspace-comparison) explain the grouping.

## Compare applications across builds

```sh
python3 -m lockpaths workspace-diff examples/split-before.lock examples/split-after.lock --root app --root exporter --summary
python3 -m lockpaths workspace-diff examples/split-before.lock examples/split-after.lock --root app --root exporter --trace codec --limit 3
```

```text
Applications changed: 2 of 2 | distinct dependencies 5 -> 5
  [0] app@1.0.0  (changed)
    1 direct, 3 transitive, 4 edges -> 1 direct, 2 transitive, 3 edges
    dependencies -3 +2 | roles 0 | edges -3 +2 | checksums 0
  [1] exporter@1.0.0  (changed)
    1 direct, 0 transitive, 1 edges -> 2 direct, 0 transitive, 2 edges
    dependencies -1 +2 | roles 0 | edges -1 +2 | checksums 0
Added 1 | removed 1 | moved 3 | coverage changed 0 | links changed 8
Same users | roles changed 0 | checksum only 0 | unchanged 1
```

The combined set stays at five dependencies. The detailed report shows that the two codec versions swap applications. `codec@1.0.0` changes from `T[0]`, transitive in the app, to `D[1]`, direct in the exporter. The trace shows the actual routes. `spell` also moves, `old-map` leaves both scopes and `mapper` enters the app.

Use `--pair OLD NEW` when a root changed names or needs different selectors. Use `--removed-root` or `--added-root` for a one-sided selection. The numbers in brackets follow your option order.

```sh
python3 -m lockpaths workspace-diff examples/suite.lock examples/suite-next.lock --pair desktop client --root server --removed-root worker --added-root importer --trace store --summary
python3 -m lockpaths workspace-diff examples/suite.lock examples/suite-next.lock --pair desktop client --root server --removed-root worker --added-root importer --limit all --json --alias-sources
```

Here `desktop` becomes `client` and stops depending on `store` directly. It still reaches `store` through `engine`. The server's graph stays the same. An edit in the unselected documentation tool has no effect. [Workspace change fields](reports.md#workspace-changes) describe how the per-application and combined counts relate.

### Save a workspace review

```sh
python3 -m lockpaths workspace-diff examples/suite.lock examples/suite-next.lock --pair desktop client --root server --removed-root worker --added-root importer --trace store --alias-sources --markdown
```

Append `> workspace-review.md` to save the output in a new file. The [bundled review](workspace-review.md) shows the application IDs used in the dependency and link tables. Use `--limit 5` for a short sample from each change list. With `--summary`, the application tables and complete traces remain, and the dependency and link tables are omitted.

## Inspect package origins

```sh
python3 -m lockpaths sources examples/sources.lock --root app --alias-sources
python3 -m lockpaths sources examples/sources.lock --summary --json
python3 -m lockpaths diff examples/before.lock examples/after.lock --root app --summary --trace stamp --alias-sources
```

The first command counts seven packages across five exact source identifiers. Eight of the ten package edges cross a source boundary. `model` comes from the local project and a registry. `service` uses two Git revisions of one branch. Both names span sources at a single version.

Any report can use `--alias-sources` to replace recorded source strings with short, numbered labels. A comparison assigns one consistent set of labels to both snapshots. They can change in later invocations. Use original source strings in selectors. Aliases are a display convenience. Names, versions, checksums and other output can still identify the project. See [source reporting](reports.md#source-reporting).

## Find every consumer across a workspace

```sh
python3 -m lockpaths impact examples/consumers.lock wire@1.0.0
python3 -m lockpaths impact examples/consumers.lock wire --root viewer
python3 -m lockpaths impact examples/consumers.lock wire@1.0.0 --limit 1 --json
```

The first command finds two direct consumers (`adapter` and `packet`) and two transitive consumers (`collector` and `viewer`). Three of the four are local. Each local consumer gets one shortest path, even when it can reach the target by several routes. The `--limit` option caps the number of paths, keeping every consumer in the list. JSON also gives the next hop for each consumer.

For `impact` and `why`, a root can disambiguate a target name. In this example `viewer` reaches only version 1 of `wire`, while `collector` reaches both. A known package outside the selected root produces an empty result and a distinct message.

## Page routes from several consumers

Which top-level packages bring in `wire@1.0.0`, and how many ways does each reach it? The two entry packages have three shortest routes between them. `viewer` has two, via `adapter` and `packet`. The first page ends partway through `viewer`'s routes.

```sh
python3 -m lockpaths impact examples/consumers.lock wire@1.0.0 --routes entries --limit 2
```

```text
Consumers of wire@1.0.0 | scope: whole file
Direct 2 | transitive 2
  adapter@0.3.0  depth 1 | shortest 1 | outside route selection
  packet@0.2.0  depth 1 | shortest 1 | outside route selection
  collector@0.1.0  depth 2 | shortest 1 | offset 0
  viewer@0.1.0  depth 2 | shortest 2 | offset 1
Shortest paths from entry packages (2) | total 3 | offset 0
  collector@0.1.0 -> packet@0.2.0 -> wire@1.0.0
  viewer@0.1.0 -> adapter@0.3.0 -> wire@1.0.0
Continue with --offset 2.
```

Keep the same selection when continuing at offset 2. Add `--paths-only` for a compact page, or `--routes all` to include nonlocal consumers such as `packet` as starting points. `--routes local` includes `adapter` even though it has an incoming link.

```sh
python3 -m lockpaths impact examples/consumers.lock wire@1.0.0 --routes entries --offset 2 --limit 2 --paths-only
python3 -m lockpaths impact examples/consumers.lock wire@1.0.0 --routes all --alias-sources --json
python3 -m lockpaths impact examples/consumers.lock wire@1.0.0 --routes local --limit 1
python3 -m lockpaths impact examples/consumers.lock wire@1.0.0 --consumer viewer --consumer other --paths-only
```

The last command shows both routes from `viewer` and reports that `other` cannot reach the target. With `--root viewer`, `other` falls outside the selection. See [reverse route pages](reports.md#reverse-route-pages) for order, scoping and exact counts.

## Check an alternate route

```sh
python3 -m lockpaths why examples/before.lock bits --limit 1 --json
python3 -m lockpaths why examples/detours.lock sink --root app --mandatory
python3 -m lockpaths why examples/detours.lock sink --root app --avoid fast
python3 -m lockpaths why examples/detours.lock sink --root app --avoid fast --avoid-edge wire sink --mandatory --json
```

`--limit` sets the number of shortest paths to return, from 1 to 1,000. The default is 20. `truncated` indicates that more shortest paths exist. For a known but unreachable target the result has no paths and a null distance.

In `detours.lock`, the only four-edge route uses `fast`. Excluding it reveals a five-edge route through `bulk` and `adapter`. Removing the edge from `wire` to `sink` as well forces a sixth step through `shim`. Both exclusions run in memory and leave the file untouched.

`--mandatory` examines every route, including longer ones. In the original graph `gateway` and `wire` are the two intermediate packages that every route uses. The only unavoidable edge is `app -> gateway`. Repeat `--avoid PACKAGE` or `--avoid-edge FROM TO` to combine exclusions. The root and target must remain available. Every exclusion must be reachable from the root before the change. These options simulate changes in the recorded graph. Cargo resolution after a manifest edit can produce different dependencies.

![Dependency diagram from app to sink. Gateway and wire lie on every route, while fast can be bypassed through bulk and adapter.](detours.svg)

## Follow one direct branch

```sh
python3 -m lockpaths why examples/branches.lock codec@2.0.0 --root app --branches
python3 -m lockpaths why examples/branches.lock codec@2.0.0 --root app --branches --via tools --mandatory
python3 -m lockpaths why examples/branches.lock codec --root app --via beta --count --json
```

```text
app@1.0.0 -> codec@2.0.0
First hops reaching target: 2 of 3
  beta@1.0.0  depth 2 (+0) | shortest paths 1
  tools@1.0.0  depth 3 (+1) | shortest paths 1
Selected first hop: tools@1.0.0 | best depth across branches: 2
Shortest path count: 1 | offset 0
Required by: shim@1.0.0
Shortest paths (depth 3)
  app@1.0.0 -> tools@1.0.0 -> shim@1.0.0 -> codec@2.0.0
On every route (including longer routes)
  Intermediate packages: tools@1.0.0, shim@1.0.0
  Mandatory edges (3)
    app@1.0.0 -> tools@1.0.0
    tools@1.0.0 -> shim@1.0.0
    shim@1.0.0 -> codec@2.0.0
```

The shortest paths normally start with `beta`. `--branches` also finds the route through `tools`, one edge longer. `--via tools` selects that first hop. The mandatory edges now refer to that branch alone. The bare name `codec` in the last example resolves to version 2 because it is the only variant reachable through `beta`. See [branch selection and counting](reports.md#first-hop-queries).

## Page through shortest paths

```sh
python3 -m lockpaths why examples/before.lock bits --count --limit 1
python3 -m lockpaths why examples/before.lock bits --offset 1 --limit 1 --json
python3 -m lockpaths why examples/before.lock bits --offset 2 --limit 1
python3 -m lockpaths why examples/before.lock bits --avoid capture --count --limit 1
```

The app has three shortest routes to `bits`. The first passes through `capture`, the next through `export` and the last through `preview`. Offsets start at zero. With `--count` or `--offset` the JSON fields `shortest_count` and `offset` are exact decimal strings. Pass the returned `next_offset` to the next invocation until it is null. Excluding `capture` reduces the count from three to two.

For a larger synthetic example, run this in a POSIX shell. The generator creates 32 two-way layers. The command asks directly for the last of 4,294,967,296 shortest paths.

```sh
python3 tools/benchmark_paths.py --layers 32 --emit | python3 -m lockpaths why - sink --offset 4294967295 --limit 1
```

See [indexed shortest paths](reports.md#indexed-shortest-paths) for ordering, empty pages and limits.

## List longer routes

```sh
python3 -m lockpaths why examples/detours.lock sink --root app --alternatives --max-extra-hops 1
python3 -m lockpaths why examples/detours.lock sink --root app --alternatives --mandatory --json
python3 -m lockpaths why examples/branches.lock codec@2.0.0 --root app --alternatives --via tools
```

```text
app@1.0.0 -> sink@1.0.0
Shortest path count: 1
Required by: shim@1.0.0, wire@1.0.0
Simple paths (shortest first, maximum depth 5)
  [depth 4] app@1.0.0 -> gateway@1.0.0 -> fast@1.0.0 -> wire@1.0.0 -> sink@1.0.0
  [depth 5] app@1.0.0 -> gateway@1.0.0 -> bulk@1.0.0 -> adapter@1.0.0 -> wire@1.0.0 -> sink@1.0.0
  [depth 5] app@1.0.0 -> gateway@1.0.0 -> fast@1.0.0 -> wire@1.0.0 -> shim@1.0.0 -> sink@1.0.0
```

The shortest path has four edges. The extra hop allows either the `bulk` detour or the final step through `shim`. Removing the hop bound adds a fourth path at depth six that takes both detours. No path repeats a package.

Use `--limit` to cap the list. When many paths tie for shortest, they can fill every available slot. To explore a specific detour, select a first hop with `--via` or exclude one link with `--avoid-edge`. See [length ordering and bounds](reports.md#longer-route-search).

## Find independent routes

Two routes can use different links through the same package. To count how many routes can coexist, decide what they may share.

```sh
python3 -m lockpaths disjoint examples/disjoint.lock sink --root app
python3 -m lockpaths disjoint examples/disjoint.lock sink --root app --mode packages
python3 -m lockpaths disjoint examples/disjoint.lock sink --root app --mode packages --avoid-edge app sink --limit 1
```

The first run finds four routes with distinct edges. Two pass through `parser`, so only three routes can coexist without sharing an intermediate package. One is a direct dependency. The final command excludes that link in memory and displays one of the two remaining routes.

```text
app@1.0.0 -> sink@1.0.0
  Excluding app@1.0.0 -> sink@1.0.0
Maximum routes sharing no intermediate packages: 2
  app@1.0.0 -> standalone@1.0.0 -> sink@1.0.0
  1 more (use --limit all)
Minimum separating cut (2)
  Package  parser@1.0.0
  Package  standalone@1.0.0
```

The minimum cut lists a smallest set that intersects **every** route, even those omitted from the display. Verify it by adding both packages to the original exclusion.

```sh
python3 -m lockpaths why examples/disjoint.lock sink --root app --avoid-edge app sink --avoid parser --avoid standalone
python3 -m lockpaths disjoint examples/disjoint.lock sink --mode edges --limit all --json
```

No route survives the first command. See [disjoint route semantics](reports.md#disjoint-routes) for how to interpret a direct link, a tied cut or a shortest path missing from the displayed set.

## Rank single package removals

```sh
python3 -m lockpaths dominators examples/removal.lock --root app --target x --limit 3
```

```text
Single package removals from app@1.0.0
Dependencies 9 | removals that disconnect other IDs 3
Other IDs lost | package | closest unavoidable ancestor
     3 | plugin@1.0.0 | app@1.0.0
     1 | keep@1.0.0 | app@1.0.0
     1 | x@1.0.0 | plugin@1.0.0
  6 more (use --limit all)
Focus on x@1.0.0
  On every route, in order: app@1.0.0, plugin@1.0.0
  Other IDs disconnected (1)
    y@1.0.0
```

Compare one hypothetical omission at a time. Removing `plugin` would also disconnect `x`, `y` and `util@2.0.0`. Removing only `x` disconnects `y`. Since the sets overlap, adding the two counts would double-count `y`. Use `simulate` for combined exclusions.

```sh
python3 -m lockpaths dominators examples/removal.lock --target plugin --limit all --json
python3 -m lockpaths simulate examples/removal.lock --avoid plugin --avoid x
python3 -m lockpaths dominators examples/cycles.lock --root app --target sink
python3 -m lockpaths why examples/cycles.lock sink --root app --mandatory
```

In the cycle example, every route to `sink` visits `app` and `c` in that order, even though `app` has no direct dependency on `c`. An [unavoidable ancestor](reports.md#dominator-tree) can be several edges away.

## Rank single link removals

A package might still be reachable if one consumer drops it. Use `--edges` to compare every recorded dependency link. Use `--edge FROM TO` to investigate a particular link even if it is outside the top results.

```sh
python3 -m lockpaths dominators examples/removal.lock --edges --limit all --json
python3 -m lockpaths dominators examples/removal.lock --edge app shared --limit 3
```

```text
Single link removals from app@1.0.0
Links 16 | removals that disconnect IDs 6
IDs lost | dependency link
     4 | app@1.0.0 -> plugin@1.0.0
     2 | app@1.0.0 -> keep@1.0.0
     2 | plugin@1.0.0 -> x@1.0.0
  13 more (use --limit all)
Without app@1.0.0 -> shared@1.0.0
  Target depth 1 -> 2 | all IDs remain reachable
  Surviving route: app@1.0.0 -> plugin@1.0.0 -> shared@1.0.0
```

Dropping the direct link to `shared` still leaves a route through `plugin`. Dropping the link from `plugin` to `x` disconnects both `x` and `y`. The link back from `y` to `x` cannot provide an entrance into their cycle. Confirm the loss with a separate simulation.

```sh
python3 -m lockpaths dominators examples/removal.lock --edge plugin x --limit 1
python3 -m lockpaths simulate examples/removal.lock --avoid-edge plugin x
```

## Simulate removing a dependency

```sh
python3 -m lockpaths simulate examples/removal.lock --root app --avoid plugin --avoid-edge app shared
python3 -m lockpaths simulate examples/removal.lock --root app --avoid plugin --summary --json
```

The first simulation excludes `plugin` and the direct link from `app` to `shared`. Nine dependencies fall to five. A cycle containing `x` and `y` becomes unreachable, as does `util@2.0.0`. The remaining `util` version still supplies `leaf`. Another route keeps `shared` reachable through `keep` and `bridge`.

The report separates explicitly excluded packages from packages that lose all routes to the root. It shows which packages lost a parent yet remain reachable. `--limit` restricts the number of expanded example paths. `--summary` shows just the exclusions and counts. See [simulation details](reports.md#removal-simulation).

![Simulation excluding plugin and cutting the direct shared edge. Four packages are lost, and shared and leaf still have routes from app.](removal.svg)

## Join package and edge tables

```sh
python3 -m lockpaths export examples/workspace.lock --root plugin --alias-sources
python3 -m lockpaths export examples/workspace.lock --root plugin --table edges
python3 -m lockpaths export examples/workspace.lock --root plugin --table packages --json
```

The first two commands write CSV. To save them, append `> packages.csv` to the first and `> edges.csv` to the second. The local and registry copies of `bridge@1.0.0` have different IDs despite sharing their name and version.

| package_id | name | source | role |
| ---: | --- | --- | --- |
| 1 | bridge | local | direct |
| 2 | bridge | registry+source-1 | direct |
| 4 | plugin | local | root |

This table shows just four columns and labels blank sources as local. The edge rows `4,1` and `4,2` show the plugin using both copies. Package 3 is an editor outside this scope. IDs are assigned across the full snapshot before filtering.

With the files above, run this Python example in their directory. It joins links to packages by ID.

```python
import csv

with open("packages.csv", newline="", encoding="utf-8") as stream:
    packages = {p["package_id"]: p for p in csv.DictReader(stream)}
with open("edges.csv", newline="", encoding="utf-8") as stream:
    for edge in csv.DictReader(stream):
        parent = packages[edge["dependent_id"]]
        child = packages[edge["dependency_id"]]
        print(parent["name"], "->", child["name"], child["source"] or "local")
```

Use the same lockfile for both tables. For different builds, use the [two-build export](#export-a-build-comparison) below. Import version, source and checksum columns as text to preserve exact strings. See [CSV and JSON columns](reports.md#table-exports).

## Export a build comparison

```sh
python3 -m lockpaths export examples/split-before.lock --compare examples/split-after.lock --root app --changes-only --alias-sources
python3 -m lockpaths export examples/split-before.lock --compare examples/split-after.lock --root app --changes-only --table edges
python3 -m lockpaths export examples/suite.lock --compare examples/suite-next.lock --root desktop --after-root client --changes-only --json
```

In the first two commands, both tables use the union of IDs from both files. `view` is package 8. Its old edges to `codec@1.0.0`, `old-map` and `spell` are removed. Two new edges point to `codec@2.0.0` and `mapper`. The first table explains why the old nodes left the app. The `after_state` column is `outside_scope` for `spell`, still in the exporter, and `absent` for `old-map`.

Save both tables with the same input pair and scope. The [Python join](#join-package-and-edge-tables) above works with these columns too. To label changes, include `edge["state"]` in the print call. Use [comparison table fields](reports.md#comparison-table-exports) for role switches, distance changes and recorded checksums.

## Export a graph

```sh
python3 -m lockpaths graph examples/detours.lock --root app --target sink
python3 -m lockpaths graph examples/removal.lock --root app --avoid plugin --avoid-edge app shared
python3 -m lockpaths graph examples/workspace.lock --json
```

The command writes Graphviz DOT by default. Redirect it to a file with `> route.dot`. If Graphviz is installed locally, render that file with `dot -Tsvg route.dot -o route.svg`. Lockpaths itself never invokes a renderer. The diagrams above are bundled examples.

With both `--root` and `--target`, the diagram shows the original packages that the root can reach and that can reach the target. Purple marks edges and intermediates on every surviving route. Teal edges are other shortest-path links. The overview also shows cycles and longer detours. In a simulation, dashed red marks explicit cuts, gray indicates disconnected packages or links, and green marks retained packages that lost a parent. See [the graph export guide](graphs.md) for the machine-readable fields.

## Read a comparison

```sh
python3 -m lockpaths diff examples/before.lock examples/after.lock --json
python3 -m lockpaths diff examples/workspace.lock examples/workspace.lock --root editor --after-root plugin
```

`--root` restricts `duplicates` and `diff` to the root and every package reachable from it. In a diff the same selector is resolved separately in each snapshot. `--after-root` can select a renamed or differently pinned root.

## Compare lockfile formats

```sh
python3 -m lockpaths diff examples/legacy.lock examples/modern.lock --root desk --exit-code
python3 -m lockpaths diff examples/legacy.lock examples/modern.lock --root desk --trace filter --json
```

These two synthetic snapshots store the same graph in different formats. The legacy `[metadata]` entry for `filter` and the inline value in the modern snapshot both read `synthetic-value-42`. The first command exits with status 0. In the second, follow `traces[0]` to see the same checksum text on both sides. See [matching rules](reports.md#recorded-checksum-text) for Git sources and missing values.

## Follow one name across builds

```sh
python3 -m lockpaths diff examples/split-before.lock examples/split-after.lock --root app --summary --trace codec
python3 -m lockpaths diff examples/split-before.lock examples/split-after.lock --root app --summary --trace spell --trace old-map --json
```

In the first report, `view@1.0.0` switches from `codec@1.0.0` to `codec@2.0.0`. Both versions still exist in both files. Looking only at the package list would miss the switch.

The second report shows why a crate that left the app might still be in the file. `spell` moves to the other tool, so its state is `outside_scope`. `old-map` disappears entirely, so its state is `absent`.

Use `--summary` to replace the detailed change lists with counts. Repeat `--trace NAME` to include the exact IDs, direct dependents and dependencies, changed links and a shortest path for each matching package. Use a bare name to follow all its versions. Paths and roles require `--root`. Summary and trace options leave `changed` and `--exit-code` scoped to the full comparison.

## Review changes by name

```sh
python3 -m lockpaths diff examples/before.lock examples/after.lock --root app --review --alias-sources
python3 -m lockpaths diff examples/review-before.lock examples/review-after.lock --root app --review --alias-sources --trace wire
python3 -m lockpaths diff examples/review-before.lock examples/review-after.lock --review --limit 1 --json
```

The first review shows `bits` becoming direct, the duplicate-version group for `codec` resolving to a single version and the source of `stamp` changing at version 0.3.0.

The second review shows three changed relationships. The application now uses `renderer@2.0.0`. Both renderer versions refer to the same `output@1.0.0`, whose recorded checksum changed. The two versions of `input` exchange their `wire` sources without adding or removing either `wire` identity. The `input -> wire` relationship is marked `same IDs, different links`.

Each section shows up to 20 rows by default. `--limit 1` retains one row in each nonempty section and reports exactly how many it omitted. `--limit all` shows all rows. The limits leave global counts, exit status and any explicit traces unchanged. See [review fields](reports.md#grouped-review) for how the records are compared.

## Write a Markdown review

```sh
python3 -m lockpaths diff examples/before.lock examples/after.lock --root app --markdown --alias-sources --trace codec
python3 -m lockpaths diff examples/review-before.lock examples/review-after.lock --markdown --summary --trace wire --alias-sources
python3 -m lockpaths diff examples/split-before.lock examples/split-after.lock --markdown --limit 3 --root app
```

The first command generates the [example review](review.md). Append `> review.md` in a shell to save it under a new filename. The command writes only to standard output. The Markdown includes the same grouped data as `--review`, with expandable package and edge details. The second command keeps the totals and a trace of `wire`. The third limits each section to three rows.

By default each displayed package ID includes its full source string or `local`. The first two commands replace nonlocal sources with per-comparison labels. Package names, versions, checksum fields and other details can still identify the project. Review the output before sharing it.

## Package an offline review

Use a new output filename for each run. These examples produce one application review and one comparison of entire lockfiles.

```sh
python3 -m lockpaths bundle examples/impact-before.lock examples/impact-after.lock --root studio --trace asset --alias-sources --output studio-review.zip
python3 -m lockpaths bundle examples/before.lock examples/after.lock --limit 5 --alias-sources --output whole-review.zip --json
```

Open `review.md` in the first ZIP. Follow the path that used to bypass `viewer → asset` in the earlier build and check which links changed in `diff.json`. Join `edges.csv` to `packages.csv` twice, matching `dependent_id` and `dependency_id` to `package_id`. This reconstructs either selected graph. The diagram includes one hop around edits. Its node IDs are independent of CSV IDs.

To inspect the ZIP with Python alone, run the following from the output directory.

```sh
python3 -m zipfile -l studio-review.zip
python3 -m zipfile -t studio-review.zip
```

The terminal receipt includes the ZIP size and SHA-256 digest. `--json` emits that receipt on stdout. `--limit` controls the detailed Markdown sections. The full ordinary JSON diff and CSV tables remain complete. Use `--exit-code` to report a difference with status 1 after writing the bundle. Status 2 indicates an error.

The destination directory must exist and support hard links. The command creates a new file without replacing any existing destination. Source aliases are consistent throughout a bundle. Package names, versions and recorded checksum text can still identify a project. See the [archive layout](reports.md#offline-review-bundles).

## Check a review archive

Use the two ZIPs created in the [previous section](#package-an-offline-review). Verification works without the original files. All checks run in memory.

```sh
python3 -m lockpaths verify studio-review.zip
python3 -m lockpaths verify whole-review.zip --json
python3 -m lockpaths verify - --json < studio-review.zip
```

For the studio comparison the verifier finds six packages in each graph, with eight links before and seven after. It recomputes the ordinary diff and checks the six report files against their byte lengths and digests in the manifest. It also checks the selected trace paths. It writes no extracted files.

Status 0 means the checked fields agree. Status 2 indicates an unreadable or inconsistent archive. These checks cannot establish who created a ZIP. See the [verification scope](reports.md#checking-review-archives) for what the saved data supports.

## Query either saved graph

The `studio-review.zip` file from [the bundle example](#package-an-offline-review) contains two selected graphs. The reader checks the archive before running a query. Compare the routes to `asset`.

```sh
python3 -m lockpaths why studio-review.zip asset --snapshot before --mandatory
python3 -m lockpaths why studio-review.zip asset --snapshot after --mandatory
```

```text
studio@2.0.0 -> asset@1.0.0
Required by: viewer@1.0.0
Shortest paths (depth 2)
  studio@2.0.0 -> viewer@1.0.0 -> asset@1.0.0
On every route (including longer routes)
  Intermediate packages: viewer@1.0.0
  Mandatory edges (2)
    studio@2.0.0 -> viewer@1.0.0
    viewer@1.0.0 -> asset@1.0.0
```

Both shortest routes have two links. Only the later build requires `viewer` on every route. Explore the earlier graph with the other commands, narrow to the `editor` subtree or export a saved edge table. The final example reads the ZIP from standard input.

```sh
python3 -m lockpaths disjoint studio-review.zip asset --snapshot before
python3 -m lockpaths deps studio-review.zip --snapshot before --root editor --json
python3 -m lockpaths export studio-review.zip --snapshot after --table edges
python3 -m lockpaths duplicates whole-review.zip --snapshot before --root app --explain --json
python3 -m lockpaths stats - --snapshot after --json < studio-review.zip
```

An archive made with `--root` contains only the selected application and its reachable dependencies on that side. Their IDs still join to the original `packages.csv`. See [saved graph queries](reports.md#saved-graph-queries) for scope and source labels.

## Revisit both builds

A saved comparison can answer questions that the original review never asked. Use the [earlier ZIPs](#package-an-offline-review) to compare the recorded graphs, list only changed edges or change the focus of the report.

```sh
python3 -m lockpaths diff studio-review.zip --from-bundle --summary
python3 -m lockpaths diff studio-review.zip --from-bundle --bridges --trace asset --limit 1
python3 -m lockpaths diff studio-review.zip --from-bundle --root editor --summary
python3 -m lockpaths diff - --from-bundle --routes --trace asset --markdown < studio-review.zip
python3 -m lockpaths graph-diff studio-review.zip --from-bundle --context all
python3 -m lockpaths export studio-review.zip --from-bundle --changes-only --table edges
python3 -m lockpaths workspace-diff whole-review.zip --from-bundle --root capture --root export --trace codec --json
```

```text
Before: studio@1.0.0 | 6 packages, 8 edges
After: studio@2.0.0 | 6 packages, 7 edges
Packages (-1, +1) | edges (-4, +3)
Version sets changed: 1 | roles: 0 | checksums: 0
```

The first command reuses the stored application roots. The third follows `editor` instead. Six packages were reachable from `editor` in the earlier build, and only three remain reachable there in the later one. The link from `brush` to `asset` used to lead back to `studio`. The comparison can still distinguish packages that left this selection from packages removed from the lockfile. See [comparison scope](reports.md#saved-comparisons).

## Compare package removal effects

```sh
python3 -m lockpaths diff examples/loss-before.lock examples/loss-after.lock --root studio --dominators --trace capture --alias-sources
python3 -m lockpaths diff examples/loss-before.lock examples/loss-after.lock --root studio --dominators --trace capture --alias-sources --markdown
python3 -m lockpaths diff examples/loss-before.lock examples/loss-after.lock --root studio --dominators --trace export --limit 1 --json
```

In both builds, removing `capture` would disconnect three other dependencies. Only `notes` is common to the two sets. The other IDs explain why the comparison shows `mixed` even though the counts are equal.

| Dependency | Before removal in the earlier build | Before removal in the later build |
| --- | --- | --- |
| `notes` | Requires `capture` | Requires `capture` |
| `pixels` | Requires `capture` | Reachable through `export` |
| `audio` | Reachable through `export` | Requires `capture` |
| Registry `codec@1.0.0` | Requires `capture` | Outside the dependency set |
| Git `codec@1.0.0` | Outside the dependency set | Requires `capture` |

`--trace capture` includes examples of the affected IDs that changed, plus the usual dependency paths for the package itself. In the third command, `--limit 1` shows the first overall change and the first example for `export` separately. Use `--limit all` for a complete review. The [report guide](reports.md#comparing-package-removals) explains exact identity matching and how to read one-sided candidates.

## Compare reachability bridges

A **reachability bridge** is a directed link whose removal cuts off its destination from the selected root. An edit elsewhere can turn an existing link into a bridge.

```sh
python3 -m lockpaths diff examples/impact-before.lock examples/impact-after.lock --root studio --bridges --trace asset --limit 1
python3 -m lockpaths diff examples/impact-after.lock examples/impact-before.lock --root studio --bridges --trace viewer --alias-sources --markdown
python3 -m lockpaths diff examples/loss-before.lock examples/loss-after.lock --root studio --bridges --trace capture --json
```

In the first comparison, `viewer → asset` exists in both files. The earlier build can reach `asset` without that link by following `studio → editor → render → brush → asset`. The later build loses `brush → asset`. It now depends on `viewer → asset` for every route to `asset`. The report labels the viewer link `became bridge`. When the builds are reversed, the report labels it `bypassed` and shows the restored path.

Verify the two outcomes separately.

```sh
python3 -m lockpaths dominators examples/impact-before.lock --root studio --edge viewer asset --limit 1
python3 -m lockpaths dominators examples/impact-after.lock --root studio --edge viewer asset --limit 1
```

The third comparison above also shows how a link can disconnect the same **number** of packages on each side while affecting different IDs. See [bridge comparisons](reports.md#bridge-comparisons) for matching rules and path limits.

## Compare shortest routes

```sh
python3 -m lockpaths diff examples/routes-before.lock examples/routes-after.lock --root studio --routes --trace pixels --limit 1
python3 -m lockpaths diff examples/routes-before.lock examples/routes-after.lock --root studio --routes --trace pixels --alias-sources --markdown
python3 -m lockpaths diff examples/routes-before.lock examples/routes-after.lock --root studio --routes --limit all --json
```

Each build has two shortest routes to `pixels`, both three edges long. The standard trace shows the same route via `camera` in both files. The path comparison finds a change in the other route.

| Result | First hop | Following packages |
| --- | --- | --- |
| Retained | `camera` | `filter → pixels` |
| Lost | `editor` | `filter → pixels` |
| Gained | `export` | `filter → pixels` |

The first command shows just one row of the general change list. The `pixels` examples have their own budget, so the lost and gained paths still appear. In the full example, `preview` gets a new direct edge. Its old route through `camera` remains valid, but it no longer belongs to the shortest set. See [route comparison rules](reports.md#shortest-route-comparisons).

## Page through changed routes

Use `path-diff` when you need more than the first example from `diff --routes`. Ask for a single dependency by its exact ID. On the [previous example](#compare-shortest-routes), inspect the new route and the one both builds retain.

```sh
python3 -m lockpaths path-diff examples/routes-before.lock examples/routes-after.lock --root studio --target pixels --kind gained
python3 -m lockpaths path-diff examples/routes-before.lock examples/routes-after.lock --root studio --target pixels --kind retained --markdown --alias-sources
```

```text
Shortest routes to pixels@1.0.0 | rerouted
Before | studio@1.0.0 | 2 paths | depth 3
After | studio@2.0.0 | 2 paths | depth 3
Lost 1 | retained 1 | gained 1
Gained paths | offset 0 | shown 1
  studio@2.0.0 -> export@1.0.0 -> filter@1.0.0 -> pixels@1.0.0
```

In the codec demo, version 1 disappears completely. Request just the first lost route, then use the returned offset to fetch the second. The remaining example uses a [stored comparison](#package-an-offline-review).

```sh
python3 -m lockpaths path-diff examples/before.lock examples/after.lock --root app --target codec@1.0.0 --limit 1
python3 -m lockpaths path-diff examples/before.lock examples/after.lock --root app --target codec@1.0.0 --kind lost --limit 1 --offset 1 --json
python3 -m lockpaths path-diff studio-review.zip --from-bundle --target asset --kind retained
python3 -m lockpaths chain-diff studio-review.zip --from-bundle --kind retained
```

```text
Shortest routes to codec@1.0.0 | removed
Before | app@0.4.0 | 2 paths | depth 2
After | app@0.4.0 | 0 paths | outside the dependency set
Lost 2 | retained 0 | gained 0
Lost paths | offset 0 | shown 1
  app@0.4.0 -> capture@0.8.0 -> codec@1.0.0
Continue with --kind lost --offset 1
```

The second path goes through `export`. Both routes are lost from the shortest set for `codec@1.0.0`. The report keeps `codec@2.0.0` separate. For the archive, `asset` keeps its shortest path through `viewer`, even though the longer route changed. See [path paging rules](reports.md#paging-route-changes).

## Follow a dependency upgrade

`--after-target` pairs two endpoints explicitly. Use it to ask if an upgrade changed how your application reaches a dependency. The older codec disappears from the second file. Its two routes through `capture` and `export` continue to the new version. `preview` already used the new version, so it contributes an additional route in this comparison.

```sh
python3 -m lockpaths path-diff examples/before.lock examples/after.lock --root app --target codec@1.0.0 --after-target codec@2.0.0 --kind gained
```

```text
Shortest routes to codec@1.0.0 (before) and codec@2.0.0 (after) | expanded
Before | app@0.4.0 | 2 paths | depth 2
After | app@0.4.0 | 3 paths | depth 2
Paired targets differ. Retained paths show the earlier target.
Lost 0 | retained 2 | gained 1
Gained paths | offset 0 | shown 1
  app@0.4.0 -> preview@0.2.0 -> codec@2.0.0
```

Add `--consumers all` to compare starting points throughout each selected graph. The second example selects `stamp` separately in both files. Its Git revision changes while the route through `export` stays the same.

```sh
python3 -m lockpaths path-diff examples/before.lock examples/after.lock --root app --target codec@1.0.0 --after-target codec@2.0.0 --consumers all --kind retained --alias-sources --markdown
python3 -m lockpaths path-diff examples/before.lock examples/after.lock --root app --target stamp --after-target stamp --kind retained --alias-sources --exit-code --json
```

In that JSON, `target_changed` is true, `changed` is false and the command returns 0. See [pairing rules](reports.md#paired-route-targets) for exact identity, path matching and exit status.

## Compare routes from several consumers

The studio builds have the same number of shortest routes to `pixels`. Three of five consumers have changed route sets. The application now routes through `export` instead of `editor`. `editor` no longer reaches the target and `export` has gained a route. `camera` and `filter` keep their original paths.

```sh
python3 -m lockpaths path-diff examples/routes-before.lock examples/routes-after.lock --root studio --target pixels --consumers all --limit 1 --alias-sources
```

```text
Consumer routes to pixels@1.0.0 | all
Before | studio@1.0.0 | 4 consumers | 5 paths
After | studio@2.0.0 | 4 consumers | 5 paths
Changed consumers 3 of 5
  studio@1.0.0 -> studio@2.0.0 (root) | rerouted | lost 1 | retained 1 | gained 1 | lost offset 0
  camera@1.0.0 | unchanged | lost 0 | retained 1 | gained 0
  editor@1.0.0 | removed | lost 1 | retained 0 | gained 0 | lost offset 1
  export@1.0.0 | added | lost 0 | retained 0 | gained 1
  filter@1.0.0 | unchanged | lost 0 | retained 1 | gained 0
Lost 2 | retained 3 | gained 2
Lost paths | offset 0 | shown 1
  studio@1.0.0 -> editor@1.0.0 -> filter@1.0.0 -> pixels@1.0.0
Continue with --kind lost --offset 1
```

The second lost path starts at `editor` itself. The next command selects it. The other examples show the three retained paths, entry-only comparisons across whole files and routes from local consumers of a removed package.

```sh
python3 -m lockpaths path-diff examples/routes-before.lock examples/routes-after.lock --root studio --target pixels --consumers all --kind lost --offset 1 --paths-only
python3 -m lockpaths path-diff examples/routes-before.lock examples/routes-after.lock --root studio --target pixels --consumers all --kind retained --alias-sources --markdown
python3 -m lockpaths path-diff examples/before.lock examples/after.lock --target bits --consumers entries --kind gained
python3 -m lockpaths path-diff examples/before.lock examples/after.lock --target codec@1.0.0 --consumers local --json
```

Selecting `--root studio` pairs the two application versions at the start of a path. Without a root, those versions are separate consumer IDs. See [consumer comparisons](reports.md#consumer-route-comparisons) for matching and counting rules.

## Trace consumers of a change

```sh
python3 -m lockpaths diff examples/impact-before.lock examples/impact-after.lock --root studio --impact
python3 -m lockpaths diff examples/impact-before.lock examples/impact-after.lock --root studio --impact --trace render --alias-sources --markdown
python3 -m lockpaths diff examples/impact-before.lock examples/impact-before.lock --root studio --after-root editor --impact --json
```

The first build uses `brush → asset`. The second removes that link and bumps the version of `studio`. The ordinary diff counts all changes to exact IDs. The impact report aligns the two root positions, so the only package whose dependency list changed is `brush`. Three other packages reach it.

- The path `studio → editor → render → brush` explains the change on both sides.
- The other branch `studio → viewer → asset` still brings in the asset. A return edge from `asset` to the root cannot carry the change into that branch.
- Add `--trace render` to see a shorter witness starting at `render`. Use `--limit all` to list every consumer and its next hop.

The final example chooses different roots from the same cyclic graph. Both roots survive in both scopes. Their roles change, but no recorded dependency list does. See [impact rules](reports.md#upstream-impact) for scope changes and root matching.

## Compare duplicate versions within a branch

The first query shows the totals and one detail row. Trace `codec` to see how the new branch reaches both versions. The last two commands compare their shortest routes separately.

```sh
python3 -m lockpaths diff examples/coexist-before.lock examples/coexist-after.lock --root studio --coexistence --alias-sources --limit 1
python3 -m lockpaths diff examples/coexist-before.lock examples/coexist-after.lock --root studio --coexistence --trace codec --alias-sources --markdown
python3 -m lockpaths diff examples/coexist-before.lock examples/coexist-after.lock --root studio --coexistence --trace font --limit all --json
python3 -m lockpaths path-diff examples/coexist-before.lock examples/coexist-after.lock --root studio --target codec@1.0.0 --kind retained
python3 -m lockpaths path-diff examples/coexist-before.lock examples/coexist-after.lock --root studio --target codec@2.0.0 --kind retained
```

```text
Before: studio@1.0.0 | 11 packages, 13 edges
After: studio@2.0.0 | 11 packages, 14 edges
Packages (-1, +1) | edges (-6, +7)
Version sets changed: 1 | roles: 0 | checksums: 0
Branch and package name pairs | 2 names with overlap | 2 names changed
Multiple versions | 1 -> 2 | gained 1 | lost 0 | retained 1
Same-version sources | 1 -> 1 | gained 1 | lost 1 | retained 0
Changed pairs (3)
  codec | versions gained | same-version sources none
    Before via viewer@1.0.0 | codec@1.0.0
    After via viewer@1.0.0 | codec@1.0.0, codec@2.0.0
  2 more (use --limit all)
```

Both builds already contain `codec@1.0.0` and `codec@2.0.0`. The shortest routes remain unchanged. A new link from `shim` lets `viewer` reach version 2 by a longer path. The cycle from `shim` to `studio` never counts as a way into another branch. Only the root's own version changed in the global version summary.

The two `tool` imports come from different sources. In the earlier graph, the first import reaches a local and a registry copy of `font@1.0.0`. In the later graph, the second import reaches both. The number of branches with duplicate sources stays at one. The [overlap comparison](reports.md#duplicate-overlaps-by-branch) identifies which branch gained and which lost that overlap.

## Compare direct branches

```sh
python3 -m lockpaths diff examples/owners-before.lock examples/owners-after.lock --root app --by-branch --alias-sources
python3 -m lockpaths diff examples/owners-before.lock examples/owners-after.lock --root app --by-branch --trace share --limit 1 --json
python3 -m lockpaths diff examples/owners-before.lock examples/owners-after.lock --root app --by-branch --trace flux --markdown --alias-sources
```

Both builds have eight distinct dependencies. The branch report shows what changed below that total.

- `active` changes version. The `carried` package still comes through `active`, so the only change for `carried` is the branch ID.
- `move` moves from `active` to `backup`. `flux` moves between two same-version `twin` packages from different registries.
- `share` loses the `active` route and stays reachable through `backup`. Its coverage changes.

The second command limits the change list to one row and independently requests paths for `share`. The first build has two eligible paths through different direct branches and the second has one. See [direct branch comparisons](reports.md#direct-branch-comparisons) for alignment, ambiguous names and limits.

## Draw a build comparison

```sh
python3 -m lockpaths graph-diff examples/before.lock examples/after.lock --root app --context 1 --alias-sources
python3 -m lockpaths graph-diff examples/split-before.lock examples/split-after.lock --context 1 --json
python3 -m lockpaths graph-diff examples/workspace.lock examples/workspace.lock --root editor --after-root plugin --context all
```

The first command produces DOT for the diagram in the [quick start](../README.md). Green edges show additions, dashed orange edges show removals and gray edges remain in both builds. `bits` moves from transitive to direct. The two versions of the Git checkout `stamp@0.3.0` carry separate source aliases.

In the second example both codec versions remain present while `view` and `exporter` switch versions. Only the edges change for those two codecs. The third example compares two different roots in the same file.

The default `--context 0` shows changed IDs and endpoints of changed edges. Raise it to bring in unchanged neighbors or use `all` for the entire union. See [build comparison diagrams](graphs.md#build-comparison-diagrams) for the exact selection and rendering rules.

## Track a sequence of builds

```sh
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --trace codec --alias-sources
python3 -m lockpaths history examples/before.lock examples/after.lock examples/before.lock --root app --summary
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --trace probe --trace export --json
```

The trial adds `codec@3.0.0-beta.1` and `probe@0.1.0`. Both disappear by the final build. The trial also drops `export@0.6.0` and the last build brings it back. A comparison of the endpoints alone misses all three events.

In the second command the last file is a rollback. The report counts eight edge removals and eight additions across the two transitions, with zero net changes. Add `--exit-code` to return 1 when **any** step changes. See [history reports](reports.md#history-reports) for criteria and output fields.

## Track dependency order through a rollback

The album project first [rewires one longest chain](#compare-dependency-order) and then returns to its earlier graph. The first and last lockfiles are identical.

```sh
python3 -m lockpaths history examples/layers.lock examples/layers-next.lock examples/layers.lock --root album --order --name export
python3 -m lockpaths history examples/layers.lock examples/layers-next.lock examples/layers.lock --root album --order --summary
python3 -m lockpaths history examples/layers.lock examples/layers-next.lock examples/layers.lock --root album --order --limit 2 --json
```

One chain survived both steps. The other returned in the last build. `export` stayed in layer 3 throughout, but its chain changed twice. Filtering by `--name export` displays those two events out of twelve across the project. The full counts remain visible.

Save the two distinct builds once, then use build 1 again in the third position. Choose a new database filename if it already exists.

```sh
python3 -m lockpaths history examples/layers.lock examples/layers-next.lock --root album --database album-history.sqlite
python3 -m lockpaths history album-history.sqlite --from-history --build 1 --build 2 --build 1 --order --name export
python3 -m lockpaths chain-diff album-history.sqlite --from-history 1 2 --kind gained
```

Both sequences give `Continuous longest chains 1 | restored 1`. With `--order-exit-code` the rollback returns 1 because an adjacent pair changed. [See the continuity rules](reports.md#dependency-order-history) for sequences that cross several root renames.

## Track cycles through a rollback

```sh
python3 -m lockpaths history examples/cycles.lock examples/cycles-next.lock examples/cycles.lock --cycles --name lab
python3 -m lockpaths history examples/cycles.lock examples/cycles-next.lock examples/cycles.lock --lifetimes --name lab
python3 -m lockpaths history examples/cycles.lock examples/cycles-next.lock examples/cycles.lock --root app --cycles --summary
python3 -m lockpaths history examples/cycles.lock examples/cycles-next.lock examples/cycles.lock --cycles --limit 2 --json
```

The first comparison merges two cyclic groups, forms a new self-loop and dissolves the cycle involving `lab`. The second comparison reverses those changes. The endpoints alone show no difference.

Compare the first two commands. The dependency `lab → test` exists in all three builds. It belongs to a cycle only in builds 1 and 3, because the middle build lacks `test → lab`. In the `app` scope all four cyclic package IDs stay cyclic, yet the group count drops from two to one and returns to two. Use [cycle history](reports.md#cycle-history) to distinguish interrupted cyclic membership from physical removal.

## Trace paths through a rollback

A comparison of the first and last builds can miss a temporary detour. In this example the shortest route through `camera` stays present, the one through `editor` disappears and returns, and the middle build uses `export`.

```sh
python3 -m lockpaths history examples/routes-before.lock examples/routes-after.lock examples/routes-before.lock --root studio --routes pixels
```

The application has two shortest paths at every step. The report identifies one continuous route and one restored route, with an example of each. A route is restored if it connects the first and last builds but leaves the shortest set at least once in between. Routes that appear only in intermediate builds contribute to the step counts.

The following command traces a codec upgrade through an experimental version in build 2. The default selector applies to build 1, and each `--target-at` overrides just one build. `--summary` omits individual path examples.

```sh
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --routes codec@1.0.0 --target-at 2 codec@3.0.0-beta.1 --target-at 3 codec@2.0.0 --summary
```

```text
Snapshots (3)
  [1] before.lock | app@0.4.0 | packages 8 | edges 9 | duplicate names 1
  [2] trial.lock | app@0.4.0 | packages 7 | edges 8 | duplicate names 1
  [3] after.lock | app@0.4.0 | packages 7 | edges 9 | duplicate names 0
  1 -> 2: packages -3 +2 | edges -5 +4 | versions 1 | roles 0 | checksums 0
  2 -> 3: packages -2 +2 | edges -3 +4 | versions 1 | roles 1 | checksums 0
Across steps: packages -5 +4 | edges -8 +8 | versions 2 | roles 1 | checksums 0
First to last: packages -2 +1 | edges -4 +4 | versions 1 | roles 1 | checksums 0
Temporary IDs (2)
Reintroduced IDs (1)
Shortest routes across builds
  [1] codec@1.0.0 | depth 2 | paths 2
  [2] codec@3.0.0-beta.1 | depth 3 | paths 1
  [3] codec@2.0.0 | depth 2 | paths 3
  [1 -> 2] longer | lost 2 | retained 0 | gained 1 | paired targets differ
  [2 -> 3] shorter | lost 1 | retained 0 | gained 3 | paired targets differ
Changed steps 2 | target changes 2 | lost 3 | gained 4
First to last routes | expanded | lost 0 | retained 2 | gained 1 | paired targets differ
Continuous 0 | restored 2
```

A unique name such as `stamp` follows its recorded identity in each build, including a Git pin change. The first command returns 0 because the route itself stays the same. The second query follows a dependency that goes missing temporarily.

```sh
python3 -m lockpaths history examples/before.lock examples/after.lock --root app --routes stamp --route-exit-code --alias-sources --json
python3 -m lockpaths history examples/before.lock - examples/after.lock --root app --routes export --summary < examples/trial.lock
```

See [route history fields](reports.md#shortest-route-history) for missing targets, interrupted paths and exit codes.

## Follow many consumers through a release series

Use `--consumers all` to compare a dependency across an entire workspace. Each consumer has its own shortest routes. A short route from one application does not hide a longer route from another.

```sh
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --routes bits --consumers all --summary
```

```text
Snapshots (3)
  [1] before.lock | whole file | packages 8 | edges 9 | duplicate names 1
  [2] trial.lock | whole file | packages 7 | edges 8 | duplicate names 1
  [3] after.lock | whole file | packages 7 | edges 9 | duplicate names 0
  1 -> 2: packages -3 +2 | edges -5 +4 | versions 1 | roles 0 | checksums 0
  2 -> 3: packages -2 +2 | edges -3 +4 | versions 1 | roles 0 | checksums 0
Across steps: packages -5 +4 | edges -8 +8 | versions 2 | roles 0 | checksums 0
First to last: packages -2 +1 | edges -4 +4 | versions 1 | roles 0 | checksums 0
Temporary IDs (2)
Reintroduced IDs (1)
Shortest routes across builds
  [1] bits@0.1.0 | consumers 6 | depth 1 to 3 | paths 8
  [2] bits@0.1.0 | consumers 6 | depth 1 to 3 | paths 7
  [3] bits@0.1.0 | consumers 5 | depth 1 to 2 | paths 5
  [1 -> 2] rerouted | lost 5 | retained 3 | gained 4
  [2 -> 3] rerouted | lost 4 | retained 3 | gained 2
Changed steps 2 | target changes 0 | lost 9 | gained 6
First to last routes | rerouted | lost 6 | retained 2 | gained 3
Continuous 2 | restored 0
Consumers (all) | total 8 | changed 6 | reached in every build 4
Consumers with a continuous route 2 | with a restored route 0
```

Four consumers reach `bits` in every build. Only `preview` and `codec@2.0.0` keep an identical shortest route throughout. `capture` switches to a different codec and `app` gains a direct dependency in the final build.

Choose `local` for starting packages without sources, or `entries` for those with no incoming links in each selected graph. Add a root to follow one application and the consumers beneath it. The third command tracks changes to a single target across three versions.

```sh
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --routes bits --consumers local --limit all --alias-sources
python3 -m lockpaths history examples/routes-before.lock examples/routes-after.lock examples/routes-before.lock --root studio --routes pixels --consumers all --limit 2
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --routes codec@1.0.0 --target-at 2 codec@3.0.0-beta.1 --target-at 3 codec@2.0.0 --consumers entries --json
```

See [consumer history fields](reports.md#consumer-route-history) for matching rules, per-consumer counts and limits.

## Follow a renamed application

The application called `desktop` ships once as `client` and then returns to its earlier graph. Override the selected root for the second build and inspect all events touching `store`.

```sh
python3 -m lockpaths history examples/suite.lock examples/suite-next.lock examples/suite.lock --root desktop --root-at 2 client --events --name store
```

```text
Snapshots (3)
  [1] suite.lock | desktop@1.0.0 | packages 8 | edges 11 | duplicate names 1
  [2] suite-next.lock | client@2.0.0 | packages 8 | edges 10 | duplicate names 1
  [3] suite.lock | desktop@1.0.0 | packages 8 | edges 11 | duplicate names 1
  1 -> 2: packages -1 +1 | edges -3 +2 | versions 0 | roles 1 | checksums 0 | root changed
  2 -> 3: packages -1 +1 | edges -2 +3 | versions 0 | roles 1 | checksums 0 | root changed
Across steps: packages -2 +2 | edges -5 +5 | versions 0 | roles 2 | checksums 0 | root changes 2
First to last: packages -0 +0 | edges -0 +0 | versions 0 | roles 0 | checksums 0
Returned to baseline after intermediate changes.
Temporary IDs (1)
Reintroduced IDs (1)
Change events (4) | store
  Root changes 0 | packages -0 +0 | links -1 +1 | versions 0 | checksums 0 | roles 2
  [1 -> 2] link removed desktop@1.0.0 -> store@0.3.0
  [1 -> 2] role store@0.3.0  direct -> transitive
  [2 -> 3] link added desktop@1.0.0 -> store@0.3.0
  [2 -> 3] role store@0.3.0  transitive -> direct
```

In the middle build `store` stays reachable through `engine`. Only its direct import disappears. The final graph has no net difference from the first, so a two-file comparison misses both changes of role.

Give every build an explicit root when the names differ throughout, or supply `--root` as a default. `--root-at` applies only at the given index. It also works with traces and [lifetime reports](#find-when-a-package-or-link-was-present). The event view caps the combined list across all steps. Use `--limit all` for every matching change.

```sh
python3 -m lockpaths history examples/suite.lock examples/suite-next.lock --root-at 1 desktop --root-at 2 client --events --limit all --alias-sources --json
python3 -m lockpaths history examples/suite.lock examples/suite-next.lock --root desktop --root-at 2 client --trace store --lifetimes --name desktop --name client
python3 -m lockpaths history examples/review-before.lock examples/review-after.lock examples/review-before.lock --events --name output --alias-sources
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --events --name codec --summary --json
```

The third command includes the recorded checksum change and its reversal. See [event categories](reports.md#history-events) for name filtering, ordering and status rules.

## Find when a package or link was present

Follow `export` across the initial, trial and final builds. In the first and third builds the application has a direct edge to the exact same package. In the second both disappear from the selected graph. The links from `export` tell a different story. Its return brings a new version of `codec` and a new Git revision of `stamp`.

```sh
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --lifetimes --name export --alias-sources
```

```text
Snapshots (3)
  [1] before.lock | app@0.4.0 | packages 8 | edges 9 | duplicate names 1
  [2] trial.lock | app@0.4.0 | packages 7 | edges 8 | duplicate names 1
  [3] after.lock | app@0.4.0 | packages 7 | edges 9 | duplicate names 0
  1 -> 2: packages -3 +2 | edges -5 +4 | versions 1 | roles 0 | checksums 0
  2 -> 3: packages -2 +2 | edges -3 +4 | versions 1 | roles 1 | checksums 0
Across steps: packages -5 +4 | edges -8 +8 | versions 2 | roles 1 | checksums 0
First to last: packages -2 +1 | edges -4 +4 | versions 1 | roles 1 | checksums 0
Temporary IDs (2)
Reintroduced IDs (1)
Lifetimes for names and incident links | export
Package IDs (1) | additions 1 | removals 1 | reintroduced 1
  interrupted 1 | transient 0 | introduced 0 | retired 0 | persistent 0
  export@0.6.0  (interrupted)  builds 1, 3
Directed links (5) | additions 3 | removals 3 | reintroduced 1
  interrupted 1 | transient 0 | introduced 2 | retired 2 | persistent 0
  app@0.4.0 -> export@0.6.0  (interrupted)  builds 1, 3
  export@0.6.0 -> codec@2.0.0  (introduced)  builds 3
  export@0.6.0 -> stamp@0.3.0::git+source-2  (introduced)  builds 3
  export@0.6.0 -> codec@1.0.0  (retired)  builds 1
  export@0.6.0 -> stamp@0.3.0::git+source-1  (retired)  builds 1
```

Use `--name` more than once to inspect several names and every link touching one of them. The snapshot indexes follow the order of files. `--limit` caps the package and link sections separately, `--summary` gives only the totals, and `--limit all` includes every interval.

```sh
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --lifetimes --name codec --name probe --limit all --json
python3 -m lockpaths history examples/before.lock examples/after.lock examples/before.lock --lifetimes --limit 2 --root app --alias-sources
python3 -m lockpaths history examples/before.lock - examples/after.lock --lifetimes --summary --root app < examples/trial.lock
```

A link can disappear independently of either package. Compare the application and the exact link rows whenever an endpoint summary hides a rollback. See [interval definitions](reports.md#package-and-link-lifetimes).

## Join history tables

Export each table with the same files, file order and roots. CSV is the default. Append `--json` for typed rows and a column list.

```sh
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --table snapshots
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --table packages --alias-sources
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --table memberships --csv
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --table edges --json
```

For these three files, `packages` assigns `app` key 1, `bits` key 2 and `export` key 7. These are selected rows from `memberships`.

```csv
package_id,first,last,role,distance,checksum
1,1,3,root,0,
2,1,2,transitive,3,
2,3,3,direct,1,
7,1,1,direct,1,
7,3,3,direct,1,
```

`bits` remains present but moves from depth three to depth one. `export` keeps the same role whenever it occurs, with a gap in the trial build.

To reconstruct build 2, take the `snapshots` row for `snapshot_id = 2`. Keep membership and edge rows satisfying `first <= 2` and `2 <= last`. Join the membership keys, `dependent_id` and `dependency_id` to `packages.package_id`. This gives seven selected packages and eight directed links. The package inventory's first and last indexes alone cannot reveal a gap.

Options can also appear between history files. This command selects `desktop` for build 1 and `client` for build 2.

```sh
python3 -m lockpaths history examples/suite.lock --root-at 1 desktop examples/suite-next.lock --root-at 2 client --table snapshots --json
```

See the [table fields](reports.md#history-table-exports) for stable keys, interval boundaries, root changes and empty cells.

## Query a local history database

Use `--database` to collect the four tables in one pass. Pick a new filename in an existing directory. `--json` prints a receipt with a file digest and row counts. The database includes the file basenames and the recorded checksum text even with `--alias-sources`.

```sh
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --database codec-history.sqlite --alias-sources --json
```

This example uses only Python's standard library. Read-only mode prevents a misspelled filename from creating an empty database.

```sh
python3 - <<'PY'
import sqlite3
from contextlib import closing

sql = """
SELECT h.snapshot_id, parent.name, child.version
  FROM edge_history h
  JOIN packages parent ON parent.package_id = h.dependent_id
  JOIN packages child ON child.package_id = h.dependency_id
 WHERE child.name = 'codec'
 ORDER BY 1, 2, 3
"""
with closing(sqlite3.connect("file:codec-history.sqlite?mode=ro", uri=True)) as db:
    for build, consumer, version in db.execute(sql):
        print(build, consumer, version)
PY
```

Build 1 has two consumers of `codec` 1.0.0, `capture` and `export`. In build 2, `capture` switches to 2.0.0, `export` disappears and `probe` introduces 3.0.0-beta.1. All three consumers in build 3 use 2.0.0.

To list just the builds with multiple versions of one name, query the `package_history` view.

```sql
SELECT snapshot_id, name, COUNT(DISTINCT version) AS versions
  FROM package_history
 GROUP BY snapshot_id, name
HAVING COUNT(DISTINCT version) > 1
 ORDER BY 1, 2
```

This returns two versions of `codec` in builds 1 and 2. To count same-version source variants as well, use `COUNT(*)` in both places. See [database details](reports.md#sqlite-history-database) for the schema and file handling.

## Check and list saved builds

Use a [closed database export](#query-a-local-history-database) to check the interval tables, all three graphs and both transitions. The build index helps you pick a query even when filenames repeat.

```sh
python3 -m lockpaths verify codec-history.sqlite --history --list-builds
```

```text
Consistent SQLite history | Lockpaths 1.69.0
3 builds | 2 of 2 transitions changed
11 package IDs | 13 membership intervals | 17 edge intervals
The database uses source aliases.
  1  'before.lock' | app@0.4.0::local | 8 packages | 9 edges | baseline
  2  'trial.lock' | app@0.4.0::local | 7 packages | 8 edges | changed
  3  'after.lock' | app@0.4.0::local | 7 packages | 9 edges | changed
```

The header names the version that wrote the history. Omit `--list-builds` for a short receipt. Add `--json` to see the counts and [consistency flags](reports.md#checking-a-history-database). The database stays unchanged.

## Reopen one saved build

Use the [database created above](#query-a-local-history-database). Select the build by its position, starting at 1. The stored root `app` applies automatically.

```sh
python3 -m lockpaths why codec-history.sqlite codec@3.0.0-beta.1 --build 2
```

```text
app@0.4.0 -> codec@3.0.0-beta.1
Required by: probe@0.1.0
Shortest paths (depth 3)
  app@0.4.0 -> preview@0.2.0 -> probe@0.1.0 -> codec@3.0.0-beta.1
```

Now narrow the analysis to `preview`, then inspect the final build with the same numeric keys used in the SQL tables.

```sh
python3 -m lockpaths deps codec-history.sqlite --build 2 --root preview --json
python3 -m lockpaths export codec-history.sqlite --build 3 --table packages
python3 -m lockpaths export codec-history.sqlite --build 3 --table edges
```

Build 2 contains `probe` and the beta codec. Both are absent in build 3, where `export` has returned. A query can only find packages in the chosen [recorded scope](reports.md#numbered-build-queries).

## Compare two numbered builds

The saved [codec history](#query-a-local-history-database) includes an experiment in the middle. Compare the endpoints directly. This skips the temporary beta dependency.

```sh
python3 -m lockpaths diff codec-history.sqlite --from-history 1 3 --summary
```

```text
SQLite history | build 1 to build 3 | saved selections
Before: app@0.4.0 | 8 packages, 9 edges
After: app@0.4.0 | 7 packages, 9 edges
Packages (-2, +1) | edges (-4, +4)
Version sets changed: 1 | roles: 1 | checksums: 0
```

Follow the experiment into the final build or reverse the endpoints. The rollback from build 3 to 1 loses the direct route to `bits` and gains three shortest routes, each three links long.

```sh
python3 -m lockpaths diff codec-history.sqlite --from-history 2 3 --impact --trace probe --markdown
python3 -m lockpaths path-diff codec-history.sqlite --from-history 3 1 --target bits --kind lost
python3 -m lockpaths graph-diff codec-history.sqlite --from-history 3 1 --context all
python3 -m lockpaths workspace-diff codec-history.sqlite --from-history 2 3 --root capture --root preview --summary
python3 -m lockpaths export codec-history.sqlite --from-history 1 3 --changes-only --table packages
```

The `probe` trace says “not recorded” for build 3. This database holds only the application’s dependencies at each step. Another application could still use `probe`. For comparisons that distinguish complete absence from leaving a selected application, record the original history without `--root` and [select a root at query time](reports.md#comparing-numbered-builds).

## Replay a saved timeline

Use the [codec history](#query-a-local-history-database). The first query follows all builds in stored order. The second follows build 3 back to the trial, then restores build 3.

```sh
python3 -m lockpaths history codec-history.sqlite --from-history --lifetimes --name export
python3 -m lockpaths history codec-history.sqlite --from-history --build 3 --build 2 --build 3 --summary
```

```text
Snapshots (3)
  [1] build 3  after.lock | app@0.4.0 | packages 7 | edges 9 | duplicate names 0
  [2] build 2  trial.lock | app@0.4.0 | packages 7 | edges 8 | duplicate names 1
  [3] build 3  after.lock | app@0.4.0 | packages 7 | edges 9 | duplicate names 0
  1 -> 2: packages -2 +2 | edges -4 +3 | versions 1 | roles 1 | checksums 0
  2 -> 3: packages -2 +2 | edges -3 +4 | versions 1 | roles 1 | checksums 0
Across steps: packages -4 +4 | edges -7 +7 | versions 2 | roles 2 | checksums 0
First to last: packages -0 +0 | edges -0 +0 | versions 0 | roles 0 | checksums 0
Returned to baseline after intermediate changes.
Temporary IDs (2)
Reintroduced IDs (2)
```

The temporary packages are `probe` and the beta codec. Use `--root-at 2 preview` to narrow only the second position. With the saved `app` root, `probe` is two links away. Starting at `preview` brings it one link away.

```sh
python3 -m lockpaths history codec-history.sqlite --from-history --build 3 --build 2 --build 3 --root-at 2 preview --routes probe --json
python3 -m lockpaths history codec-history.sqlite --from-history --build 3 --build 1 --build 3 --table packages
```

In the last export, package 11 is the final `stamp` revision. Its two runs cover positions 1 and 3. The saved keys remain suitable for joining the [selected timeline tables](reports.md#saved-timelines).

## Save a selected timeline

Create a new file from the [saved codec history](#query-a-local-history-database). This example includes the final build twice, with the trial build between them. The new history is self-contained.

```sh
python3 -m lockpaths history codec-history.sqlite --from-history --build 3 --build 2 --build 3 --database selected.sqlite --json
python3 -m lockpaths verify selected.sqlite --history --list-builds
python3 -m lockpaths why selected.sqlite probe --build 2
```

The source mapping is `3, 2, 3`. The new file contains nine distinct package IDs and sixteen edge intervals. Package 11 still identifies the final Git revision of `stamp`. The first and last builds match.

You can save a second selection from the first. Change the root for only the last position to limit the trial graph to `preview` and its dependencies.

```sh
python3 -m lockpaths history selected.sqlite --from-history --build 1 --build 3 --build 2 --root-at 3 preview --database focused.sqlite
python3 -m lockpaths verify focused.sqlite --history --list-builds --json
python3 -m lockpaths why focused.sqlite probe --build 3
```

The `lineage` array lists the nearest source first. Its first mapping is `1, 3, 2` into `selected.sqlite`. The next is `3, 3, 2` into `codec-history.sqlite`. The narrowed graph has five packages. The route to `probe` starts at `preview`.

To inspect the same [source positions](reports.md#saving-a-selected-timeline) directly in `focused.sqlite`, run this query in your SQLite reader.

```sql
SELECT generation, snapshot_id, source_build
  FROM source_builds
 ORDER BY generation, snapshot_id
```

## Check a selection against its sources

The [selected timeline](#save-a-selected-timeline) records its source files’ digests and build numbers. If those files are available, check their contents too. Begin with the file directly used to create `focused.sqlite`.

```sh
python3 -m lockpaths verify focused.sqlite --history --against selected.sqlite
python3 -m lockpaths verify focused.sqlite --history --against selected.sqlite --against codec-history.sqlite --json
```

The first command verifies one of the two recorded generations. It checks the three positions in `focused.sqlite` against `selected.sqlite`, including the changed root in the last position. The JSON command then checks all three positions of `selected.sqlite` against `codec-history.sqlite`. Inspect `verified_generations` and `source_checks` to see what was compared.

A report can be internally consistent while omitting a dependency from a package that now appears to have none. The [cross-file check](reports.md#checking-a-history-against-its-sources) compares the complete outgoing dependency list of each retained package. Incoming edges from outside a narrowed selection may legitimately be missing.

## Look up a change in SQL

The `change_events` view has one row per event. The following query on `codec-history.sqlite` gives 15 changes from build 1 to 2 and 13 changes from build 2 to 3. A version set change contributes one event per package name.

```sql
SELECT step AS from_build, step + 1 AS to_build, COUNT(*) AS changes
  FROM change_events
 GROUP BY step ORDER BY step
```

Find the versions behind those events with a second query.

```sql
SELECT step, name, version, kind
  FROM version_changes
 WHERE name = 'codec'
 ORDER BY step, version
```

At step 1 the release `1.0.0` leaves and `3.0.0-beta.1` arrives. At step 2 the prerelease leaves. The set retains `2.0.0` throughout. Version changes group by name across sources. Use the IDs in `package_changes` for exact additions and removals, including same-version source switches.

The next query finds links lost by a named consumer and the affected dependency versions.

```sql
SELECT e.step, a.name, b.name, b.version
  FROM edge_changes e
  JOIN packages a ON a.package_id = e.dependent_id
  JOIN packages b ON b.package_id = e.dependency_id
 WHERE a.name = 'capture' AND e.kind = 'edges_removed'
 ORDER BY 1, 2, 3, 4
```

The result includes the removal of `capture → codec 1.0.0` at step 1. The [change view reference](reports.md#sqlite-change-views) explains NULL values, exact IDs and role changes.
