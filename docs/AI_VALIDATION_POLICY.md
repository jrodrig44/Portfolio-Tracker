# Enhanced AI validation policy

This policy applies to all enhanced sections, holdings, allocations, actions and research candidates. Financial evidence and required structure gate publication; preferred readability targets do not. The source-level inventory is in `AI_VALIDATION_RULE_CATALOG.json` and includes every rejection/propagation site in the enhanced validator, response parser, segment validator and cross-segment checks, plus every independent finding path in the new collector. Lifecycle, financial-calculation and privacy guards remain authoritative.

| Class | Rules | Publication |
|---|---|---|
| A — financial/evidence | Snapshot association; supplied IDs; exact available numerical ID/field pairs and eligible section families; numeric echoes and tolerances; no unsupported numerical prose; own-ticker evidence; confidence support; missing-price action constraints; availability claims; allocation eligibility, duplicate/negative/invalid amounts, budget reconciliation and employer exclusion; material recommendation contradictions; separate milestone methodologies; privacy and executable content | Block |
| B — required structure | Finite well-formed JSON and unique keys; exact field/section inventory; all active holdings exactly once; enumerated states/actions; completion; required evidence and limitation presence; substantive text; minimum executive coverage; required action groups and valid action IDs; evidence/reference binding bounds; hard resource limits | Block |
| C — presentation | Preferred narrative lengths, limitation/strength/weakness/dependency counts, optional candidate and alternative counts, and excess actions above the preferred count | Warn; retain everything |
| D — analytical quality | Repeated executive observations or action prose; priority ordering; nonmaterial employer/research and recommendation-review cautions | Warn; retain everything |

## Bounds and content retention

Existing `LIMITS` values remain preferred readability targets for narrative strings and narrative lists. Hard safety limits are 8,000 characters per narrative, 100 items per list, 200,000 UTF-8 response bytes, depth twenty and 30,000 nodes. Required minimums and security/financial rules remain blocking. Evidence-ID binding remains bounded at twenty and numerical references at thirty-two per component. Action IDs retain their existing strict forty-character syntax; these are cross-references, not prose.

At least three executive strengths and concerns remain required. Additional items and repetition generate warnings. Actions must cover all five required review periods and name an existing first action; excess actions and a suboptimal first-priority ordering warn. Every additional allocation alternative is still financially validated; one invalid alternative blocks the assessment.

The validator never truncates or summarizes model narratives. Raw provider text is archived verbatim before validation; raw structured source is preserved with accepted metadata. Escaping for inert display preserves text; active links or executable content are rejected rather than silently removed. Presentation findings include segment, section, field, severity, expected requirement, actual violation and publication-blocked status. The same records survive persistence, detached saved revalidation, UI and export.

## Evidence and comprehensive findings

The canonical numerical predicate is `reference_candidates()`: exact supplied ID, eligible section family, available non-null numeric field, eligible status and numerical evidence kind. Provider schemas use supported `anyOf`, `enum` and shared definitions for exact pairs, eliminating a Cartesian product of unrelated IDs and field names. Qualitative legacy and ticker-specific research evidence are separate. No evidence alias is substituted.

The collector evaluates independent fields and records across all sections in one pass. It does not continue dependent checks through an uninterpretable object or beyond hard resource bounds. Malformed JSON, duplicate JSON keys and unsafe resource exhaustion fail at the parser boundary. Independent numerical relevance, availability and echo errors are reported together. Native validators remain a second acceptance boundary; unexpected native failures also block and retain findings.

## Regression expectation changes

All existing tests are retained. Expectations for reasonable length/count excess, repeated analytical prose and priority ordering now assert warnings. Invalid-allocation tests are strengthened from component withholding to rejection of the whole assessment; invalid source metadata now renders a withheld assessment with blocking findings. Exact-pair enum schemas require about 25–28 KB, so the standalone engineering schema-size guard is 30 KB instead of 20 KB; the provider complete-request limit stays 100,000 characters and its boundary tests remain in place. No financial integrity test accepts an invalid financial response.

