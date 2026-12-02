import sys, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, 'd:\\xgboost_target')
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.worklist_service import _get_eligible_customers, get_worklist
from v2.backend.services.model_service import evaluate_customer_actions
from v2.config import ACTIONS
from v2.backend.config import ADVISOR_DAILY_CAPACITY
from collections import defaultdict
import pandas as pd

store = get_customer_store()
df = store.df

# First, the mutually exclusive classification (order matching production worklist logic)
print('=== MUTUALLY EXCLUSIVE CLASSIFICATION (production worklist order) ===')
print('Order: SD -> opted_out -> missing_consent -> action=none -> eligible')
classification = {
    'sleeping_dog': 0,
    'opted_out': 0,
    'missing_consent': 0,
    'action_none': 0,
    'eligible': 0,
}
for _, r in df.iterrows():
    seg = str(r['segment'])
    opt_o = bool((r.get('opted_out') or 0) == 1)
    sms_c = bool((r.get('sms_consent') or 0) == 1)
    email_c = bool((r.get('email_consent') or 0) == 1)
    call_c = bool((r.get('call_consent') or 0) == 1)
    has_consent = sms_c or email_c or call_c
    act = str(r['recommended_action'])
    if seg == 'Sleeping Dogs':
        classification['sleeping_dog'] += 1
    elif opt_o:
        classification['opted_out'] += 1
    elif not has_consent:
        classification['missing_consent'] += 1
    elif act == 'none':
        classification['action_none'] += 1
    else:
        classification['eligible'] += 1

total = sum(classification.values())
print(f'Classification: {classification}')
print(f'Total: {total}')
print(f'Equals 25000: {total == 25000}')
print()

# Worklist discrepancy
print('=== WORKLIST DISCREPANCY ===')
eligible = _get_eligible_customers(store)
wl = get_worklist()
print(f'_get_eligible_customers(): {len(eligible)}')
print(f'get_worklist(): {len(wl)}')

# Check unique customer IDs
if hasattr(eligible, 'shape') and 'customer_id' in eligible.columns:
    print(f'Eligible unique customer IDs: {eligible["customer_id"].nunique()}')
if hasattr(wl, 'shape') and 'customer_id' in wl.columns:
    print(f'Worklist unique customer IDs: {wl["customer_id"].nunique()}')
    print(f'Worklist total rows: {len(wl)}')
    print(f'Worklist duplicates: {wl["customer_id"].duplicated().sum()}')
    extra_wl = len(wl) - wl['customer_id'].nunique()
    print(f'Worklist extra rows beyond unique customers: {extra_wl}')

if hasattr(eligible, 'shape') and 'customer_id' in eligible.columns:
    extra_el = len(eligible) - eligible['customer_id'].nunique()
    print(f'Eligible extra rows beyond unique customers: {extra_el}')

# Check for non-customer rows (e.g., headers, summaries)
if hasattr(wl, 'shape'):
    print(f'Worklist dtype check:')
    for col in wl.columns[:5]:
        sample = wl[col].dropna()
        if len(sample) > 0:
            print(f'  {col}: dtype={sample.dtype}, sample values: {sample.head(3).tolist()}')

# Check the 4 mutually exclusive categories that sum to 25000
print()
print('=== RECONCILIATION ===')
sd_all = int((df['segment'] == 'Sleeping Dogs').sum())
opt_all = int((df['opted_out'] == 1).sum())
opt_not_sd = int(((df['opted_out'] == 1) & (df['segment'] != 'Sleeping Dogs')).sum())
opt_sd = int(((df['opted_out'] == 1) & (df['segment'] == 'Sleeping Dogs')).sum())
none_all = int((df['recommended_action'] == 'none').sum())
sd_none = int(((df['segment'] == 'Sleeping Dogs') & (df['recommended_action'] == 'none')).sum())
none_not_sd = int(((df['segment'] != 'Sleeping Dogs') & (df['recommended_action'] == 'none')).sum())

# From classification
print(f'Sleeping Dogs: {classification["sleeping_dog"]}')
print(f'Opted out: {classification["opted_out"]}')
print(f'Missing consent: {classification["missing_consent"]}')
print(f'Action=none: {classification["action_none"]}')
print(f'Eligible: {classification["eligible"]}')
print(f'Sum: {sum(classification.values())}')
print(f'Equals 25000: {sum(classification.values()) == 25000}')

# The 4 categories the user originally proposed
print()
print('=== USER\'S ORIGINAL CATEGORIES ===')
print(f'  25000 - 2410 (SD) = 22590')
print(f'  22590 - 303 (assumed filtering) = 22287')
print(f'  Discrepancy: 22287 != 22122 (diff = 165)')
print()
print('=== CORRECTED CATEGORIES ===')
print(f'  25000 - 2410 (SD) - 425 (opted_not_sd) - 43 (missing_consent_non_sd) = {25000 - sd_all - opt_not_sd - 43}')
print(f'  Matches 22122: {25000 - sd_all - opt_not_sd - 43 == 22122}')
