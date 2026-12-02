import sys
sys.path.insert(0, 'd:\\xgboost_target')
from v2.backend.services.customer_service import get_customer_store
store = get_customer_store()
df = store.df

# Precise counts
sd_all = int((df['segment'] == 'Sleeping Dogs').sum())
opt_all = int((df['opted_out'] == 1).sum())

# opted out AND NOT Sleeping Dogs
opt_not_sd = int(((df['opted_out'] == 1) & (df['segment'] != 'Sleeping Dogs')).sum())
# opted out AND Sleeping Dogs
opt_sd = int(((df['opted_out'] == 1) & (df['segment'] == 'Sleeping Dogs')).sum())

# action=none counts
none_all = int((df['recommended_action'] == 'none').sum())
sd_none = int(((df['segment'] == 'Sleeping Dogs') & (df['recommended_action'] == 'none')).sum())
none_not_sd = int(((df['segment'] != 'Sleeping Dogs') & (df['recommended_action'] == 'none')).sum())

print('=== PRECISE COUNTS ===')
print(f'Sleeping Dogs (all): {sd_all}')
print(f'Opted out (all): {opt_all}')
print(f'Opted out AND NOT Sleeping Dogs: {opt_not_sd}')
print(f'Opted out AND Sleeping Dogs: {opt_sd}')
print(f'action=none (all): {none_all}')
print(f'SD with action=none: {sd_none}')
print(f'Non-SD with action=none: {none_not_sd}')
print()

print('Unique exclusions math:')
print(f'  25000 - SD_only - opted_not_sd = {25000 - sd_all - opt_not_sd}')
print(f'  (assuming opted_sd are subset of SD)')
print(f'  25000 - SD - opted_not_sd = {25000 - sd_all - opt_not_sd}')
print()

# Check if opted_sd + opted_not_sd = opt_all
print(f'opt_sd + opt_not_sd = {opt_sd + opt_not_sd}, opt_all = {opt_all}')
print(f'Match: {opt_sd + opt_not_sd == opt_all}')
