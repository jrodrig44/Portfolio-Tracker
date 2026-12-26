"""Shared product identity and release metadata."""

APPLICATION_NAME = "Portfolio Tracker"
APPLICATION_VERSION = "2.3.5"

# 2.3.5 (AI analysis accuracy, contribution optimization and projection improvements; see CHANGELOG) is the current release; 2.3.4 is the rollback target.
# 2.3.3 (preserve user activity during refresh; see CHANGELOG) preceded it; 2.3.2 (bounded graceful shutdown) precedes it.

# 2.3.2 (bounded graceful shutdown; see CHANGELOG) is the current release. Its Windows 10 validation is automated;
# Windows 11 validation is performed manually by the owner (docs/V232_WINDOWS11_VALIDATION.md).
# 2.3.1 (HD transactions, ESPP/DRIP reconciliation, cost-basis handling, automatic dividend
# correction and graceful shutdown tooling) was deployed 2026-12-24; 2.3.0 was deployed 2026-12-23.
APPLICATION_RELEASE_STATUS = "release"
