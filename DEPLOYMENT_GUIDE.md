> Historical note from an earlier stage. Current facts: README.md, KNOWN_LIMITATIONS.md, FINAL_TEST_REPORT.md.

# Deployment

Needs Python 3.10+ (tested only on 3.12, Linux). No packages to install.
Linux: `python3 ops_center.py`
Windows (untested): `py ops_center.py`
Never deployed to production. No container file. For remote use, place behind a TLS proxy that forwards Host as 127.0.0.1 and set a token.
Rollback: keep the previous folder and start it instead. Backup: copy TRACEPILOT_HISTORY_DIR and the audit log; restore by copying back.
