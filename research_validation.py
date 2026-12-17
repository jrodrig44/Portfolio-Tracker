"""Versioned financial domains, shared by ingestion and historical revalidation.

Signed cash flows, income, yield, duration and payout ratios have no universal
nonnegative bound. Long-only weights are bounded; leveraged exposure requires a
separate future metric. Decimal limits bound arithmetic without losing precision.
"""
from dataclasses import dataclass
from decimal import Decimal

# 5B.3 retains numerical domains and extends controlled dividend event semantics.
# Capture-time occurrence support and current retrieval eligibility are separate;
# historical payments/status dates are never refreshed into new financial events.
VALIDATION_VERSION = '5B.3'
# Comparison decisions have their own version; metric domains are unchanged.
COMPARISON_POLICY_VERSION = '5A.2'
ALL_SECURITIES = ('stock','reit','equity_etf','option_income_etf','bond_fund')
FUNDS = ('equity_etf','option_income_etf','bond_fund')

@dataclass(frozen=True)
class FinancialPolicy:
    """Explicit convention and domain; all facts require identity/time/provenance."""
    measurements: tuple
    minimum: str | None = None
    maximum: str | None = None
    securities: tuple = ALL_SECURITIES
    tolerance: str = '0'
    distributions: tuple = ('not_applicable',)
    adjustments: tuple = ('not_applicable',)

# Amount tolerance preserves small fractional payments; exact reported statement
# amounts/categories are compared exactly. Rates use one millionth of a point,
# weights one hundred millionth of a fraction, rather than the old generic cent.
AMOUNT = dict(minimum='0',tolerance='0.00000001',
              distributions=('ordinary','special','capital_gain','return_of_capital','reit_distribution','variable_distribution'),
              adjustments=('unadjusted','split_adjusted'))
RATE = dict(tolerance='0.000001')
POLICIES = {
 'dividend_per_share': FinancialPolicy(('declared','paid','historical'),**AMOUNT),
 'annual_dividend_per_share': FinancialPolicy(('forward_annualized','trailing_twelve_month','annual'),**AMOUNT),
 'distribution_per_share': FinancialPolicy(('declared','paid','historical','trailing_twelve_month','annual'),**AMOUNT),
 'return_of_capital': FinancialPolicy(('paid','historical','annual'),**{**AMOUNT,'distributions':('return_of_capital',)}),
 'dividend_growth': FinancialPolicy(('historical_growth',),minimum='-100',**{**RATE,'distributions':('ordinary','reit_distribution','variable_distribution'),'adjustments':('split_adjusted','unadjusted')}),
 'dividend_yield': FinancialPolicy(('point_in_time','forward_annualized','trailing_twelve_month'),minimum='0',**RATE),
 'distribution_yield': FinancialPolicy(('point_in_time','trailing_twelve_month'),minimum='0',**RATE),
 'sec_yield': FinancialPolicy(('sec_30_day',),securities=FUNDS,**RATE),
 'price_return': FinancialPolicy(('historical',),minimum='-100',**{**RATE,'adjustments':('split_adjusted','unadjusted')}),
 'total_return': FinancialPolicy(('historical',),minimum='-100',**{**RATE,'distributions':('reinvested',),'adjustments':('split_adjusted',)}),
 'volatility': FinancialPolicy(('historical',),minimum='0',**RATE),
 'holding_weight': FinancialPolicy(('point_in_time',),minimum='0',maximum='1',securities=FUNDS,tolerance='0.00000001'),
 'sector_weight': FinancialPolicy(('point_in_time',),minimum='0',maximum='1',securities=FUNDS,tolerance='0.00000001'),
 'geographic_weight': FinancialPolicy(('point_in_time',),minimum='0',maximum='1',securities=FUNDS,tolerance='0.00000001'),
 'expense_ratio': FinancialPolicy(('point_in_time','annual'),minimum='0',securities=FUNDS,**RATE),
 'duration': FinancialPolicy(('point_in_time',),securities=('bond_fund',),**RATE),
 'maturity': FinancialPolicy(('point_in_time',),minimum='0',securities=('bond_fund',),**RATE),
 'issuer_revenue': FinancialPolicy(('historical','annual','quarterly'),securities=('stock','reit')),
 'issuer_revenue_excluding_assessed_tax': FinancialPolicy(('historical','annual','quarterly'),securities=('stock','reit')),
 'issuer_net_income': FinancialPolicy(('historical','annual','quarterly'),securities=('stock','reit')),
 'operating_cash_flow': FinancialPolicy(('historical','annual','quarterly'),securities=('stock','reit')),
 'ffo': FinancialPolicy(('historical','annual','quarterly'),securities=('reit',)),
 'affo': FinancialPolicy(('historical','annual','quarterly'),securities=('reit',)),
 'payout_ratio': FinancialPolicy(('historical','annual','quarterly'),securities=('stock',),**RATE),
 'ffo_payout_ratio': FinancialPolicy(('historical','annual','quarterly'),securities=('reit',),**RATE),
 'affo_payout_ratio': FinancialPolicy(('historical','annual','quarterly'),securities=('reit',),**RATE),
 'asset_class': FinancialPolicy(('point_in_time',)),
 'sector': FinancialPolicy(('point_in_time',)),
 'strategy': FinancialPolicy(('point_in_time',),securities=FUNDS),
 'credit_quality': FinancialPolicy(('point_in_time',),securities=('bond_fund',)),
 'dividend_frequency': FinancialPolicy(('point_in_time',),**{k:v for k,v in AMOUNT.items() if k in ('distributions','adjustments')}),
 'distribution_status': FinancialPolicy(('point_in_time',)),
}

def validate_domain(metric, value):
    """Reject invalid numerical domains independently of source verification."""
    policy=POLICIES[metric]
    if policy.minimum is not None and value < Decimal(policy.minimum): raise ValueError('Below financial metric minimum')
    if policy.maximum is not None and value > Decimal(policy.maximum): raise ValueError('Above financial metric maximum')
