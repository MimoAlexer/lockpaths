# Cargo.lock workspace comparison

**Applications changed** 3 of 4  **Distinct dependencies** 9 → 9  **Links changed** 15

**Added** 0  **Removed** 0  **Moved** 2  **Coverage changed** 4

**Same users** · Role changes 0 · Checksum only 0 · Unchanged 3

Source aliases apply only to this comparison.

## Selected applications

| ID | Before | After | Direct | Transitive | Edges |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | `desktop@1.0.0::local` | `client@2.0.0::local` | 3 → 2 | 4 → 5 | 11 → 10 |
| 1 | `server@1.0.0::local` | `server@1.0.0::local` | 2 | 2 | 6 |
| 2 | `worker@1.0.0::local` | Not selected | 2 → – | 3 → – | 7 → – |
| 3 | Not selected | `importer@1.0.0::local` | – → 2 | – → 3 | – → 7 |

### Application changes

| ID | Root ID | Dependencies | Links | Role switches | Checksums |
| ---: | --- | ---: | ---: | ---: | ---: |
| 0 | Changed | +0 / -0 | +2 / -3 | 1 | 0 |
| 2 | Retired selection | +0 / -5 | +0 / -7 | 0 | 0 |
| 3 | New selection | +5 / -0 | +7 / -0 | 0 | 0 |

## Dependency changes (6)

D means direct and T means transitive. Brackets contain application IDs.

| Dependency | Before | After | Change |
| --- | --- | --- | --- |
| `bytes@1.4.0::registry+source-1` | `T[0,1,2]` | `T[0,1,3]` | coverage changed |
| `codec@1.0.0::registry+source-1` | `T[0,2]` | `T[0,3]` | coverage changed |
| `codec@2.0.0::registry+source-1` | `D[1] T[0]` | `D[1,3] T[0]` | coverage changed |
| `parser@1.2.0::registry+source-1` | `T[2]` | `T[3]` | moved |
| `plugin@0.7.0::local` | `D[2]` | `D[3]` | moved |
| `store@0.3.0::local` | `D[0,2] T[1]` | `T[0,1]` | coverage changed |

## Link changes (15)

The last two columns list the applications that reach each link.

| Consumer | Dependency | Before | After |
| --- | --- | --- | --- |
| `client@2.0.0::local` | `engine@0.9.0::local` | `-` | `[0]` |
| `client@2.0.0::local` | `ui@0.1.0::local` | `-` | `[0]` |
| `codec@1.0.0::registry+source-1` | `bytes@1.4.0::registry+source-1` | `[0,2]` | `[0,3]` |
| `codec@2.0.0::registry+source-1` | `bytes@1.4.0::registry+source-1` | `[0,1]` | `[0,1,3]` |
| `desktop@1.0.0::local` | `engine@0.9.0::local` | `[0]` | `-` |
| `desktop@1.0.0::local` | `store@0.3.0::local` | `[0]` | `-` |
| `desktop@1.0.0::local` | `ui@0.1.0::local` | `[0]` | `-` |
| `importer@1.0.0::local` | `codec@2.0.0::registry+source-1` | `-` | `[3]` |
| `importer@1.0.0::local` | `plugin@0.7.0::local` | `-` | `[3]` |
| `parser@1.2.0::registry+source-1` | `bytes@1.4.0::registry+source-1` | `[2]` | `[3]` |
| `plugin@0.7.0::local` | `codec@1.0.0::registry+source-1` | `[2]` | `[3]` |
| `plugin@0.7.0::local` | `parser@1.2.0::registry+source-1` | `[2]` | `[3]` |
| `store@0.3.0::local` | `bytes@1.4.0::registry+source-1` | `[0,1,2]` | `[0,1]` |
| `worker@1.0.0::local` | `plugin@0.7.0::local` | `[2]` | `-` |
| `worker@1.0.0::local` | `store@0.3.0::local` | `[2]` | `-` |

## Trace `store`

| Application | Snapshot | Role | Shortest route |
| ---: | --- | --- | --- |
| 0 | Before | direct | `desktop@1.0.0::local` → `store@0.3.0::local` |
| 0 | After | transitive | `client@2.0.0::local` → `engine@0.9.0::local` → `store@0.3.0::local` |
| 1 | Before | transitive | `server@1.0.0::local` → `engine@0.9.0::local` → `store@0.3.0::local` |
| 1 | After | transitive | `server@1.0.0::local` → `engine@0.9.0::local` → `store@0.3.0::local` |
| 2 | Before | direct | `worker@1.0.0::local` → `store@0.3.0::local` |
| 2 | After | – | Not selected |
| 3 | Before | – | Not selected |
| 3 | After | – | No matching route |
