# Cargo.lock comparison

**Changes detected.**

| Snapshot | Selected root | Packages | Edges |
| --- | --- | ---: | ---: |
| Before | `app@0.4.0::local` | 8 | 9 |
| After | `app@0.4.0::local` | 7 | 9 |

**Package IDs** +1 / -2  **Edges** +4 / -4

**Version sets changed** 1  **Role changes** 1  **Checksum changes** 0

Source aliases apply only to this comparison.

## Direct dependencies (1)

| Package | Before | After |
| --- | --- | --- |
| `bits` | (none) | `bits@0.1.0::registry+source-1` |

## Duplicate version groups (1)

| Package | Before | After |
| --- | --- | --- |
| `codec` (resolved) | `1.0.0, 2.0.0` | `2.0.0` |

## Sources at unchanged versions (1)

| Package | Before | After |
| --- | --- | --- |
| `stamp@0.3.0` | `git+source-1` | `git+source-2` |

## Direct and transitive roles (1)

| Package | Before | After |
| --- | --- | --- |
| `bits@0.1.0::registry+source-1` | `transitive` | `direct` |

<details>
<summary>Package identities by name (2)</summary>

| Package | Before | After |
| --- | --- | --- |
| `codec` | `codec@1.0.0::registry+source-1, codec@2.0.0::registry+source-1` | `codec@2.0.0::registry+source-1` |
| `stamp` | `stamp@0.3.0::git+source-1` | `stamp@0.3.0::git+source-2` |

</details>

<details>
<summary>Consumer relationships (5)</summary>

- `app → bits` (added)
  - **Before** (none)
  - **After** `app@0.4.0::local` → `bits@0.1.0::registry+source-1`
- `capture → codec` (dependency IDs changed)
  - **Before** `capture@0.8.0::local` → `codec@1.0.0::registry+source-1`
  - **After** `capture@0.8.0::local` → `codec@2.0.0::registry+source-1`
- `codec → bits` (consumer IDs changed)
  - **Before** `codec@1.0.0::registry+source-1` → `bits@0.1.0::registry+source-1`, `codec@2.0.0::registry+source-1` → `bits@0.1.0::registry+source-1`
  - **After** `codec@2.0.0::registry+source-1` → `bits@0.1.0::registry+source-1`
- `export → codec` (dependency IDs changed)
  - **Before** `export@0.6.0::local` → `codec@1.0.0::registry+source-1`
  - **After** `export@0.6.0::local` → `codec@2.0.0::registry+source-1`
- `export → stamp` (dependency IDs changed)
  - **Before** `export@0.6.0::local` → `stamp@0.3.0::git+source-1`
  - **After** `export@0.6.0::local` → `stamp@0.3.0::git+source-2`

</details>

## Trace `codec`

**Before** (present)

- `app@0.4.0::local` → `capture@0.8.0::local` → `codec@1.0.0::registry+source-1` (transitive, depth 2)
  - **Direct dependents** `capture@0.8.0::local`, `export@0.6.0::local`
  - **Direct dependencies** `bits@0.1.0::registry+source-1`
- `app@0.4.0::local` → `preview@0.2.0::local` → `codec@2.0.0::registry+source-1` (transitive, depth 2)
  - **Direct dependents** `preview@0.2.0::local`
  - **Direct dependencies** `bits@0.1.0::registry+source-1`

**After** (present)

- `app@0.4.0::local` → `capture@0.8.0::local` → `codec@2.0.0::registry+source-1` (transitive, depth 2)
  - **Direct dependents** `capture@0.8.0::local`, `export@0.6.0::local`, `preview@0.2.0::local`
  - **Direct dependencies** `bits@0.1.0::registry+source-1`

| Consumer | Before | After |
| --- | --- | --- |
| `capture@0.8.0::local` | `codec@1.0.0::registry+source-1` | `codec@2.0.0::registry+source-1` |
| `export@0.6.0::local` | `codec@1.0.0::registry+source-1` | `codec@2.0.0::registry+source-1` |
