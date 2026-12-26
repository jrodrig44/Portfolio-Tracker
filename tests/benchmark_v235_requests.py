"""v2.3.5 blocked-transport request-size benchmark: all three segments, schema overhead included, 1,000-character objective.

Mocked provider only (httpx is blocked): no network, no credits. Usage (from the source root):
    python tests/benchmark_v235_requests.py OUTPUT.json
Per-holding current contributions and a maximum-length Investment Objective are supplied so the new Segment B/C context and the
expanded profile field are exercised. The provider limit stays 100,000 characters.
"""
import sys
sys.path.insert(0, '.')
import tests.benchmark_ai5b4d_segmented as base
from tests.enhancement3_fixtures import fixture

OBJECTIVE = ('Build dependable, growing dividend income for retirement while keeping meaningful diversification across sectors and asset classes. ' * 9)[:1000]


def wrapped(count=11, **kwargs):
    contributions = [0] + [round(120 / max(1, count - 1), 2)] * (count - 1)
    return fixture(count, contributions=contributions, objective=OBJECTIVE, **kwargs)


if __name__ == '__main__':
    assert len(OBJECTIVE) == 1000
    base.fixture = wrapped
    base.main(sys.argv[1] if len(sys.argv) > 1 else 'docs/AI_V235_BENCHMARK.json')
