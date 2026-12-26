"""Separate hypothetical capital/dividend ledger. Legacy Snowball is untouched."""
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
import math
from financial_calculation_common import number, metadata, timestamp
from portfolio_stress import CASH_TYPES

HORIZONS = (1, 3, 5, 10, 15, 20)
INCOME_TARGETS = (1200, 3000, 6000, 12000, 18000, 24000, 36000, 60000)
PERIODS = 26


@dataclass(frozen=True)
class ProjectionAssumptions:
    capital_appreciation: float
    dividend_growth: float
    inflation: float = .025
    reinvest_dividends: bool = True
    contribution_growth: float = 0.0
    dividend_cash_policy: str = 'retain'

    def validate(self):
        for field in ('capital_appreciation', 'dividend_growth', 'inflation', 'contribution_growth'):
            value = number(getattr(self, field))
            if value is None or not -.5 <= value <= .5:
                raise ValueError('Scenario rates must be finite fractions from -0.5 to 0.5.')
        if type(self.reinvest_dividends) is not bool or self.dividend_cash_policy not in ('retain', 'withdraw'):
            raise ValueError('Invalid dividend treatment.')
        return replace(self, **{key:number(getattr(self,key)) for key in ('capital_appreciation','dividend_growth','inflation','contribution_growth')})


# Generic hypotheses, not observed returns, forecasts or personal settings.
SCENARIOS = {
    'Conservative': ProjectionAssumptions(.02, .01),
    'Moderate': ProjectionAssumptions(.04, .03),
    'Optimistic': ProjectionAssumptions(.06, .05),
}
COMPARISONS = {
    'no_additional_contributions': (False, False, False),
    'regular_only': (True, False, False),
    'regular_and_espp': (True, True, False),
    'combined_reinvested': (True, True, True),
    'combined_without_reinvestment': (True, True, False),
}
# Dividend-treatment counterparts for the streams above (kept apart so the five legacy comparisons are unchanged).
REINVESTMENT_VARIANTS = {
    'no_additional_contributions_reinvested': (False, False, True),
    'regular_only_reinvested': (True, False, True),
    'regular_and_espp_reinvested': (True, True, True),
}
FREQUENCIES = {'3_months': 3, '6_months': 6, '12_months': 12,
               'approximately_every_6_months': 6}


def employer_yield_basis(held_yield, employer_security, assumption):
    """Choose the dividend yield for new employer purchases, never inventing one.

    Order: the held position's own resolved yield, then verified employer security evidence that exists
    independently of share ownership, then an explicitly labelled scenario assumption.  Otherwise unavailable.
    """
    if held_yield is not None:
        return held_yield, 'held_position'
    evidence = (employer_security or {}).get('dividend_yield')
    evidence = number(evidence) if evidence is not None else None
    if evidence is not None and 0 <= evidence <= .5 and (employer_security or {}).get('status', 'verified') == 'verified':
        return evidence, 'verified_security_evidence'
    scenario = number(assumption) if assumption is not None else None
    if scenario is not None and 0 <= scenario <= .5:
        return scenario, 'scenario_assumption'
    return None, 'unavailable'