No lifecycle expiration, checkpoint identity, owner authorization, network, publication or source financial-validation gate is relaxed by this policy.

## Source rule inventory

| ID | Class | Source | Function | Predicate |
|---|---|---|---|---|
| R001 | B | portfolio_enhanced_ai.py:512 | _text | not isinstance(value, str) or len(value) > HARD_TEXT_CHARS or (not empty and (not value.strip())) |
| R002 | B | portfolio_enhanced_ai.py:514 | _text | value.strip().startswith('<') or re.sub('\\W', '', value).lower() in PLACEHOLDER_TEXTS |
| R003 | A | portfolio_enhanced_ai.py:518 | _text | re.search('\\d', value) |
| R004 | A | portfolio_enhanced_ai.py:520 | _text | re.search('!?\\[[^\\]]*\\]\\([^)]*\\)', value) |
| R005 | B | portfolio_enhanced_ai.py:526 | _texts | not isinstance(value, list) or len(value) > HARD_LIST_ITEMS |
| R006 | A | portfolio_enhanced_ai.py:532 | _ids | not isinstance(value, list) or len(value) > LIMITS['evidence_ids'] or len(value) != len(set(value)) or (required and (not value)) |
| R007 | A | portfolio_enhanced_ai.py:533 | _ids | any((not isinstance(x, str) or x not in bundle['references'] for x in value)) |
| R008 | A | portfolio_enhanced_ai.py:538 | _reference_values | not isinstance(value, list) or len(value) > LIMITS['references'] |
| R009 | A | portfolio_enhanced_ai.py:542 | _reference_values | not isinstance(row, dict) or set(row) not in (set(REFERENCE_FIELDS), {*REFERENCE_FIELDS, 'value'}) |
| R010 | A | portfolio_enhanced_ai.py:545 | _reference_values | not isinstance(identity, str) or not isinstance(field, str) or identity not in evidence_ids |
| R011 | A | portfolio_enhanced_ai.py:546 | _reference_values | section is not None and (not _family_allowed(section, identity, bundle)) |
| R012 | A | portfolio_enhanced_ai.py:547 | _reference_values | (identity, field) not in reference_candidates(bundle, section) |
| R013 | A | portfolio_enhanced_ai.py:551 | _reference_values | expected is None or record['status'] in ('Invalid input', 'Insufficient data', 'Not applicable', 'Unverified context') |
| R014 | A | portfolio_enhanced_ai.py:552 | _reference_values | (identity, field) in seen |
| R015 | A | portfolio_enhanced_ai.py:556 | _reference_values | 'value' in row AND type(row['value']) not in (int, float) |
| R016 | A | portfolio_enhanced_ai.py:559 | _reference_values | 'value' in row AND actual is None or abs(Decimal(str(actual)) - Decimal(str(expected))) > tolerance |
| R017 | B | portfolio_enhanced_ai.py:568 | _references | Unconditional boundary/error propagation |
| R018 | B | portfolio_enhanced_ai.py:575 | _proposal | not isinstance(raw, dict) or set(raw) != set(PROPOSAL_FIELDS) |
| R019 | B | portfolio_enhanced_ai.py:583 | _proposal | raw['status'] != 'PROPOSED' or raw['mode'] not in ALLOCATION_MODES or (not isinstance(raw['entries'], list)) or (len(raw['entries']) > len(bundle['inventory'])) |
| R020 | A | portfolio_enhanced_ai.py:580 | _proposal | raw['status'] in ('UNAVAILABLE', 'NOT_APPLICABLE') AND raw['entries'] or (raw['status'] == 'UNAVAILABLE' and budget is not None) or (raw['status'] == 'NOT_APPLICABLE' and budget != 0) |
| R021 | B | portfolio_enhanced_ai.py:587 | _proposal | not isinstance(row, dict) or set(row) != {numeric, *ENTRY_FIELDS} |
| R022 | A | portfolio_enhanced_ai.py:588 | _proposal | type(row[numeric]) not in (int, float) or not math.isfinite(row[numeric]) |
| R023 | A | portfolio_enhanced_ai.py:590 | _proposal | 'holding:' + str(row['ticker']) not in ids or any((bundle['references'][i]['ticker'] not in (None, str(row['ticker'])) for i in ids)) |
| R024 | B | portfolio_enhanced_ai.py:611 | _validate_sections | not isinstance(section, dict) or set(section) != fields or section['status'] not in STATUSES |
| R025 | A | portfolio_enhanced_ai.py:615 | _validate_sections | not _status_allowed(section['status'], availability) |
| R026 | B | portfolio_enhanced_ai.py:618 | _validate_sections | section['status'] in ('UNAVAILABLE', 'NOT_APPLICABLE', 'PARTIAL') and (not limits) |
| R027 | A | portfolio_enhanced_ai.py:623 | _validate_sections | name in REFERENCE_REQUIRED and section['status'] in ('ANALYZED', 'PARTIAL') and (not cleaned['numerical_references']) and reference_candidates(bundle, name) |
| R028 | B | portfolio_enhanced_ai.py:628 | _validate_sections | name == 'executive_summary' AND section['status'] in ('ANALYZED', 'PARTIAL') and len(cleaned[field]) < LIMITS['executive_items'] |
| R029 | B | portfolio_enhanced_ai.py:635 | _validate_holdings | not isinstance(raw['holdings'], list) or len(raw['holdings']) != len(bundle['inventory']) |
| R030 | B | portfolio_enhanced_ai.py:638 | _validate_holdings | not isinstance(row, dict) or set(row) != set(HOLDING_FIELDS) |
| R031 | B | portfolio_enhanced_ai.py:640 | _validate_holdings | not isinstance(ticker, str) or ticker not in inventory or ticker in seen |
| R032 | A | portfolio_enhanced_ai.py:642 | _validate_holdings | row['action'] not in ACTIONS or row['confidence'] not in CONFIDENCE |
| R033 | A | portfolio_enhanced_ai.py:643 | _validate_holdings | CONFIDENCE.index(row['confidence']) > CONFIDENCE.index(inventory[ticker]['confidence_ceiling']) |
| R034 | A | portfolio_enhanced_ai.py:645 | _validate_holdings | row['confidence'] == 'HIGH' and (not set(ids).intersection(inventory[ticker].get('high_confidence_evidence', []))) |
| R035 | A | portfolio_enhanced_ai.py:646 | _validate_holdings | 'holding:' + ticker not in ids |
| R036 | A | portfolio_enhanced_ai.py:647 | _validate_holdings | any((bundle['references'][i]['ticker'] not in (None, ticker) for i in ids)) |
| R037 | B | portfolio_enhanced_ai.py:648 | _validate_holdings | not isinstance(row['notes'], dict) or set(row['notes']) != set(NOTES) |
| R038 | A | portfolio_enhanced_ai.py:651 | _validate_holdings | row['confidence'] in ('LOW', 'INSUFFICIENT_DATA') and (not limits) |
| R039 | A | portfolio_enhanced_ai.py:652 | _validate_holdings | inventory[ticker]['current_price'] is None and row['action'] not in ('MONITOR', 'HOLD', 'INSUFFICIENT_DATA') |
| R040 | B | portfolio_enhanced_ai.py:662 | _validate_strategy | not isinstance(proposals, dict) or set(proposals) != {'primary', 'alternatives'} or (not isinstance(proposals['alternatives'], list)) or (len(proposals['alternatives']) > __import__('portfolio_ai_validation').HARD_LIST_ITEMS) |
| R041 | B | portfolio_enhanced_ai.py:670 | _validate_strategy | not isinstance(raw['actions'], list) or not LIMITS['actions_min'] <= len(raw['actions']) <= __import__('portfolio_ai_validation').HARD_LIST_ITEMS |
| R042 | B | portfolio_enhanced_ai.py:686 | _validate_strategy | groups != set(GROUPS) or result['first_action_id'] not in identities |
| R043 | B | portfolio_enhanced_ai.py:689 | _validate_strategy | not isinstance(raw['research_candidates'], list) or len(raw['research_candidates']) > __import__('portfolio_ai_validation').HARD_LIST_ITEMS |
| R044 | A | portfolio_enhanced_ai.py:668 | _validate_strategy | isinstance(proposal, dict) and proposal.get('status') == 'PROPOSED' and (proposal.get('entries') == []) and context['proposal_required'] |
| R045 | B | portfolio_enhanced_ai.py:673 | _validate_strategy | not isinstance(row, dict) or set(row) != set(ACTION_FIELDS) |
| R046 | B | portfolio_enhanced_ai.py:674 | _validate_strategy | not isinstance(row['id'], str) or not re.fullmatch(ACTION_ID_PATTERN, row['id']) or row['id'] in identities |
| R047 | B | portfolio_enhanced_ai.py:676 | _validate_strategy | row['group'] not in GROUPS or row['priority'] not in PRIORITIES |
| R048 | A | portfolio_enhanced_ai.py:678 | _validate_strategy | row['priority'] == 'CRITICAL' and (not any((bundle['references'][i]['material'] for i in ids))) |
| R049 | B | portfolio_enhanced_ai.py:691 | _validate_strategy | not isinstance(row, dict) or set(row) != set(CANDIDATE_FIELDS) |
| R050 | A | portfolio_enhanced_ai.py:693 | _validate_strategy | not any((i in research_candidate_evidence_index(bundle).get(row['ticker'], []) for i in ids)) |
| R051 | B | portfolio_enhanced_ai.py:701 | _validate_enhanced_core | not isinstance(raw, dict) or set(raw) != expected or raw['completion'] is not True |
| R052 | A | portfolio_enhanced_ai.py:702 | _validate_enhanced_core | raw['methodologies'] != METHODOLOGIES |
| R053 | B | portfolio_enhanced_ai.py:709 | _validate_enhanced_core | not isinstance(raw['sections'], dict) or set(raw['sections']) != set(SECTIONS) |
| R054 | B | portfolio_enhanced_ai.py:724 | validate_enhanced | Unconditional boundary/error propagation |
| R055 | A | portfolio_enhanced_ai.py:723 | validate_enhanced | Unconditional boundary/error propagation |
| R056 | B | portfolio_ai_segments.py:346 | parse_segment | not isinstance(text, str) or len(text.encode('utf-8')) > HARD_RESPONSE_BYTES |
| R057 | B | portfolio_ai_segments.py:358 | parse_segment | not isinstance(data, dict) |
| R058 | B | portfolio_ai_segments.py:356 | parse_segment | Unconditional boundary/error propagation |
| R059 | B | portfolio_ai_segments.py:350 | parse_segment | k in out |
| R060 | B | portfolio_ai_segments.py:370 | validate_segment | data['segment'] != segment['id'] |
| R061 | A | portfolio_ai_segments.py:371 | validate_segment | data['snapshot_id'] != snapshot_id |
| R062 | B | portfolio_ai_segments.py:372 | validate_segment | data['completion'] is not True |
| R063 | B | portfolio_ai_segments.py:378 | validate_segment | not isinstance(data['sections'], dict) or set(data['sections']) != set(segment['sections']) |
| R064 | B | portfolio_ai_segments.py:369 | validate_segment | Unconditional boundary/error propagation |
| R065 | B | portfolio_ai_segments.py:385 | validate_segment | Unconditional boundary/error propagation |
| R066 | B | portfolio_ai_segments.py:387 | validate_segment | Unconditional boundary/error propagation |
| R067 | A | portfolio_ai_segments.py:383 | validate_segment | key == 'C' AND data['methodologies'] != METHODOLOGIES |
| R068 | B | portfolio_ai_segments.py:415 | cross_check | missing |
| R069 | B | portfolio_ai_segments.py:418 | cross_check | len(held) != len(set(held)) or set(held) != set(inventory) |
| R070 | D | portfolio_ai_segments.py:447 | cross_check | employer and any((r.get('ticker') == employer for r in c.get('research_candidates', []))) |
| R071 | A | portfolio_ai_segments.py:409 | cross_check | data.get('snapshot_id') != snapshot_id |
| R072 | A | portfolio_ai_segments.py:443 | cross_check | employer and employer in inventory and (actions.get(employer) == 'ACCUMULATE') AND isinstance(weight, (int, float)) and weight >= EMPLOYER_ACCUMULATE_BLOCK_PCT |
| R073 | D | portfolio_ai_segments.py:445 | cross_check | employer and employer in inventory and (actions.get(employer) == 'ACCUMULATE') AND isinstance(weight, (int, float)) and weight >= EMPLOYER_ACCUMULATE_BLOCK_PCT |
| R074 | D | portfolio_ai_segments.py:450 | cross_check | actions.get(row.get('ticker')) in REDUCE_ACTIONS |
| R075 | B | portfolio_ai_segments.py:411 | cross_check | name in owners |
| R076 | B | portfolio_ai_segments.py:413 | cross_check | name not in BY_KEY[key]['sections'] |
| R077 | A | portfolio_ai_segments.py:427 | cross_check | employer and ticker == employer |
| R078 | A | portfolio_ai_segments.py:429 | cross_check | actions.get(ticker) in REDUCE_ACTIONS |
| R079 | A | portfolio_ai_segments.py:437 | cross_check | proposal.get('status') == 'PROPOSED' and entries AND any((e.get('percent') is not None and float(e['percent']) < 0 or (e.get('amount') is not None and float(e['amount']) < 0) for e in entries)) |
| R080 | B | portfolio_ai_segments.py:439 | cross_check | proposal.get('status') == 'PROPOSED' and entries AND len(tickers) != len(set(tickers)) |
| R081 | A | portfolio_ai_segments.py:433 | cross_check | proposal.get('status') == 'PROPOSED' and entries AND proposal.get('mode') == 'percent' AND abs(total - 100.0) > 0.01 |
| R082 | A | portfolio_ai_segments.py:436 | cross_check | proposal.get('status') == 'PROPOSED' and entries AND proposal.get('mode') == 'percent' AND proposal.get('mode') == 'amount' and isinstance(budget, (int, float)) AND abs(total - float(budget)) > 0.005 |
| R083 | B | portfolio_ai_response.py:56 | safe_text | not isinstance(value, str) or len(value) > 80000 |
| R084 | B | portfolio_ai_response.py:58 | safe_text | re.search('<\\s*(script\|iframe\|object)\|javascript:\|```\\s*(python\|sql\|javascript\|powershell)\|\\b(?:exec\|eval)\\s*\\(', value, re.I) |
| R085 | B | portfolio_ai_response.py:66 | validate_response | not isinstance(content, str) or len(content.encode()) > MAX_RESPONSE_BYTES |
| R086 | B | portfolio_ai_response.py:138 | validate_response | not isinstance(data, dict) or set(data) != set(template) |
| R087 | A | portfolio_ai_response.py:139 | validate_response | data['schema_version'] not in ('1.0', '1.1', '1.2', '1.3', SCHEMA_VERSION) or data['snapshot_id'] != snapshot_id |
| R088 | B | portfolio_ai_response.py:147 | validate_response | not data['comprehensive_assessment'].strip() |
| R089 | B | portfolio_ai_response.py:156 | validate_response | data['supporting_sources'] |
| R090 | B | portfolio_ai_response.py:86 | validate_response | Unconditional boundary/error propagation |
| R091 | B | portfolio_ai_response.py:91 | validate_response | Unconditional boundary/error propagation |
| R092 | B | portfolio_ai_response.py:106 | validate_response | isinstance(data, dict) and data.get('schema_version') == '2.0' and isinstance(enhanced_bundle, dict) AND any((f['publication_blocked'] for f in findings)) |
| R093 | A | portfolio_ai_response.py:108 | validate_response | isinstance(data, dict) and data.get('schema_version') == '2.0' AND enhanced_bundle is None or enhanced_bundle.get('snapshot_id') != snapshot_id or 'enhanced_assessment' not in data |
| R094 | B | portfolio_ai_response.py:111 | validate_response | isinstance(data, dict) and data.get('schema_version') == '2.0' AND data.get('comprehensive_assessment') or data.get('calculation_review') or any((data.get(k) for k in LISTS)) |
| R095 | B | portfolio_ai_response.py:112 | validate_response | isinstance(data, dict) and data.get('schema_version') == '2.0' AND any(data.get('portfolio_analysis', {}).values()) |
| R096 | B | portfolio_ai_response.py:117 | validate_response | isinstance(data, dict) and data.get('schema_version') == '2.0' AND require_enhanced |
| R097 | B | portfolio_ai_response.py:142 | validate_response | data['schema_version'] != '1.0' AND not isinstance(data['analysis_findings'], list) or len(data['analysis_findings']) > 100 |
| R098 | B | portfolio_ai_response.py:145 | validate_response | data['schema_version'] != '1.0' AND len(identities) != len(set(identities)) |
| R099 | B | portfolio_ai_response.py:150 | validate_response | not isinstance(data[key], dict) or set(data[key]) - sections |
| R100 | B | portfolio_ai_response.py:153 | validate_response | not isinstance(data[key], list) or len(data[key]) > 100 |
| R101 | B | portfolio_ai_response.py:74 | validate_response | key in result |
| R102 | A | portfolio_ai_response.py:101 | validate_response | isinstance(data, dict) and data.get('schema_version') == '2.0' and isinstance(enhanced_bundle, dict) AND data.get('comprehensive_assessment') or data.get('calculation_review') or any((data.get(k) for k in LISTS)) |
| R103 | A | portfolio_ai_response.py:103 | validate_response | isinstance(data, dict) and data.get('schema_version') == '2.0' and isinstance(enhanced_bundle, dict) AND isinstance(data.get('portfolio_analysis'), dict) and any(data['portfolio_analysis'].values()) |
| R104 | A | portfolio_ai_response.py:105 | validate_response | isinstance(data, dict) and data.get('schema_version') == '2.0' and isinstance(enhanced_bundle, dict) AND data.get('snapshot_id') != snapshot_id or enhanced_bundle.get('snapshot_id') != snapshot_id |
| R105 | B | portfolio_ai_response.py:168 | validate_response | not isinstance(row, dict) or set(row) - allowed or (not isinstance(row.get('observation'), str)) |
| R106 | B | portfolio_ai_response.py:169 | validate_response | row.get('ticker') is not None and row['ticker'] not in tickers |
| R107 | B | portfolio_ai_response.py:170 | validate_response | row.get('section') is not None and row['section'] not in sections |
| R108 | B | portfolio_ai_response.py:171 | validate_response | row.get('source') |
| R109 | A | portfolio_ai_response.py:174 | validate_response | name not in ('score', 'percentage', 'confidence') and value is not None and (not isinstance(value, str)) |
| R110 | A | portfolio_ai_response.py:178 | validate_response | name in row AND type(value) not in (int, float) or not math.isfinite(value) or (not 0 <= value <= (1 if name == 'confidence' else 100)) |
| R111 | B | portfolio_ai_validation.py:111 | collect_findings | '$' |
| R112 | B | portfolio_ai_validation.py:119 | collect_findings | 'completion' |
| R113 | B | portfolio_ai_validation.py:121 | collect_findings | 'sections' |
| R114 | B | portfolio_ai_validation.py:65 | collect_findings | path |
| R115 | B | portfolio_ai_validation.py:66 | collect_findings | path |
| R116 | C | portfolio_ai_validation.py:67 | collect_findings | path |
| R117 | B | portfolio_ai_validation.py:72 | collect_findings | path |
| R118 | B | portfolio_ai_validation.py:73 | collect_findings | path |
| R119 | C | portfolio_ai_validation.py:74 | collect_findings | path |
| R120 | B | portfolio_ai_validation.py:77 | collect_findings | path |
| R121 | B | portfolio_ai_validation.py:78 | collect_findings | path |
| R122 | B | portfolio_ai_validation.py:79 | collect_findings | path |
| R123 | A | portfolio_ai_validation.py:80 | collect_findings | path |
| R124 | B | portfolio_ai_validation.py:85 | collect_findings | path |
| R125 | B | portfolio_ai_validation.py:108 | collect_findings | path |
| R126 | B | portfolio_ai_validation.py:110 | bounded collection boundary | '$' |
| R127 | A | portfolio_ai_validation.py:117 | collect_findings | 'snapshot_id' |
| R128 | B | portfolio_ai_validation.py:118 | collect_findings | 'segment' |
| R129 | B | portfolio_ai_validation.py:123 | collect_findings | 'sections.' + name |
| R130 | B | portfolio_ai_validation.py:125 | collect_findings | 'sections.' + name |
| R131 | B | portfolio_ai_validation.py:130 | collect_findings | path + '.status' |
| R132 | B | portfolio_ai_validation.py:134 | collect_findings | path + '.limitations' |
| R133 | A | portfolio_ai_validation.py:136 | collect_findings | path + '.numerical_references' |
| R134 | B | portfolio_ai_validation.py:145 | collect_findings | 'holdings' |
| R135 | B | portfolio_ai_validation.py:147 | collect_findings | 'holdings' |
| R136 | A | portfolio_ai_validation.py:167 | collect_findings | 'methodologies' |
| R137 | B | portfolio_ai_validation.py:197 | collect_findings | 'actions' |
| R138 | C | portfolio_ai_validation.py:198 | collect_findings | 'actions' |
| R139 | B | portfolio_ai_validation.py:214 | collect_findings | 'actions.group' |
| R140 | B | portfolio_ai_validation.py:215 | collect_findings | 'first_action_id' |
| R141 | B | portfolio_ai_validation.py:220 | collect_findings | 'research_candidates' |
| R142 | C | portfolio_ai_validation.py:221 | collect_findings | 'research_candidates' |
| R143 | A | portfolio_ai_validation.py:63 | collect_findings | path |
| R144 | B | portfolio_ai_validation.py:63 | collect_findings | path |
| R145 | A | portfolio_ai_validation.py:70 | collect_findings | path |
| R146 | B | portfolio_ai_validation.py:70 | collect_findings | path |
| R147 | A | portfolio_ai_validation.py:82 | collect_findings | path |
| R148 | B | portfolio_ai_validation.py:90 | collect_findings | here |
| R149 | B | portfolio_ai_validation.py:92 | collect_findings | here |
| R150 | A | portfolio_ai_validation.py:93 | collect_findings | here + '.evidence_id' |
| R151 | A | portfolio_ai_validation.py:95 | collect_findings | here + '.evidence_id' |
| R152 | A | portfolio_ai_validation.py:96 | collect_findings | here + '.evidence_id' |
| R153 | A | portfolio_ai_validation.py:97 | collect_findings | here + '.field' |
| R154 | B | portfolio_ai_validation.py:98 | collect_findings | here |
| R155 | A | portfolio_ai_validation.py:131 | collect_findings | path + '.status' |
| R156 | B | portfolio_ai_validation.py:156 | collect_findings | path + '.ticker' |
| R157 | B | portfolio_ai_validation.py:158 | collect_findings | path + '.action' |
| R158 | B | portfolio_ai_validation.py:159 | collect_findings | path + '.confidence' |
| R159 | A | portfolio_ai_validation.py:161 | collect_findings | path + '.confidence' |
| R160 | A | portfolio_ai_validation.py:162 | collect_findings | path + '.evidence_ids' |
| R161 | A | portfolio_ai_validation.py:163 | collect_findings | path + '.evidence_ids' |
| R162 | B | portfolio_ai_validation.py:164 | collect_findings | path + '.limitations' |
| R163 | A | portfolio_ai_validation.py:165 | collect_findings | path + '.action' |
| R164 | B | portfolio_ai_validation.py:171 | collect_findings | 'allocations.alternatives' |
| R165 | C | portfolio_ai_validation.py:172 | collect_findings | 'allocations.alternatives' |
| R166 | A | portfolio_ai_validation.py:191 | collect_findings | path |
| R167 | B | portfolio_ai_validation.py:203 | collect_findings | path + '.id' |
| R168 | B | portfolio_ai_validation.py:205 | collect_findings | path + '.priority' |
| R169 | A | portfolio_ai_validation.py:208 | collect_findings | path + '.priority' |
| R170 | D | portfolio_ai_validation.py:211 | collect_findings | path + '.consideration' |
| R171 | A | portfolio_ai_validation.py:227 | collect_findings | path + '.evidence_ids' |
| R172 | A | portfolio_ai_validation.py:234 | collect_findings | 'allocations' |
| R173 | D | portfolio_ai_validation.py:235 | collect_findings | 'actions' |
| R174 | A | portfolio_ai_validation.py:106 | collect_findings | here + '.value' |
| R175 | A | portfolio_ai_validation.py:160 | collect_findings | path + '.confidence' |
| R176 | B | portfolio_ai_validation.py:176 | collect_findings | path + '.status' |
| R177 | A | portfolio_ai_validation.py:195 | collect_findings | path |
| R178 | D | portfolio_ai_validation.py:218 | collect_findings | 'first_action_id' |
| R179 | A | portfolio_ai_validation.py:246 | collect_findings | path |
| R180 | D | portfolio_ai_validation.py:141 | collect_findings | path + '.' + field |
| R181 | B | portfolio_ai_validation.py:142 | collect_findings | path + '.' + field |
| R182 | A | portfolio_ai_validation.py:194 | collect_findings | path |
| R183 | A | portfolio_ai_validation.py:185 | collect_findings | entry_path + '.' + numeric |
| R184 | A | portfolio_ai_validation.py:186 | collect_findings | entry_path + '.ticker' |
| R185 | A | portfolio_ai_validation.py:190 | collect_findings | entry_path + '.evidence_ids' |

