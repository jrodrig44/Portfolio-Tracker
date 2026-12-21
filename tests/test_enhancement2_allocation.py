import copy
import unittest
from portfolio_allocation import validate_allocation
from tests.enhancement2_fixtures import rows, PROFILE, NOW


class AllocationTests(unittest.TestCase):
    def check(self, proposed, **kwargs):
        return validate_allocation(kwargs.pop('data',rows()),kwargs.pop('profile',PROFILE),proposed,as_of=NOW,**kwargs)

    def test_exact_budget_and_independent_income_and_weight(self):
        p=self.check([dict(ticker='CORE',amount=280)])
        self.assertTrue(p['verified'])
        self.assertEqual(p['remaining_unallocated'],0)
        self.assertAlmostEqual(p['incremental_annual_income'],2.8*12)
        self.assertAlmostEqual(p['revised_portfolio_allocation']['CORE'],8280/10280*100)
        self.assertAlmostEqual(p['revised_income_concentration']['CORE'],(960+33.6)/(1200+33.6)*100)

    def test_underallocated_and_overspent_not_verified(self):
        for amount in (200,300):
            p=self.check([dict(ticker='CORE',amount=amount)])
            self.assertFalse(p['verified'])
            self.assertFalse(p['allocation_valid'])
            self.assertEqual(p['remaining_unallocated'],280-amount)
            self.assertIn('allocations_do_not_reconcile',p['errors'])

    def test_duplicate_tickers_case_insensitive(self):
        p=self.check([dict(ticker='CORE',amount=140),dict(ticker='core',amount=140)])
        self.assertIn('duplicate_ticker',p['errors'])
        self.assertFalse(p['verified'])

    def test_negative_nan_infinity_and_bool(self):
        for value in (-1,float('nan'),float('inf'),True):
            with self.subTest(value=value):
                p=self.check([dict(ticker='CORE',amount=value)])
                self.assertEqual(p['metadata']['status'],'Invalid input')
                self.assertFalse(p['verified'])

    def test_zero_budget(self):
        p=self.check([],profile={**PROFILE,'regular_biweekly_contribution':0})
        self.assertTrue(p['verified'])
        self.assertEqual(p['allocated'],0)
        self.assertEqual(p['incremental_annual_income'],0)

    def test_missing_budget_not_inferred_from_allocations(self):
        p=self.check([dict(ticker='CORE',amount=280)],profile={})
        self.assertFalse(p['verified'])
        self.assertEqual(p['metadata']['status'],'Insufficient data')
        self.assertIsNone(p['remaining_unallocated'])

    def test_employer_and_espp_separation(self):
        p=self.check([dict(ticker='HD',amount=280)])
        self.assertIn('unintended_espp_inclusion',p['errors'])
        p=self.check([dict(ticker='HD',amount=280)],allow_employer=True)
        self.assertTrue(p['verified'])

    def test_unknown_security(self):
        p=self.check([dict(ticker='UNKNOWN',amount=280)])
        self.assertIn('unknown_security',p['errors'])
        self.assertFalse(p['verified'])

    def test_missing_dividend_does_not_equal_zero(self):
        data=rows();data[0]['annual_div_per_share']=None;data[0]['annual_income']=None
        p=self.check([dict(ticker='CORE',amount=280)],data=data)
        self.assertTrue(p['allocation_valid'])
        self.assertFalse(p['verified'])
        self.assertIsNone(p['incremental_annual_income'])
        self.assertEqual(p['metadata']['status'],'Partially calculated')

    def test_explicit_zero_dividend_is_valid(self):
        p=self.check([dict(ticker='CORE',amount=280)],data=rows(0))
        self.assertTrue(p['verified'])
        self.assertEqual(p['incremental_annual_income'],0)

    def test_missing_or_zero_price_is_not_verifiable(self):
        for price in (None,0):
            data=rows();data[0]['current_price']=price
            p=self.check([dict(ticker='CORE',amount=280)],data=data)
            self.assertFalse(p['verified'])
            self.assertIsNone(p['incremental_annual_income'])

    def test_percent_rounding_uses_largest_remainder(self):
        data=rows();data += [dict(data[0],ticker='A'),dict(data[0],ticker='B')]
        p=self.check([dict(ticker='CORE',percent=33.33),dict(ticker='A',percent=33.33),dict(ticker='B',percent=33.34)],
                     mode='percent',data=data,profile={**PROFILE,'regular_biweekly_contribution':1})
        self.assertTrue(p['verified'])
        self.assertEqual([r['amount'] for r in p['allocations']],[.33,.33,.34])
        p=self.check([dict(ticker='CORE',percent=50),dict(ticker='A',percent=50)],mode='percent',data=data,
                     profile={**PROFILE,'regular_biweekly_contribution':.01})
        self.assertTrue(p['verified'])
        self.assertEqual(p['allocated'],.01)

    def test_percent_total_does_not_match(self):
        p=self.check([dict(ticker='CORE',percent=90)],mode='percent')
        self.assertIn('percent_total_must_equal_100',p['errors'])
        self.assertFalse(p['verified'])

    def test_cent_rounding_and_source_immutability(self):
        data=rows();before=copy.deepcopy(data)
        p=self.check([dict(ticker='CORE',amount='280.004')],data=data)
        self.assertTrue(p['verified'])
        self.assertEqual(p['allocated'],280)
        self.assertEqual(data,before)

    def test_invalid_mode_and_ambiguous_source(self):
        self.assertFalse(self.check([],mode='bogus')['verified'])
        data=rows();data.append(dict(data[0]))
        p=self.check([dict(ticker='CORE',amount=280)],data=data)
        self.assertIn('ambiguous_source_security',p['errors'])


class AllocationBoundsTests(unittest.TestCase):
    def test_extreme_numbers_are_rejected_without_decimal_errors(self):
        p=validate_allocation(rows(),{**PROFILE,'regular_biweekly_contribution':1e100},[dict(ticker='CORE',amount=1e100)],as_of=NOW)
        self.assertEqual(p['metadata']['status'],'Invalid input')
        self.assertFalse(p['verified'])
