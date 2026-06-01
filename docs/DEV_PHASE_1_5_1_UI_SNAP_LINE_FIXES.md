# DEV PHASE 1.5.1 - UI / Snap / Line Fixes

## Scope

This phase focuses on small usability fixes after the 1.5.0 stable baseline.
No push/pull kernel code was changed.

## Changes

1. Sidebar sections are collapsible.
   - Workspace / unit settings is now collapsed by default.
   - Basic tools, edit tools, guide settings, curve/mesh, diagnostics, log/debug, help, shortcuts and status use expandable headers.

2. Line tool standalone-line fix.
   - A free-space two-click line is now written immediately as a visible loose edge.
   - The tool resets for the next independent line instead of requiring Enter to create geometry.
   - Face/profile cutting behavior is preserved.

3. Unified snap colors.
   - Vertex / endpoint / guide point: green.
   - Edge midpoint: red.
   - Edge point / guide line: cyan.
   - Face center / object origin / bounds center: yellow.
   - Applied to line, rectangle, circle/polygon, arc and Move marker coloring.

4. Move-to-guide acquisition tuned.
   - Wider guide-line acquisition radius.
   - Guide line can win over weaker generic snaps more easily near the cursor.

## Safety

- Push/Pull kernel and topology route were not modified.
- Existing unit tests pass.