def _simulate(rows, profile, assumptions, horizons, regular_on, espp_on, reinvest, frequency, as_of,
              employer_security=None, employer_assumption=None):
    """26 end-pay-period steps per year; two invested sleeves and separate cash."""
    missing = []
    employer = profile.get('employer_stock_ticker')
    regular = number(profile.get('regular_biweekly_contribution')) if regular_on else 0.0
    espp = number(profile.get('espp_biweekly_contribution')) if espp_on else 0.0
    discount = number(profile.get('espp_discount_pct'))
    months = FREQUENCIES.get(frequency)
    if regular is None: missing.append('investor_profile.regular_biweekly_contribution')
    if espp is None: missing.append('investor_profile.espp_biweekly_contribution')
    if espp is not None and espp > 0:
        if not employer: missing.append('investor_profile.employer_stock_ticker')
        if discount is None: missing.append('investor_profile.espp_discount_pct')
        if months is None: missing.append('espp_purchase_frequency')
    invalid = regular is not None and regular < 0 or espp is not None and espp < 0 or espp is not None and espp > 0 and discount is not None and not 0 <= discount < 100
    structural = list(missing)
    values, incomes, cash = [0.0, 0.0], [0.0, 0.0], 0.0
    values_complete = income_complete = True
    for row in rows:
        value, income = number(row.get('market_value')), number(row.get('annual_income'))
        if value is None:
            missing.append(str(row.get('ticker'))+':market_value'); values_complete = False
        if income is None:
            missing.append(str(row.get('ticker'))+':annual_income'); income_complete = False
        if any(v is not None and v < 0 for v in (value, income)) or any(row.get(k) not in (None,'') and number(row.get(k)) is None for k in ('market_value','annual_income')): invalid = True
        if str(row.get('asset_type', '')).lower() in CASH_TYPES:
            cash += value or 0
            if income not in (0, None):
                missing.append(str(row.get('ticker'))+':cash_interest_model'); income_complete = False
            continue
        sleeve = int(bool(employer and row.get('ticker')==employer))
        values[sleeve] += value or 0
        incomes[sleeve] += income or 0
    starting_value = sum(values)+cash if values_complete else None
    starting_income = sum(incomes) if income_complete else None
    yields = [incomes[i]/values[i] if values[i] > 0 and income_complete else None for i in range(2)]
    if regular and yields[0] is None: missing.append('regular_purchase_dividend_yield'); income_complete = False
    employer_basis = 'not_applicable'
    if espp:
        yields[1], employer_basis = employer_yield_basis(yields[1], employer_security, employer_assumption)
        if yields[1] is None: missing.append('employer_purchase_dividend_yield'); income_complete = False
    info = dict(employer_dividend_basis=employer_basis, employer_dividend_yield_pct=yields[1]*100 if yields[1] is not None else None,
                employer_dividend_source=(employer_security or {}).get('source') if employer_basis == 'verified_security_evidence' else None,
                employer_dividend_retrieved_at=(employer_security or {}).get('retrieved_at') if employer_basis == 'verified_security_evidence' else None)
    if invalid or structural or not values_complete:
        return {}, [], sorted(set(missing)), 'Invalid input' if invalid else 'Insufficient data', starting_value, starting_income, info
    capital_factor = (1+assumptions.capital_appreciation)**(1/PERIODS)
    dividend_factor = (1+assumptions.dividend_growth)**(1/PERIODS)
    payroll = appreciation = regular_total = espp_total = benefit = generated = reinvested = retained = withdrawn = 0.0
    period_purchase = 0
    records, trace = {}, []
    for step in range(1, max(horizons)*PERIODS+1):
        years = step/PERIODS
        period_gain = sum(values)*(capital_factor-1)
        appreciation += period_gain
        values = [v*capital_factor for v in values]
        incomes = [v*dividend_factor for v in incomes]
        dividends = [v/PERIODS for v in incomes]
        generated += sum(dividends)
        for i, dividend in enumerate(dividends):
            if reinvest:
                values[i] += dividend
                reinvested += dividend
                if dividend and yields[i] is not None:
                    incomes[i] += dividend*yields[i]*((dividend_factor/capital_factor)**step)
            elif assumptions.dividend_cash_policy=='retain':
                cash += dividend; retained += dividend
            else:
                withdrawn += dividend
        growth = (1+assumptions.contribution_growth)**((step-1)//PERIODS)
        payment = regular*growth
        regular_total += payment
        values[0] += payment
        if yields[0] is not None: incomes[0] += payment*yields[0]*((dividend_factor/capital_factor)**step)
        payment = espp*growth
        payroll += payment; espp_total += payment
        due = int((step*12)/(PERIODS*(months or 6)))
        if due > period_purchase:
            if payroll:
                purchase_value = payroll/(1-discount/100)
                benefit += purchase_value-payroll
                values[1] += purchase_value
                if yields[1] is not None: incomes[1] += purchase_value*yields[1]*((dividend_factor/capital_factor)**step)
                payroll = 0.0
            period_purchase = due
        if not all(math.isfinite(v) for v in (*values, *incomes, appreciation, generated, cash, payroll)):
            return {}, [], ['scenario_numeric_overflow'], 'Invalid input', starting_value, starting_income, info
        complete_ending = income_complete or not reinvest and assumptions.dividend_cash_policy=='withdraw'
        ending = sum(values)+cash+payroll
        annual_income = sum(incomes) if income_complete else None
        reconciliation = starting_value+regular_total+espp_total+benefit+appreciation+generated-withdrawn
        point = dict(years=years, starting_portfolio_value=starting_value,
            ending_portfolio_value=ending if complete_ending else None,
            known_value_excluding_unavailable_dividends=ending if not complete_ending else None,
            total_regular_contributions=regular_total, total_espp_employee_contributions=espp_total,
            estimated_espp_discount_benefit=benefit, espp_pending_payroll_cash=payroll,
            estimated_investment_appreciation=appreciation,
            total_dividends_generated=generated if income_complete else None,
            total_dividends_reinvested=reinvested if income_complete else None,
            total_dividends_retained_as_cash=retained if income_complete else None,
            total_dividends_withdrawn=withdrawn if income_complete else None,
            annual_dividend_income=annual_income, annual_dividend_income_known_components=sum(incomes) if annual_income is None else None,
            employer_dividend_basis=employer_basis,
            cumulative_contributions_and_benefit=regular_total+espp_total+benefit,
            monthly_dividend_income=annual_income/12 if annual_income is not None else None,
            inflation_adjusted_portfolio_value=ending/(1+assumptions.inflation)**years if complete_ending else None,
            inflation_adjusted_annual_income=annual_income/(1+assumptions.inflation)**years if annual_income is not None else None,
            estimated_portfolio_yield_pct=annual_income/ending*100 if annual_income is not None and ending else None,
            employer_stock_concentration_pct=values[1]/ending*100 if employer and complete_ending and ending else None,
            reconciliation_error=ending-reconciliation if complete_ending and income_complete else None)
        trace.append(point)
        if step in {h*PERIODS for h in horizons}: records[step//PERIODS] = point
    return records, trace, sorted(set(missing)), 'Calculated' if not missing else 'Partially calculated', starting_value, starting_income, info


def projections(rows, profile=None, *, scenarios=None, purchase_frequency='6_months', as_of=None, snapshot=None,
                employer_security=None, employer_yield_assumption=None):
    as_of = timestamp(as_of)
    profile = profile or {}
    configured = number(profile.get('investment_horizon_years'))
    horizons = sorted(set(HORIZONS + ((int(configured),) if configured is not None and configured.is_integer() and 1 <= configured <= 100 else ())))
    output = dict(horizons=horizons, scenarios={}, milestones={}, assumptions={},
                  methodology='Separate 26-period capital/dividend/ESPP ledger; not legacy total-return projections or linear Snowball.')
    for name, assumption in (SCENARIOS if scenarios is None else scenarios).items():
        try:
            assumption = (ProjectionAssumptions(**assumption) if isinstance(assumption, dict) else assumption).validate()
        except (TypeError, ValueError, AttributeError):
            output['scenarios'][name] = dict(metadata=metadata('capital_dividend_ledger', rows, as_of=as_of, snapshot=snapshot,
                status='Invalid input', missing=['scenario_assumptions']), comparisons={}, horizons=[])
            continue
        assumptions = asdict(assumption)
        output['assumptions'][name] = assumptions
        comparisons, main_trace, main_missing, main_status = {}, [], [], 'Insufficient data'
        current_value = current_income = None
        info = {}
        for comparison, (regular, espp, reinvest) in COMPARISONS.items():
            if comparison == 'combined_without_reinvestment':
                comparisons[comparison] = comparisons['regular_and_espp']
                continue
            records, trace, missing, status, current_value, current_income, info = _simulate(
                rows, profile, assumption, horizons, regular, espp, reinvest, purchase_frequency, as_of,
                employer_security, employer_yield_assumption)
            meta = metadata('capital_dividend_ledger', rows, as_of=as_of, snapshot=snapshot,
                assumptions={**assumptions, 'regular_enabled':regular, 'espp_enabled':espp, 'reinvest_dividends':reinvest,
                             'pay_periods_per_year':26, 'espp_purchase_frequency':purchase_frequency, **info},
                missing=missing, limitations=['Hypothetical effective annual rates; no forecasts, fees, taxes or lookback.',
                    'End-pay-period contributions and dividends; purchases occur on the first pay period reaching the configured month boundary.',
                    'New purchases use initial sleeve yield adjusted for distinct dividend/price growth; no cash interest.',
                    *(['Employer purchase yield is a labelled scenario assumption, not verified evidence.'] if info.get('employer_dividend_basis') == 'scenario_assumption' else []),
                    *(['Employer purchase yield comes from verified employer security evidence, independent of current share ownership.'] if info.get('employer_dividend_basis') == 'verified_security_evidence' else []),
                    'Employer concentration is direct only; portfolio holdings mix inside each sleeve remains an aggregate assumption.'],
                status=status, coverage=100*sum(number(r.get('annual_income')) is not None and number(r.get('market_value')) is not None for r in rows)/len(rows) if rows else 100)
            comparisons[comparison] = dict(metadata=meta, horizons=[dict(record, metadata=meta) for record in records.values()])
            if comparison == ('combined_reinvested' if assumption.reinvest_dividends else 'regular_and_espp'):
                main_trace, main_missing, main_status = trace, missing, status
        variants = {}
        for comparison, (regular, espp, reinvest) in REINVESTMENT_VARIANTS.items():
            if comparison == 'regular_and_espp_reinvested':
                variants[comparison] = comparisons['combined_reinvested']
                continue
            records, trace, missing, status, _v, _i, vinfo = _simulate(
                rows, profile, assumption, horizons, regular, espp, reinvest, purchase_frequency, as_of,
                employer_security, employer_yield_assumption)
            meta = metadata('capital_dividend_ledger', rows, as_of=as_of, snapshot=snapshot,
                assumptions={**assumptions, 'regular_enabled':regular, 'espp_enabled':espp, 'reinvest_dividends':reinvest,
                             'pay_periods_per_year':26, 'espp_purchase_frequency':purchase_frequency, **vinfo},
                missing=missing, status=status,
                limitations=['Hypothetical effective annual rates; dividend-treatment counterpart of the matching stream.'])
            variants[comparison] = dict(metadata=meta, horizons=[dict(record, metadata=meta) for record in records.values()])
        main = comparisons['combined_reinvested' if assumption.reinvest_dividends else 'regular_and_espp']
        incremental = []
        for i, horizon in enumerate(horizons):
            def value(key):
                rows_ = comparisons[key]['horizons']
                return rows_[i]['ending_portfolio_value'] if len(rows_)>i else None
            base, regular, both, drip = (value(k) for k in ('no_additional_contributions','regular_only','regular_and_espp','combined_reinvested'))
            incremental.append(dict(years=horizon, metadata=main['metadata'], regular_impact=regular-base if regular is not None and base is not None else None,
                espp_impact=both-regular if both is not None and regular is not None else None,
                reinvestment_impact=drip-both if drip is not None and both is not None else None))
        output['scenarios'][name] = dict(metadata=main['metadata'], horizons=main['horizons'], comparisons=comparisons, reinvestment_variants=variants, incremental_impacts=incremental)
        milestones = []
        for target in INCOME_TARGETS:
            achieved = current_income is not None and current_income >= target
            point = next((p for p in main_trace if p['annual_dividend_income'] is not None and p['annual_dividend_income']>=target), None)
            years = 0.0 if achieved else point['years'] if point else None
            date = (datetime.fromisoformat(as_of.replace('Z','+00:00')).date()+timedelta(days=round(years*365.2425))).isoformat() if years is not None else None
            milestones.append(dict(target_annual_income=target, target_monthly_income=target/12,
                current_annual_income=current_income, remaining_annual_income=max(0,target-current_income) if current_income is not None else None,
                completion_pct=min(100,current_income/target*100) if current_income is not None else None,
                estimated_years=years, estimated_date=date,
                portfolio_value=current_value if achieved else point['ending_portfolio_value'] if point else None,
                regular_contributions=0 if achieved else point['total_regular_contributions'] if point else None,
                espp_employee_contributions=0 if achieved else point['total_espp_employee_contributions'] if point else None,
                outcome='Already achieved' if achieved else 'Projected' if point else 'Insufficient data' if main_status in ('Insufficient data','Invalid input','Partially calculated') else 'Not reached within modeled horizon',
                metadata=main['metadata']))
        output['milestones'][name] = milestones
    return output
