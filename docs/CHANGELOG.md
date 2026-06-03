# Changelog

## v1.5 Release
- Release build based on the stabilized v1.5.49 prototype line.
- Removed the operation record / debug logger from the release package and UI.
- Keeps the v1.5.27 Push/Pull baseline behavior while adding the later stable tool improvements.

## v1.5.49
- Improved the 3D Text edit dialog with drag/slider controls beside the unit-aware text inputs for base size, character spacing, text box width/height, thickness, bevel, line spacing, and selected-character size.
- The unit text fields remain available for precise numeric input; dragging a slider now writes the matching unit-formatted value back into the text field.
- When a generated SU 3D Text character object is selected in the viewport while editing, the selected-character index and size controls now sync to that character and stay selected through live preview rebuilds.
- Keeps normal Push/Pull, Batch Push/Pull, Follow Me, Move, and other existing tools unchanged from v1.5.48.

## v1.5.48
- Fixed the 3D Text edit dialog registration failure on Blender 5.1 caused by a dynamic font `EnumProperty` using a string default.
- Restored normal 3D Text input/editing by changing font selection to a registration-safe font file path property.
- Added defensive property reads in the 3D Text edit dialog so live preview and per-character size controls do not crash during reload edge cases.
- Keeps normal Push/Pull, Batch Push/Pull, Follow Me, Move, and other existing tools unchanged from v1.5.47.

## v1.5.47
- Reworked 3D Text activation for secondary editing: selecting an existing SU 3D Text parent, character, frame, or anchor and activating the tool now opens the edit dialog instead of creating new text.
- Moved per-character size adjustment into the main 3D Text edit dialog with selected-character index and scale controls.
- Font selection is now surfaced earlier in the edit dialog, with the live viewport text acting as the font preview while changing fonts.
- Added generated snap-point mesh anchors for SU 3D Text bounds so Move can snap to text origin, box corners, edge midpoints, and title bounds.
- Move now promotes selected SU 3D Text child objects to their parent, so moving the frame, a character, or an anchor moves the whole text group.
- Removed the separate "single character size" sidebar entry from the normal 3D Text workflow.
- Added tests for SU 3D Text child-selection normalization.

## v1.5.46
- Fixed 3D Text registration on Blender 5.1 by replacing the Text datablock pointer property with a searchable text-block name field.
- Fixed 3D Text creation on Blender 5.1 by choosing a supported text `align_y` enum instead of hard-coding `BASELINE`.
- Added an enum compatibility test for text vertical alignment.
- Updated floating toolbar default icons: Select `↗`, Offset `◎`, Follow Me `⇢`, and 3D Text `🆃`.
- Keeps normal Push/Pull, Batch Push/Pull, and Follow Me files unchanged from v1.5.45.

## v1.5.45
- Fixed 3D Text creation failure on Blender 5.1 by removing the unsupported `empty_display_type='FONT'` assignment.
- Reworked the 3D Text workflow into a viewport placement tool: click to place title text, or drag a text box for paragraph text.
- Text boxes now create a visible frame and four corner anchors, and text automatically wraps inside the box width.
- The edit dialog now uses the add-on's configured unit labels for length fields and live-updates the viewport preview while values change.
- Added text box width/height controls, large-text Text datablock support, and a font selector that updates the viewport text font.
- Added tests for text wrapping and text-box layout behavior.
- Keeps normal Push/Pull, Batch Push/Pull, and Follow Me files unchanged from v1.5.44.

## v1.5.44
- Added an enhanced 3D Text tool built on Blender native FONT objects.
- Creates an editable `SU_3D_Text` parent with one native Text object per character, enabling per-character size control.
- Supports global base size, character spacing, line spacing, text thickness, bevel depth, and left/center/right alignment.
- Added edit operators for selected SU 3D Text and per-character size adjustment.
- Added sidebar and floating toolbar entries for the 3D Text workflow.
- Keeps normal Push/Pull, Batch Push/Pull, and Follow Me files unchanged from v1.5.43 unless required by tool registration.

