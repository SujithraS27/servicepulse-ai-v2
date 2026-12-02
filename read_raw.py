import sys, pandas as pd
sys.path.insert(0, 'd:\\xgboost_target')
df = pd.read_csv('features.csv')
print('Total:', len(df))
print('SD:', (df['segment'] == 'Sleeping Dogs').sum())
print('opted:', (df['opted_out'] == 1).sum())
for c in df.columns:
    if 'consent' in c.lower() or 'opt' in c.lower():
        print(c, df[c].value_counts().to_dict())
print('Action:', df['recommended_action'].value_counts().to_dict())
