"""Phase 5B.5 live finding: a background quote refresh between paid segments made the portfolio-changed guard refuse Segment C.
The guard now uses the material standard (market movement is not a portfolio change). Offline synthetic inputs only."""
import copy
import unittest

import pandas as pd

from financial_source_resolution import input_revision


def rows():
    return [dict(ticker='AA', shares=10, amount_invested=1000, current_price=100.0, effective_annual_div_per_share=2.0, asset_type='ETF', sector='', dividend_retrieved_at='2026-12-23T19:00:00+00:00'),
            dict(ticker='BB', shares=5, amount_invested=500, current_price=50.0, effective_annual_div_per_share=1.0, asset_type='Stock', sector='Technology', dividend_retrieved_at='2026-12-23T19:00:00+00:00')]


class MaterialRevision(unittest.TestCase):
    def setUp(self): self.h = rows(); self.m = pd.DataFrame(rows())

    def moved(self, **changes):
        h = copy.deepcopy(self.h); m = self.m.copy(deep=True)
        for k, v in changes.items():
            for r in h: r[k] = v
            m[k] = v
        return h, m

    def test_price_movement_and_regenerated_timestamps_are_not_material(self):
        base = input_revision(self.h, self.m, material=True)
        h, m = self.moved(current_price=101.5); self.assertEqual(input_revision(h, m, material=True), base)
        h, m = self.moved(dividend_retrieved_at='2026-12-23T19:05:00+00:00'); self.assertEqual(input_revision(h, m, material=True), base)
        self.assertNotEqual(input_revision(*self.moved(current_price=101.5)), input_revision(self.h, self.m))     # the strict token still sees prices

    def test_structural_changes_remain_material(self):
        base = input_revision(self.h, self.m, material=True)
        for change in (dict(shares=11), dict(amount_invested=1200), dict(effective_annual_div_per_share=3.0), dict(asset_type='Stock'), dict(sector='Energy')):
            h, m = self.moved(**change); self.assertNotEqual(input_revision(h, m, material=True), base, change)
        h = copy.deepcopy(self.h); m = self.m.iloc[:1].copy(); h = h[:1]
        self.assertNotEqual(input_revision(h, m, material=True), base)                                  # a removed holding


if __name__ == '__main__': unittest.main()