## v1.5.43
- Fixed Follow Me sweep creation failure on Blender versions whose Curve `fill_mode` enum uses `BOTH` instead of `FULL`.
- The profile curve fill mode now chooses the first supported enum from the current Blender runtime, preserving compatibility across supported versions.
- Added tests for the Follow Me curve fill-mode compatibility path.
- Keeps normal Push/Pull and Batch Push/Pull files unchanged from v1.5.42.

## v1.5.42
- Fixed Follow Me path collection when the selected profile mesh is mixed with the selected path.
- Follow Me now tries to recollect the path while excluding the clicked profile object before sweeping.
- Added Follow Me interaction logs for invoke, hover, confirm, path recollect, sweep success, and sweep failure.
- Localized Follow Me HUD/status/report text through Blender's translation system, with Chinese fallback from the add-on dictionary.
- Keeps normal Push/Pull files unchanged from v1.5.41.

## v1.5.41
- Added a first-pass SU-style Follow Me tool.
- Workflow: preselect a continuous path, activate Follow Me, then click a mesh face profile.
- Uses Blender native Curve bevel object generation under the hood and converts the result to Mesh by default.
- Supports selected Mesh edges, Curve paths, and Arc curves as path input.
- Keeps normal Push/Pull files unchanged from v1.5.40.

## v1.5.40
- Enhanced the Line tool so a newly drawn connector can close a profile using existing loose mesh edges and copied arc curves.
- Supports filling the user's two target cases: two parallel copied lines connected at both ends, and two copied arcs connected at both ends.
- Keeps normal Push/Pull files unchanged from v1.5.39.

## v1.5.39
- Improved complex-scene performance when entering or using the SU workspace.
- Changed the default SU workspace wire overlay to off and reduced the default wire opacity for users who enable it.
- Added a complex-scene guard that skips full-scene wire overlay when the current scene has many mesh objects or mesh elements.
- Made the guide overlay handler lazy so scenes without SU guides do not keep a guide draw callback alive.
- Removed automatic guide visual refresh during add-on registration; the manual refresh operator remains available.
- Keeps normal Push/Pull files unchanged from v1.5.38.

## v1.5.38
- Fixed Batch Push/Pull preview/HUD not refreshing during modal interaction.
- Batch Push/Pull now tags the View3D for redraw after activation, begin, mouse movement, numeric input, and Ctrl copy toggles.
- Keeps normal Push/Pull files unchanged from the no-batch baseline.

## v1.5.37
- Improved Batch Push/Pull interaction while keeping normal Push/Pull files unchanged.
- Replaced the coarse screen-pixel distance fallback with the same ray-to-normal-axis distance strategy used by the normal Push/Pull interaction.
- Added SU-style batch HUD text, mouse-side distance/input feedback, and clearer numeric-input guidance.
- Cleaned up batch preview outlines so selected and moved face loops render more predictably during drag.

## v1.5.36
- Rebuilt from the v1.5.34 no-batch baseline after the v1.5.35 RNA activation issue.
- Added Batch Push/Pull as an independent `SUBaseTool` operator instead of subclassing `SUPushPullTool`.
- Added a lazy-loaded `core/batch_pushpull_ops.py` backend; it is not imported during add-on startup.
- Kept normal Push/Pull files unchanged from the no-batch baseline: `tools/pushpull_tool.py`, `core/mesh_ops.py`, `core/pushpull_ops.py`, and `core/pushpull_kernel.py`.
- Removed the risky registered-operator inheritance path that could make Blender report `unable to get Python class for RNA struct 'SU_MODE_OT_pushpull_tool'`.

## v1.5.34
- Restored `core/mesh_ops.py` normal single-face Push/Pull backend to the v1.5.27 baseline.
- Kept `push_pull_faces_batch()` as a standalone backend used only by `tools/batch_pushpull_tool.py`.
- Renamed the toolbar entry to `批量推拉(独立)` to reduce confusion with the normal Push/Pull tool.
- Normal `P` / `su_mode.pushpull_tool` no longer depends on any batch selection or batch backend code path.


