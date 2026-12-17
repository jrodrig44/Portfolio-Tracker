"""Stable Health presentation policy; scoring methodology is unchanged."""
import math

COMPONENTS=('diversification','concentration','income_stability',
            'dividend_growth_potential','total_return_potential','risk','data_quality')


def rank_components(scores):
    """Rank at engine precision (2dp), breaking ties by canonical engine order.

    Missing/nonfinite/out-of-range values are unavailable, never zero. All-equal
    scores have no relative strongest/weakest label. At a tied weakest cutoff,
    prefer an equivalent component outside the strongest selection when possible.
    """
    eligible=[]
    for key in COMPONENTS:
        value=scores.get(key)
        if type(value) in (int,float) and math.isfinite(value) and 0<=value<=100:
            eligible.append((key,round(value,2)))
    if len({value for _,value in eligible})<2: return [],[]
    strongest=sorted(eligible,key=lambda row:(-row[1],COMPONENTS.index(row[0])))[:3]
    asc=sorted(eligible,key=lambda row:(row[1],COMPONENTS.index(row[0])))
    weakest=asc[:3]
    strong_keys={key for key,_ in strongest}
    for index,(key,value) in enumerate(weakest):
        if key in strong_keys:
            replacement=next((r for r in asc if r[1]==value and r[0] not in strong_keys and r not in weakest),None)
            if replacement: weakest[index]=replacement
    weakest.sort(key=lambda row:(row[1],COMPONENTS.index(row[0])))
    return [key for key,_ in strongest],[key for key,_ in weakest]
