import json, sys
sys.path.append(r'D:/servicepulse-ai-v2-pilot-control-room')
from v2.backend.services.pilot_impact_service import get_impact_guardrails
res = get_impact_guardrails(outcome_source='sandbox_only')
print(json.dumps(res, indent=2))
