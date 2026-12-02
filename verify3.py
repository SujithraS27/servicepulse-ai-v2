import sys, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, 'd:\\xgboost_target')
from v2.backend.services.customer_service import get_customer_store
store = get_customer_store()
df = store.df
opt_not_sd = df[((df['opted_out'] == 1) & (df['segment'] != 'Sleeping Dogs'))]
none_c = int((opt_not_sd['recommended_action'] == 'none').sum())
other_c = int((opt_not_sd['recommended_action'] != 'none').sum())
print('425 non-SD opted-out:')
print(f'  action=none: {none_c}')
print(f'  other action: {other_c}')
if other_c > 0:
    print(f'  action dist: {opt_not_sd["recommended_action"].value_counts().to_dict()}')