## v1.5.33 - Separate Batch Push/Pull from normal Push/Pull

- Restored `tools/pushpull_tool.py` to the v1.5.27 single-face Push/Pull baseline so normal Push/Pull no longer reads batch selections.
- Added standalone `tools/batch_pushpull_tool.py` registered as `su_mode.batch_pushpull_tool`.
- Batch Push/Pull now has its own toolbar / panel entry and only runs when the user explicitly chooses the batch tool.
- Batch mode supports selected faces, selected vertices/edges that fully define faces, and selected single-face mesh objects.
- Batch mode pushes each face along its own normal and supports numeric input / Ctrl copy mode through the existing Push/Pull interaction shell.

# v1.5.32 - Push/Pull batch selection guard

- Fixed a regression where normal single-face Push/Pull could accidentally enter batch mode after drawing a split line on a cube.
- Push/Pull now trusts object-mode polygon selection flags only when the SU Select tool explicitly marked a face/edge/vertex selection.
- Plain object selection no longer turns stale mesh selection flags into a 5-face batch Push/Pull.
- Intended batch Push/Pull remains available after the Select tool selects multiple faces or box-selects vertices/edges that fully define faces.
- Single-face Push/Pull keeps the v1.5.27 behavior baseline and all v1.5.30 HUD number highlighting remains unchanged.


# v1.5.31 - Push/Pull baseline restore + batch push/pull

- Restored the single-face Push/Pull behavior to the v1.5.27 baseline.
- Kept the v1.5.30 all-tools HUD live-number highlight work.
- Re-applied batch Push/Pull on top of the v1.5.27 Push/Pull baseline.
- Batch Push/Pull works from selected faces and from box-selected vertices/edges that form complete faces.
- Batch Push/Pull uses each selected face group's own normal direction while preserving numeric input and Ctrl copy/segment mode.


## v1.5.30 - Realtime numeric HUD color pass

- Extended the high-contrast realtime numeric HUD beyond Push/Pull.
- Move, Offset, Rotate, Guide/Tape Measure, Rectangle, Circle, Polygon, Line, and Flip now render live values with the dedicated cyan-green measurement color.
- Kept ordinary tool hints, snap labels, and mode text in their original subdued colors so changing numbers stand out in the viewport.
- No geometry or batch push/pull behavior changes from v1.5.29.

## v1.5.29 - Batch Push/Pull per-face normals and HUD distance color

- Batch Push/Pull now pushes each selected face along its own face normal by the same signed distance.
- Adjacent selected faces with matching normals are grouped into one region so coplanar batch selections stay clean.
- Push/Pull HUD now draws the live distance with a dedicated high-contrast cyan color, separate from normal hint text.
- Batch Push/Pull HUD explicitly shows “各自法向” when multiple faces are selected.


## v1.5.28 - Batch Push/Pull and Tape Measure

- Added batch Push/Pull: when the Select tool has selected multiple faces, or a box selection has selected vertices/edges that fully define faces, Push/Pull now detects the face region and pushes/pulls all selected faces together.
- Batch Push/Pull supports the existing numeric input flow. The active clicked face supplies the push direction; the selected face set supplies the region.
- Added `su_mode.tape_measure_tool` as a dedicated SU-style Tape Measure wrapper around the existing Guide/Measure tool. It supports two-point measurement, numeric distance input, edge offset construction guides, and Ctrl toggling between guide creation and measure-only mode.
- Added Tape Measure to toolbar, panel, help text, and SU hotkey routing (`T`).


## v1.5.26 - Restore release Line Tool

- Restored `tools/line_tool.py` to the v1.3 release implementation, per request.
- Kept all other v1.5.25 push/pull and tooling changes unchanged.


## v1.5.25 - Push/Pull complex split rect route and Line free-draw fix

