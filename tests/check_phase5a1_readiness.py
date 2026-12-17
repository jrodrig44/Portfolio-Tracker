"""Readiness preflight: safe configuration fields and SEC guard, no paid calls."""
import json,os
from pathlib import Path
from dotenv import dotenv_values
from research_sources import SEC_DIRECTORY,SEC_FACTS
from research_retrieval import PublicRetriever
values={**dotenv_values('.env'),**os.environ}
print(json.dumps({'model':values.get('ONEMIN_AI_MODEL','gpt-5.6-sol'),'base_url':values.get('ONEMIN_AI_BASE_URL','https://api.1min.ai'),
 'source_file_configured':bool(values.get('PORTFOLIO_RESEARCH_SOURCE_FILE')),'user_agent_configured':bool(values.get('PORTFOLIO_RESEARCH_USER_AGENT')),
 'research_enabled':values.get('PORTFOLIO_PUBLIC_RESEARCH_ENABLED','false')},indent=2))
agent=values.get('PORTFOLIO_RESEARCH_USER_AGENT')
if not agent:
    retriever=PublicRetriever('Portfolio Tracker readiness preflight')
    for spec,url in ((SEC_DIRECTORY,SEC_DIRECTORY.url_template),(SEC_FACTS,'https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json')):
        try: retriever.fetch(spec,url)
        except ValueError as exc: print(spec.source_id,type(exc).__name__,str(exc),'HTTP requests:',retriever.requests)
else:
    print('Configured contact exists; manual review of configured source access policy needed before public smoke trial')
