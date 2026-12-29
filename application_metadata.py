"""Shared product identity and release metadata."""

APPLICATION_NAME = "Portfolio Tracker"
APPLICATION_VERSION = "2.3.8"

# 2.3.8 (expanded Strategy Lab: named strategies, hypothetical securities, per-strategy stress and ESPP, sustainability diagnostics; see CHANGELOG) is a RELEASE CANDIDATE (committed locally on dev-2.3.8, not published or deployed); 2.3.7 is the current release and the rollback target.
# 2.3.7 (Strategy Lab consistency, export snapshot consistency and calculation presentation corrections; see CHANGELOG) is the current release (candidate v2.3.7-rc1 verified first); 2.3.6 is the rollback target.
# 2.3.5 (AI analysis accuracy, contribution optimization and projection improvements; see CHANGELOG) is the current release; 2.3.4 is the rollback target.
# 2.3.3 (preserve user activity during refresh; see CHANGELOG) preceded it; 2.3.2 (bounded graceful shutdown) precedes it.

# 2.3.2 (bounded graceful shutdown; see CHANGELOG) is the current release. Its Windows 10 validation is automated;
# Windows 11 validation is performed manually by the owner (docs/V232_WINDOWS11_VALIDATION.md).
# 2.3.1 (HD transactions, ESPP/DRIP reconciliation, cost-basis handling, automatic dividend
# correction and graceful shutdown tooling) was deployed 2026-12-24; 2.3.0 was deployed 2026-12-23.
# 2.3.6 (projection accuracy and strategy intelligence; see CHANGELOG) is the current release (candidate v2.3.6-rc1 verified first); 2.3.5 is the rollback target.
# A status other than "release" is shown after the version wherever the application states it.
APPLICATION_RELEASE_STATUS = "release-candidate"
