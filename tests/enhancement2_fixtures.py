"""Public, synthetic reference inputs for the separate Phase 2 engines."""
NOW = '2026-12-01T12:00:00+00:00'
PROFILE = dict(primary_goal='Synthetic test', risk_tolerance='Moderate', investment_horizon_years=7,
               regular_biweekly_contribution=280, espp_biweekly_contribution=100,
               espp_discount_pct=15, employer_stock_ticker='HD')


def rows(income=1200):
    return [dict(ticker='CORE', shares=80, current_price=100, annual_div_per_share=income*.8/80,
                 market_value=8000, cost_basis=6000, annual_income=income*.8, asset_type='Stock'),
            dict(ticker='HD', shares=20, current_price=100, annual_div_per_share=income*.2/20,
                 market_value=2000, cost_basis=1500, annual_income=income*.2, asset_type='Stock', espp_enabled=True)]


def evidence(value=5):
    return dict(value=value, measure='modified_duration', source='Synthetic verified issuer disclosure',
                status='Verified', as_of='2026-11-01', valid_until='2027-01-01')