- Push/Pull: complex outward shell faces after an inward split recess now try the clean rectangular SU-region builder even when coplanar neighbours are present. This removes the v1.5.24 skip that allowed model 2 to fall back to dirty stretch/native topology and create diagonal ghost panels.
- Line tool: free-space single segments now become a real live SU_Edges object immediately after the second click while still allowing continuous drawing.
- Line tool: closing a free-space polyline deletes the live edge preview and creates a standalone SU_Face; closing detection no longer depends only on the last mouse-move close flag.

## v1.5.24 - Push/Pull complex shell rectangular split fix

- Fixed the inward-first split-cube model 2 path where the second outward push was routed to complex-shell stretch and produced large diagonal ghost panels.
- Positive outward pulls on exposed complex shell faces now first use the clean rectangular split-region builder, matching the semantic route already used by the mirrored split-side branch.
- Kept the already-correct model 1 route intact: clean coplanar outward split faces still use the restored release CSG route, and the following inward shell push still uses topology translation.
- Added diagnostic console marker `V12.39 complex shell rectangular split push` for this narrow route.


## v1.5.23 - Push/Pull mirrored split rectangular region fix

- Fixed inward-first split-side Push/Pull model 2 by rebuilding the clicked split panel from its clean rectangular envelope instead of extruding the repaired BMesh footprint.
- Added a narrow rectangular-region Push/Pull builder for split-side inward recesses and mirrored outward pulls.
- Keeps the already-correct model 1 route intact while preventing CSG/native region extrusion from creating large diagonal panels.


## v1.5.22 - Push/Pull mirrored split topology route

- Reworked the inward-first split-side mirrored Push/Pull case.
- The logged pattern `face_normal_points_inward=true` + complex shell + negative signed distance is now normalized to a local topology region extrusion rather than CSG.
- Avoids feeding repaired post-recess face footprints into Boolean prisms, which caused oversized diagonal panels in model 2.
- Added a mesh-level detector for mirrored split shell outward pulls and routes them through the previous-release region extrusion semantics with the start cap removed.


## v1.5.21 - Push/Pull mirrored split execution vector

- Fixed the inward-first split-cube case where the lower face is geometrically pulled outward but reports an inward-facing normal.
- Normalizes mirrored split-side CSG execution from negative-distance DIFFERENCE to positive-distance outward UNION.
- Added Push/Pull log fields: `mirrored_split_outward`, `execution_distance`, and `execution_normal_world`.


## v1.5.19 - Push/Pull split stretch fallback fix

- Fixed a crash/fallback inside `_stretch_face_like_su()` caused by reading `face.normal` after the source BMesh face had already been removed.
- This prevented the intended topology route from running in the inward-first split-cube model 2 sequence and caused fallback to CSG, leaving the residual ghost/start panel.
- Captures the source face normal before rebuilding the local Push/Pull region, so both the first inward recess and second outward pull stay on the SU-style stretch path.


## v1.5.18 - Push/Pull inward-first split stretch route

- Optimized the remaining failing split-side Push/Pull case: upper half pushed inward first, lower half pushed outward second.
- Routed shallow inward coplanar split faces through the SU stretch builder instead of native region extrusion, so the first recess does not leave a start/repair panel.
- Routed complex outward shell faces after a recess through the same SU stretch builder instead of Boolean/native region extrusion.
- Preserved the already-correct outward-first split-side model route and existing Ctrl copy, offset ring, through-hole, reference snap and double-click repeat behavior.


## v1.5.16 - Push/Pull inward-first split cleanup

- Routed split/coplanar inward Push/Pull through the SU-style local topology recess path instead of CSG, avoiding Boolean repair diagonals before the second outward push.
- Kept outward split subfaces on the restored release CSG route, preserving the already-correct model 1 behavior.
- Made continuous edge-point inference visual-only for Push/Pull distance. Vertices, edge midpoints, face centers, and origins can still drive distance, while arbitrary edge points no longer inject values such as -1.165 that skew split-cube results.
- Added diagnostic log reason `continuous_edge_point_visual_only` for rejected edge-point distance snaps.

