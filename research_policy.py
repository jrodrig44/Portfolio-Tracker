"""Phase 5A public research policy; no provider probing or activation on import.

Records/brokerage remain authoritative for ownership and basis, Yahoo remains
the market feed, and external facts are evidence-only until Phase 5B approval.
"""
from dataclasses import dataclass
from datetime import timedelta

AUTHORITY=('User/brokerage records: ownership, basis, transactions and ESPP',
           'Yahoo Finance: primary existing market information',
           'Verified original external sources: supplemental public facts',
           'Python: arithmetic, reconciliation and source comparisons',
           'AI: interpretation/selection; never an authoritative record writer')
CAPABILITY_REFERENCES={
    'chat':'https://docs.1min.ai/docs/api/chat-with-ai-api',
    'compatible':'https://docs.1min.ai/docs/api/openai-compatible',
    'credits':'https://docs.1min.ai/docs/api/specifications/credits-limits',
    'rate':'https://docs.1min.ai/docs/api/specifications/rate-limits',
}


def provider_capabilities(model,endpoint='/api/chat-with-ai',credentials_present=False):
    """Report documented endpoint support separately from runtime verification.

    No paid capability probe is performed. Search defaults remain off and the
    selected provider/model never changes. A catalog listing is not live access.
    """
    supported=endpoint=='/api/chat-with-ai'
    return dict(provider='1min.AI',model=model,endpoint=endpoint,
        credentials_present=bool(credentials_present),endpoint_supported=supported,
        documented_web_search=supported,search_parameters=['webSearch','numOfSite','maxWord'] if supported else [],
        model_live_access_verified=False,source_citations_authenticated=False,
        provider_research_enabled=False,paid_research_requests=0,
        research_credit_price=None,model_context_limit=None,provider_research_timeout=None,
        compatible_endpoint_alternative='client-executed tools and model-dependent JSON; no inserted web search',
        references=CAPABILITY_REFERENCES)


@dataclass(frozen=True)
class MetricPolicy:
    """Canonical measurement, cache review interval and effective-age boundary."""
    unit: str
    review_days: int
    effective_days: int


METRICS={
    'dividend_per_share':MetricPolicy('currency_per_share',1,395),
    'annual_dividend_per_share':MetricPolicy('currency_per_share',1,395),
    'distribution_per_share':MetricPolicy('currency_per_share',1,2200),
    'dividend_growth':MetricPolicy('percentage_points',7,2200),
    'distribution_yield':MetricPolicy('percentage_points',1,90),
    'dividend_yield':MetricPolicy('percentage_points',1,90),
    'sec_yield':MetricPolicy('percentage_points',7,90),
    'price_return':MetricPolicy('percentage_points',7,2200),
    'total_return':MetricPolicy('percentage_points',7,2200),
    'volatility':MetricPolicy('percentage_points',7,395),
    'holding_weight':MetricPolicy('fraction',7,31),
    'sector_weight':MetricPolicy('fraction',7,395),
    'geographic_weight':MetricPolicy('fraction',7,395),
    'expense_ratio':MetricPolicy('percentage_points',30,395),
    'duration':MetricPolicy('years',7,395),
    'maturity':MetricPolicy('years',7,395),
    'issuer_revenue':MetricPolicy('currency',7,550),
    'issuer_revenue_excluding_assessed_tax':MetricPolicy('currency',7,550),
    'issuer_net_income':MetricPolicy('currency',7,550),
    'operating_cash_flow':MetricPolicy('currency',7,550),
    'ffo':MetricPolicy('currency',7,550),
    'affo':MetricPolicy('currency',7,550),
    'payout_ratio':MetricPolicy('percentage_points',7,550),
    'ffo_payout_ratio':MetricPolicy('percentage_points',7,550),
    'affo_payout_ratio':MetricPolicy('percentage_points',7,550),
    'return_of_capital':MetricPolicy('currency_per_share',1,550),
    'asset_class':MetricPolicy('category',30,1095),
    'sector':MetricPolicy('category',30,1095),
    'strategy':MetricPolicy('category',30,1095),
    'credit_quality':MetricPolicy('category',7,395),
    'dividend_frequency':MetricPolicy('category',1,395),
    'distribution_status':MetricPolicy('category',1,395),
}
MEASUREMENTS={'paid','sec_30_day','declared','historical','forward_annualized','trailing_twelve_month',
              'point_in_time','annual','quarterly','historical_growth'}
DISTRIBUTIONS={'reinvested','ordinary','special','capital_gain','return_of_capital','reit_distribution',
               'variable_distribution','unspecified','not_applicable'}
ADJUSTMENTS={'split_adjusted','unadjusted','not_applicable'}
CATEGORIES={
    'asset_class':{'stock','reit','equity_etf','option_income_etf','bond_fund','other'},
    'sector':{'Technology','Energy','Financial Services','Healthcare','Real Estate','Industrials',
              'Basic Materials','Utilities','Consumer Cyclical','Consumer Defensive','Communication Services'},
    'strategy':{'equity_index','active_equity','covered_call','option_income','government_bond','corporate_bond','mixed_bond'},
    'credit_quality':{'AAA','AA','A','BBB','BB','B','CCC','mixed','unrated'},
    'dividend_frequency':{'monthly','quarterly','semiannual','annual','irregular','none'},
    # Payment cancellations/withdrawals require explicit scope and target linkage
    # in research_event_schema; they cannot masquerade as program suspensions.
    'distribution_status':{'active','suspended','reinstated','resumed','canceled','withdrawn','unknown'},
}
PROFILES={
    'stock':('asset_class','sector','dividend_per_share','annual_dividend_per_share','dividend_frequency','dividend_growth','issuer_revenue','issuer_net_income','payout_ratio'),
    'reit':('asset_class','sector','distribution_per_share','dividend_frequency','ffo','affo'),
    'equity_etf':('asset_class','strategy','holding_weight','sector_weight','geographic_weight','distribution_per_share','dividend_frequency','expense_ratio'),
    'option_income_etf':('asset_class','strategy','holding_weight','sector_weight','distribution_per_share','return_of_capital','expense_ratio'),
    'bond_fund':('asset_class','strategy','holding_weight','credit_quality','duration','maturity','distribution_per_share','sec_yield'),
    'other':(), 'unresolved':(),
}


def review_interval(metric,overrides=None):
    """Allow bounded local review customization without changing Yahoo TTLs."""
    days=(overrides or {}).get(metric,METRICS[metric].review_days)
    if type(days) not in (int,float) or not 0<days<=90: raise ValueError('Invalid research review interval')
    return timedelta(days=days)
