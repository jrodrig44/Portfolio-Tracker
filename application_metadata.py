"""Shared product identity and release metadata."""

APPLICATION_NAME = "Portfolio Tracker"
APPLICATION_VERSION = "2.3.2"

# 2.3.2 bounds graceful shutdown (see CHANGELOG); it is not deployed until released.
# 2.3.1 (HD transactions, ESPP/DRIP reconciliation, cost-basis handling, automatic dividend
# correction and graceful shutdown tooling) is a production release; 2.3.0 was deployed 2026-12-23.
APPLICATION_RELEASE_STATUS = "release"
