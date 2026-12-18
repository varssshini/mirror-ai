# Mirror AI V11 — corrected build

This build is based on the supplied V11 ZIP, not a new major version. Extract into a new directory, preserve the existing `.env` privately and retain your existing `storage/jobs` folder if you need History. Stop the old application before switching. Run `start.bat`. New translations are required for updated extraction/layout; old jobs retain their saved geometry. Old JSON drafts remain readable; new saves use atomic gzip JSON.

## Changes
- `engine/editor_draft.py`: removed fixed 30 MB JSON cap, compressed storage, compact history request support, existing JSON compatibility, validated current and history states; up to 30 Undo/Redo entries each.
- `frontend/dutch-editor.js`: compact Undo/Redo payloads, save/pending-export tracking, re-save after render, recover interrupted confirmation, block typing/drag/format actions while saving, find navigation switches to editable mode. Independent Save My Progress remains.
- `frontend/app.js`: Dutch History download opens the editor rather than silently downloading stale output, failed draft retrieval blocks editing rather than risking overwrite. Italian History download action unchanged.
- `main.py`: refuses stale Dutch exports while saved edits remain pending; reset metadata includes original line pitch.
- `jobs.py`: interrupted Dutch export with saved draft and previous PDF can be reopened after server restart. Existing non-Dutch render branch unchanged.
- `engine/dutch_layout.py`: automatic width and height candidates stay within original source bounds, no auto font shrink. Longer translations are flagged rather than silently widening their assigned block. If an original region cannot safely render, manual correction remains necessary.
- `engine/layout_regions.py`: flag unsafe overlong words and overlaps; avoid excluding body sentences merely because they contain a contact reference. For unsafe initial placement, source is retained with a review flag and proposed translation in editor.
- `engine/layout_lock.py`: graphical letterhead detection fallback based on top-band colour, whitespace separation and short labels; ambiguous cases flagged. Existing contact/repeat-based protection retained.
- Tests: revised older auto-expansion test for stricter layout contract; compact history regression; real HTTP test exercises actual server upload, deterministic provider fixture, save, History retrieval, restart, export, delete/restore and verifies PDF extracted text and original file integrity.

## Validation and limits
31 automated tests passed. Browser toolbar tests use Chromium with simulated HTTP responses. The real HTTP workflow uses the actual FastAPI server and on-disk files, with a deterministic AI provider fixture. Chromium direct local-server navigation was blocked by administrator policy in this environment; full browser-to-live-server navigation and live AI translation of the 34-page lease were not tested. Exact typography from scans remains approximate; font choices remain Times/Helvetica/Courier. Unfamiliar headers, handwriting, rotated labels and complex tables can require review. Strict geometry may increase overflow/deferred warnings; manual edits and warning acceptance remain available, but unsafe clipping cannot be exported. This is a corrected build, not a guarantee of pixel-perfect translation for arbitrary documents. Multi-tab editing remains last-writer-wins; keep backups.

Italian language files, Dutch language prompt file, translation batching, numerical protection, glossary and extraction analyzer files remain unchanged. No new runtime dependencies. Do not copy test storage or credentials into the distributed ZIP.
