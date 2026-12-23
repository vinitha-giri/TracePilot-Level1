# Integrated Generic Investigation Release

- Connected the generic bundle investigator to the Operations Center UI.
- Added a generic incident lab with example loading, JSON input and structured result view.
- Added `GET /api/generic-example` and bounded `POST /api/generic-investigation`.
- Kept non-analysis POST routes rejected and PUT/PATCH/DELETE rejected.
- Added HTTP integration tests for example loading, successful analysis, malformed JSON and rejected POST routes.
- Added a Level 1 design document and usage declaration template.

Verification in the build environment: `python -B -m unittest discover -v` — 199 tests
passed. This is automated test evidence, not real-world accuracy validation. Live external
source adapters remain an explicit configuration and validation task.