## v1.5.15 - Push/Pull inward-first split-side outward extrusion fix

- Fixed the remaining model 2 split-side case: after pushing the upper half inward, pushing the lower exposed shell face outward no longer uses vertex-only face translation when neighbouring panels are complex.
- Complex outward shell faces now fall through to SU-style local face-region extrusion, preserving the recess and avoiding slanted/transparent ghost panels.
- Updated routing reason text so debug logs distinguish simple shell translation from complex local extrusion.

## v1.5.14 - Push/Pull split-side inward-first recovery

- Fixed the split-cube order where the upper half is pushed inward first and the lower half is then pulled outward: the second exposed shell face now routes to the SU face-translation topology path instead of Boolean union when its side neighbours can be safely stretched.
- Added shell-face translation capability analysis to the Push/Pull topology logger: `can_translate_shell_along_normal` and `has_complex_adjacent_topology` are now recorded in execution logs.
- Kept the stable release CSG route for coplanar split-face outward pushes, so the already-correct lower-outward then upper-inward model is not disturbed.
- Added regression tests for safe shell-outward topology routing and unsafe-shell CSG fallback.

## v1.5.12 - Push/Pull split-side release route and snap inference overlay

## v1.5.13 - Push/Pull release-route rollback and guarded inference snaps

- Restored the v1.3 release-style split-side Push/Pull geometry route for the cube-side cases where one half is pushed outward and the other half is pushed inward.
- Removed the experimental split-face local-stretch execution path that could generate large ghost-like planes or unstable perspective-mode geometry.
- Restored inward-only shell-face translation with the proven release guard: neighbouring faces must be side panels perpendicular to the push normal.
- Kept newer features: Ctrl copy/segment mode, exact distance input, double-click repeat, annular offset band Push/Pull, through-hole snap, floating toolbar, and custom SU session shortcut.
- Hardened Push/Pull special point inference: endpoint/midpoint/face-center/world-origin snaps now use coloured feedback but cannot hijack the push distance unless they are close and direction-consistent.
- Added Push/Pull interaction logging so future Blender operation logs include begin, drag distance, snap changes, selected backend, topology kind, reference snaps, and execution result.


- Restored the release-style CSG route for solid split/shell outward Push/Pull cases, while keeping topology routes for free faces, planar offset sheets, inner-loop/ring regions and through-hole operations. This targets the side-face models where lower/upper split regions are pushed in alternating directions.
- Fixed Push/Pull start normal capture so normal selection no longer depends on a repeat-click helper variable.
- Added Push/Pull special-point inference based on the same snap engine used by Move: world origin, vertices, edge midpoints, edge points, face centers, object origins and guide points now show colored feedback and can drive the constrained Push/Pull distance.
- Added near-cursor colored snap labels and 3D cross markers, using the same color vocabulary as Move: vertex/endpoint green, midpoint red, edge/guide cyan, face/origin yellow.

## v1.5.11 - Push/Pull split-face ordering and double-click repeat

- Refined Push/Pull for side faces split by a line: lower-outward then upper-inward and upper-inward then lower-outward now route through a SketchUp-style subface stretch path.
- Added a planarity dry-run before whole shell-face translation to avoid twisted side panels after previous local Push/Pull operations.
- Double-click repeat now stores the last Push/Pull as a world delta vector as well as a scalar distance, improving repeated typed-distance pushes on top faces.


## v1.5.10 - Push/Pull SU Probe Parity

- Push/Pull Ctrl now behaves as a SketchUp-style toggle: tap Ctrl to show/enable copy/segment mode, tap again to return to default stretch mode.
- Ctrl copy mode now reaches the topology backend, preserves the start face, and creates the expected horizontal/segment edge instead of translating the shell face.
- Double-click repeat is routed correctly for Push/Pull, including repeated fixed-distance pushes after numeric input.
- Reference-face inference now aligns the moving face to a parallel reference plane using the hit plane coordinate instead of a center-to-center guess.
- Through-hole detection now clamps overshoots to the opposite face, improving rectangle, triangle and circular offset hole cuts.
- Added a planar annular-region Push/Pull path so offset rectangle/circle outer faces are pushed as one SketchUp-style ring rather than as a single Blender segment.

