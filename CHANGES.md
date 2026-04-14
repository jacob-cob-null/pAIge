# Recent Changes

- validation: allow flexible patient-block layout (0-1 labels, <=2 unlabeled rows)
- renderer: add vertical collision avoidance in `build_document` to prevent clipping/overlap
- docs: add this summary file to record the recent fixes

These changes improve robustness of statement-template generation and prevent visual clipping when rendering tables and text.
