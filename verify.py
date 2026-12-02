import sys
sys.path.insert(0, 'd:\\xgboost_target')
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.worklist_service import _get_eligible_customers, get_worklist
store = get_customer_store()
df = store.df

sd_all = int((df['segment'] == 'Sleeping Dogs').sum())
opt_all = int((df['opted_out'] == 1).sum())
opt_not_sd = int(((df['opted_out'] == 1) & (df['segment'] != 'Sleeping Dogs')).sum())
opt_sd = int(((df['opted_out'] == 1) & (df['segment'] == 'Sleeping Dogs')).sum())
none_all = int((df['recommended_action'] == 'none').sum())
sd_none = int(((df['segment'] == 'Sleeping Dogs') & (df['recommended_action'] == 'none')).sum())
none_not_sd = int(((df['segment'] != 'Sleeping Dogs') & (df['recommended_action'] == 'none')).sum())

opt_not_sd_df = df[((df['opted_out'] == 1) & (df['segment'] != 'Sleeping Dogs'))]
none_count = int((opt_not_sd_df['recommended_action'] == 'none').sum())
other_count = int((opt_not_sd_df['recommended_action'] != 'none').sum())

print('425 non-SD opted-out:')
print(f'  With action=none: {none_count}')
print(f'  With other action: {other_count}')
if other_count > 0:
    print(f'  Action distribution: {opt_not_sd_df["recommended_action"].value_counts().to_dict()}')

sms_c = (opt_not_sd_df['sms_consent'] == 1)
email_c = (opt_not_sd_df['email_consent'] == 1)
call_c = (opt_not_sd_df['call_consent'] == 1)
has_consent = sms_c | email_c | call_c
print(f'  Has consent: {has_consent.sum()} / {len(opt_not_sd_df)}')
print(f'  No consent: {(~has_consent).sum()} / {len(opt_not_sd_df)}')

eligible = _get_eligible_customers(store)
wl = get_worklist()

print(f'_get_eligible_customers(): {len(eligible)}')
print(f'get_worklist(): {len(wl)}')

if hasattr(eligible, 'shape'):
    print(f'Eligible shape: {eligible.shape}, columns: {eligible.columns.tolist()}')
if hasattr(wl, 'shape'):
    print(f'Worklist shape: {wl.shape}, columns: {wl.columns.tolist()}')
    if 'customer_id' in wl.columns:
        print(f'Unique customer IDs in worklist: {wl["customer_id"].nunique()}')
        print(f'Duplicate customer_ids: {wl["customer_id"].duplicated().sum()}')
        extra = len(wl) - wl['customer_id'].nunique()
        print(f'Extra rows beyond unique customers: {extra}')
    if 'customer_id' in eligible.columns:
        print(f'Unique customer IDs in eligible: {eligible["customer_id"].nunique()}')