# v1.5.8


## v1.5.9 - Push/Pull outward stability and one-key SU session shortcut

- Push/Pull: shell/split/copanar outward operations now prefer the topology stretch/extrude path with CSG as fallback.
- Push/Pull: whole exposed shell faces stretch in both directions, reducing Boolean artifacts during outward pulls.
- Push/Pull: stabilized drag sign using the screen-projected push axis and snapped tiny axis-normal drift.
- Settings: added configurable one-key shortcut for entering/exiting SU Mode and the SU Modeling workspace. Default is F8.

- 修复画线工具自由空间第一段后立即重置的问题，支持连续折线绘制。
- 闭合折线现在会优先切入已有面，失败时创建独立面。
- 修复 Enter 被基础 Modal 路由截走导致开放折线无法正确结束的问题。
- 左侧工具栏升级为可拖拽浮动工具栏，默认避开 Blender 原生左侧工具栏。
- 工具栏支持位置、列数、锁定、折叠、显示/隐藏、排序、自定义文字和图标字符。

# v1.2.13

- 修复分割立方体侧面默认 Push/Pull 后仍显示 Ctrl 式竖向 seam 的问题：改为局部共面侧面 n-gon 重建，不做全局 dissolve。
- 保留 v1.2.12 的稳定闭合实体、矩形/三角/圆柱贯穿挖洞路径。
- 继续为后续 Ctrl 推拉保留起点面/分段 seam 语义。

## v1.2.12

- Replaced destructive side-seam dissolve with hidden seam marking for SU default non-Ctrl Push/Pull.
- Kept v1.2.10/v1.2.11 closed-solid extrusion paths to avoid open shells.
- Added screen-space drag fallback and signed numeric input support for inward/outward push direction.
- Preserved successful rectangle/triangle/cylinder through-hole paths.

## v1.2.11

- 修复 v1.2.10 中“上方面向内推拉没有效果”的问题：实体外壳面反向推拉恢复真实面位移。
- 新增 SU 默认非 Ctrl 推拉的局部侧面 seam 清理：只处理当前推拉附近、共面、非 cap 的侧面边，避免把矩形/圆柱/贯穿洞路径再次破坏。
- 保留 v1.2.10 的闭合实体外推路径和 v1.2.7+ 的矩形/三角/圆柱贯穿挖洞路径。

## v1.2.10

- Replaced the destructive v1.2.9 local dissolve attempt with a SU-default stretch path for non-Ctrl Push/Pull.
- Adjacent non-coplanar faces are rebuilt against the moved face instead of adding overlapping tunnel walls.
- Connector walls are created only on free edges or edges shared with coplanar neighbours, matching the split-face Push/Pull behavior more closely.
- Kept the v1.2.7-v1.2.8 through-hole cap cleanup path unchanged.



## v1.2.6 - Push/Pull shell move and cap cleanup

- Restored a conservative clean-shell-face move path for inward push/pull, preventing split cube faces from producing tunnel-like extra panels.
- Added plane-containment cap cleanup for through-hole operations, so rectangle and triangle offset holes remove triangulated bottom caps instead of only exact-loop caps.
- Kept coplanar edge dissolve disabled to preserve valid cube/cylinder side walls.
- Updated package metadata and tests for the safer Push/Pull regression path.
# CHANGELOG


## v1.2.2 - Push/Pull topology kernel boundary

- Added `core/pushpull/` package for pure Push/Pull helpers, face context extraction, topology classification, and execution routing.
- Updated `pushpull_kernel.py` to delegate BMesh face inspection to `FaceContext` while preserving the previous public API.
- Added projected-loop validation to through-hole back-face detection to avoid center-only false positives.
- Added 8 pure unit tests for loop geometry, validators, topology classification, and fallback execution.
- Updated add-on metadata/version to `1.2.2`.

