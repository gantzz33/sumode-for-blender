# v1.5.19 Push/Pull Stretch No-Fallback Fix

The v1.5.18 route selection was correct for the inward-first split-cube case, but the topology executor fell back to CSG because `_stretch_face_like_su()` removed the source face before using `face.normal.copy()` to orient the new cap.

This version captures the source face normal before any face deletion. The SU-style stretch builder can now finish successfully, avoiding the CSG repair/start panel visible in model 2.