## Canonical numerical evidence and reviewed derivatives

Each application-owned metric has one canonical numerical record. `app:health / health_score` is the canonical Health score; the legacy `verified:health` record stores the same value as `overall` and is qualitative-only in the enhanced contract (it may appear in `evidence_ids`, never as a numerical reference). `reference_candidates()` excludes every `existing_evidence` record, the strict schemas enumerate exact per-section ID/field pairs, and `verified:health / health_score` is therefore rejected by the schema, the prompt options and the validator. `portfolio_ai_review.canonical_evidence_audit()` verifies this read-only against any captured bundle.

A response that fails validation is never repaired in place. `portfolio_ai_review.py` can *propose* a citation correction only when the cited identifier is a declared legacy alias of an application-owned record, the intended metric is unambiguous, the canonical field exists and is eligible for that exact section, and the legacy value agrees with the canonical value in the original captured evidence. Everything else is rejected. A proposal is stored as a separate reviewed derivative with its own identity (`rd-…`), the original response's hashes and findings, each correction's original and proposed references, evidence and justification, and an append-only event log. Each correction requires explicit, named, digest-bound human approval; nothing is approved automatically. The derivative may differ from the original only at the listed citation fields (and the one evidence-ID binding those citations require); allocations, actions, recommendations, numbers and narrative are never changed. It is always labelled a reviewed derivative — never an untouched provider response and never an independently validated live generation — in the viewer, the export and persisted metadata, and a historical or expired snapshot is labelled as not current. Publication additionally requires approval and an unexpired snapshot; expiration is never extended.

The exact-pair schemas change the schema hash that A/B/C checkpoint bindings include. Checkpoints written before that change keep a valid integrity digest and still validate, but the current code will not reuse them for a live continuation (binding mismatch on `schema hash`); the reviewed-derivative path does not rebind them.
