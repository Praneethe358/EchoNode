# Working on EchoNode

Read [the maintenance guide](docs/PROJECT_STATUS.md) before editing.

Keep provider credentials and prompt content out of logs. Preserve streaming boundaries on cache hits and misses.

Run `make doctor` and `make check` before a PR. Record any skipped integration checks and update the guide when interfaces or setup change. Stage only the intended paths and exclude credentials and local runtime data.
