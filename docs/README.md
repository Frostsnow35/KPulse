# KPulse Engineering Documentation

This directory contains the authoritative engineering documentation for the KPulse MVP.

- `architecture.md`: system boundaries, data flow, threat model, and design decisions.
- `metrics.md`: metric dictionary, units, aggregation windows, and loss semantics.
- `development-plan.md`: phased implementation plan and acceptance criteria.
- `operations.md`: Ubuntu prerequisites, least-privilege model, build and run procedures.
- `testing.md`: test matrix, benchmark methodology, and evidence collection.
- `course-report.md`: course-report source linked to the submitted report in the workspace.

The implementation is intentionally split into kernel-side collection, user-space aggregation, and offline anomaly detection. No model runs in kernel space.
