# Personal Fishing Interface and Task Configuration

v0.6.0 starts from MaaPetit v0.2.6-beta.8. The repository-root `interface.json` uses MaaFramework ProjectInterface v2. It declares controllers, assets, the Python Agent, task groups, and included fragments. The client and MCP use that manifest, not tasks copied from older user configuration. Fragments live at the runtime root, not inside `resource/`.

## Fragments and runtime entries

| Fragment | Purpose |
| --- | --- |
| `options/GameKeys.json` | Game keys and dialogue protection |
| `options/Runtime.json` | Focus, power, display, camera, inference, reconnection, and character position calibration |
| `options/MacOSHost.json` | macOS host settings |
| `tasks/StartGame.json` | Windows and macOS game launch pre-actions |
| `tasks/Fishing.json` | Five fishing plans, aim calibration, and calibration cache clearing |
| `tasks/Presets.json` | Built-in fishing plans |
| `tasks/Exploration.json` | Always-on assist options |

| AutoFlow plan | Task ID | Pipeline entry |
| --- | --- | --- |
| Coastal Patrol | `fishing_coastal` | `MaaPetit_CoastalFishing` |
| Galactic Bazaar Bridge | `fishing_bazaar_bridge` | `MaaPetit_BazaarBridgeFishing` |
| Pond Patrol | `fishing_inland_lake` | `MaaPetit_InlandLakeFishing` |
| Straight Return | `fishing_summit` | `MaaPetit_PersonalRoute` |
| Island Loop (experimental) | `fishing_ring` | `MaaPetit_PersonalRoute` |

`fishing_summit` is a compatibility ID for Straight Return, not an implementation of the retired summit plan. Save `personalFishing` with each personal plan; the native queue does not guess a route if it is missing. Calibration and cache clearing are supporting actions, not AutoFlow plans. `MaaPetit_Exploration` is the separate always-on assist entry: dialogue, reeling, food, jumping, sprinting, catch statistics, and claiming Loomi Footprints when manually opened.

## Options

- The manifest appends `task`, `pretask`, `preset`, `global_option`, and `setting` in import order and merges `option` definitions by key. Keep keys unique.
- A `select` applies the chosen case's `pipeline_override`; a `switch` maps to `Yes`/`No`; a `checkbox` combines the selected cases; an `input` validates and substitutes the typed fields. Selected cases may expose nested `option` arrays.
- Refer directly to the JSON definitions for defaults and targets, and to `resource/i18n/` for `$key` labels. The client maintains separate locale catalogs for menus, help, and fishing statistics.
- The personal AutoFlow layout groups General Settings, Plan Settings, and Advanced Parameters. The groups do not change upstream values or routing. See the [beta.8 option inventory](../../../client/tests/personalBeta8.test.ts) and [Test & Logs module](../../../releases/test-and-logs/INTEGRATION.md).

## Local boundary

The desktop and Web clients run only supported entries. MCP can read the local fishing guide and configuration. Opt-in writes are limited to supported local configuration fields. Diagnostic captures and exports are local; users decide if and where to share them. The personal desktop checks its fixed repository and installs newer releases only after two confirmations. Interface metadata cannot configure an update host or enable diagnostics upload.

Run `python scripts/release.py check` to verify imports, localized labels, resources, and packaging scope.