## v1.1.4 - Phase 1 Complete Baseline

- 标记 Phase 1 Architecture Foundation 完成。
- 新增 `docs/KNOWN_ISSUES.md`，集中记录 Push/Pull 已知问题。
- 新增 `docs/PHASE1_COMPLETION_REPORT.md`，用于移交 Phase 1 结果。
- 明确 Push/Pull 工具进入 Phase 1.2 专项重构，不再在 Phase 1 继续零散补丁。
- 保持 v1.1.x 架构地基：workspace / FSM / transaction / tests。


## v1.1.3 Workspace / Unit / HUD Hotfix

- 强化 SU Modeling 工作区隐藏时间轴逻辑，修复 Blender 4.x 下 area_close override 不完整导致时间轴仍显示的问题。
- 统一交互型尺寸输入单位：画线、矩形、圆/多边形、偏移、推拉均优先使用面板里的“默认输入单位”。
- HUD 距离显示改为跟随默认单位显示，不再固定显示 mm。
- 去除推拉工具 HUD 中残留的内部版本信息显示路径。

# Changelog

## v1.5.21 - Push/Pull mirrored split-face normal fix

- Fixed the inward-first split-side sequence where the lower exposed panel could report an inward-facing face normal after the first recess.
- The router now detects this flipped-normal shell state and treats the following negative-signed pull as the mirrored version of model 1's outward split-face push.
- That mirrored case now uses the restored release CSG route instead of the inward shell translation path, preventing the large ghost/diagonal panels seen in model 2.
- Added push/pull diagnostics field `face_normal_points_inward` and unit coverage for the mirrored split route.

## v1.5.17 - Push/Pull inward-first split shell route

- Fixed the remaining model-2 split-side Push/Pull case: after the upper half of a split cube side is pushed inward, the lower exposed shell face pulled outward now routes to SU-style local region extrusion instead of restored CSG.
- This avoids Boolean start-cap / repair-panel artifacts while preserving the already correct model-1 path.
- Added a routing regression for complex shell outward pushes where direct face translation is unsafe.


## v1.1 Architecture Foundation

### Added

- Added `core/fsm.py` lightweight state machine.
- Added `ops/transaction.py` transaction safety helper.
- Added `workspace/` module for creating/switching the `SU Modeling` workspace.
- Added `tests/` test skeleton.
- Added `docs/DEV_PHASE_1.md`.

### Changed

- Updated add-on metadata to v1.1.0.
- Formal tool registration now excludes debug/snap test tools by default.
- Added SU workspace entry button to the N-panel.
- `line_tool.py` now has initial FSM integration.
- `line_tool.py` and `rectangle_tool.py` now use the transaction wrapper for basic geometry commits.

### Moved

- Moved snap/debug tools to `debug/`.
- Moved `line_tool_topology.py` and `nap_rectangle_tool.py` to `debug/` for safety review.

### Removed

- Removed `__pycache__` and `.pyc` files from the packaged release.

## v1.1.1 Hotfix

- Added add-on preferences for default input unit and SU workspace persistence.
- Added automatic SU Modeling workspace restore on Blender startup when enabled.
- Added SU workspace options to hide Timeline and enable wire overlay by default.
- Added a unit settings tool in the SU Mode panel.
- Cleared stale HUD/status state when switching tools.
- Removed visible internal tool version labels from production HUD/status text.
- Changed Push/Pull execution priority to topology-aware legacy push/pull first, with CSG fallback only when needed, to reduce Boolean artifacts on split faces and offset circular faces.

## v1.1.2 PushPull Hotfix

- 去除圆/多边形、圆弧、移动工具 HUD 中的内部版本号显示。
- 移动工具完成一次移动后立即结束工具状态，降低连续误移风险。
- 推拉工具调整负向非贯穿推拉策略：普通内推优先 CSG，贯穿开洞继续使用 topology legacy 路径。
- 矩形贯穿开洞底面重建优化：优先使用四边形环带面，减少扇形三角布线。

## v1.1.5 Offset / Workspace Hotfix

- 修复偏移工具输入数字时，小键盘 `NUMPAD_0` 穿透触发 Blender 原生相机视图的问题。
- 修复偏移工具 `_numeric_signed_offset` 单位解析中的上下文问题，确保默认输入单位继续生效。
- 强化 SU Modeling 工作区隐藏时间轴逻辑：关闭失败时自动将 Timeline 区域转换为 3D View，确保不再显示时间轴。

## v1.1.6 Rectangle HUD / PushPull V14 Rebase Hotfix

- 矩形工具在拖拽过程中实时显示宽度 × 高度 HUD。
- 推拉工具以用户提供的 V14 Hybrid 版本为基础重新合并优化。
- 保留参考面吸附、贯穿吸附、数字输入与 Overlay 预览能力。
- 推拉工具继续接入统一单位解析与单位格式化显示。
- 去除推拉工具用户可见 HUD 版本号。

## v1.2.0 Push/Pull Refactor Foundation

- 新增 `core/pushpull_intent.py`：推拉语义分类层。
- 新增 `core/pushpull_ops.py`：推拉执行路由层。
- 新增 `tests/test_pushpull_intent.py`：推拉意图分类单元测试。
- `pushpull_tool.py` 初步接入 FSM 状态：IDLE / HOVER / DRAGGING / TYPING / CONFIRMING。
- `pushpull_tool.py` 执行阶段改为调用 `core.pushpull_ops.execute_pushpull()`，不再在工具文件中直接选择 legacy / CSG。
- 新增 `docs/DEV_PHASE_1_2_PUSHPULL_REFACTOR.md`。

注意：本版是 Push/Pull 专项重构的架构起点，非最终几何内核完成版。


## v1.2.1 Push/Pull Topology Kernel

- Added `core/pushpull_kernel.py` as the explicit execution-plan boundary.
- Updated `core/pushpull_ops.py` to route through intent -> topology analysis -> execution plan -> backend.
- Added topology kinds: free single face, shell face, coplanar subface, inner loop, unknown.
- Added `tests/test_pushpull_kernel.py`.
- Added `docs/DEV_PHASE_1_2_1_TOPOLOGY_KERNEL.md`.

## v1.2.5

- Safety rollback for Push/Pull coplanar-edge dissolve that broke rectangle/circle extrusions.
- Strict cap cleanup for through-hole operations.
- Through-hole now rebuilds the back ring before deleting the front cap.
- Shell-face movement path disabled; conservative extrusion path used instead.
- Test import path made compatible with standard unittest discovery.


## v1.2.8

- Kept the successful v1.2.7 rectangle/triangle through-hole cap cleanup path.
- Added a narrow post-pass for shell-face inward push: dissolve only coplanar triangle diagonals attached to the moved face, fixing visible side triangular artifacts in the split-cube test without restoring the destructive global coplanar-edge dissolve from v1.2.4.
- Continued to avoid global dissolve so circle/cylinder, rectangle/cube and offset ring topology stay intact.


## v1.5.7

- Added viewport-left SU primary toolbar.
- Added toolbar customization settings in the SU side panel.
- Enhanced Guide tool as Tape Measure / Guide with measure-only mode.
- Added T shortcut for Guide / Tape Measure.


## v1.5.27 Line Tool Single-Line Commit

- Optimized Line Tool after restoring the release baseline.
- Free-space two-click lines are now written immediately to a live `SU_Edges` object, so a single standalone line is visible/real without pressing Enter.
- Continuous drawing still extends the same live edge object instead of creating duplicate meshes.
- Closed-loop creation removes the temporary live edges before creating/cutting the final face.
- Push/Pull and all other v1.5.26 behavior are unchanged.
