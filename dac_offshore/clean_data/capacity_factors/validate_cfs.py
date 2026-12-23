from pathlib import Path
import pandas as pd

cf_folder = Path(__file__).parent
old_folder = cf_folder / "old"

results = []

# Climate years to check
climate_years = [1995, 2008, 2009]

for cy in climate_years:
    filename = f"wind_offshore{cy}.csv"
    
    # Read old and new files
    old_file = old_folder / filename
    new_file = cf_folder / filename
    
    df_old = pd.read_csv(old_file, index_col=0)
    df_new = pd.read_csv(new_file, index_col=0)
    
    # Calculate statistics for each node
    for node in df_old.columns:
        if node in df_new.columns:
            cf_old_avg = df_old[node].mean()
            cf_new_avg = df_new[node].mean()
            
            cf_old_min = df_old[node].min()
            cf_new_min = df_new[node].min()
            
            cf_old_max = df_old[node].max()
            cf_new_max = df_new[node].max()
            
            results.append({
                "Node": node,
                "CY": cy,
                "cf_old_avg": cf_old_avg,
                "cf_new_avg": cf_new_avg,
                "cf_old_min": cf_old_min,
                "cf_new_min": cf_new_min,
                "cf_old_max": cf_old_max,
                "cf_new_max": cf_new_max,
            })

# Create long table
df_results = pd.DataFrame(results)
output_file = cf_folder / "cf_comparison.csv"
df_results.to_csv(output_file, index=False)
print(f"✓ Exported capacity factor comparison to {output_file}")
print(f"\nSummary ({len(df_results)} rows):")
print(df_results.head(10))

cf_folder = Path(__file__).parent

results = []

# Climate years to check
climate_years = [1995, 2008, 2009]

for cy in climate_years:
    filename = f"wind_onshore{cy}.csv"

    # Read old and new files
    new_file = cf_folder / filename

    df_new = pd.read_csv(new_file, index_col=0)

    # Calculate statistics for each node
    for node in df_new.columns:
        cf_new_avg = df_new[node].mean()

        cf_new_min = df_new[node].min()

        cf_new_max = df_new[node].max()

        results.append({
            "Node": node,
            "CY": cy,
            "cf_new_avg": cf_new_avg,
            "cf_new_min": cf_new_min,
            "cf_new_max": cf_new_max,
        })

# Create long table
df_results = pd.DataFrame(results)
output_file = cf_folder / "cf_onshore.csv"
df_results.to_csv(output_file, index=False)
print(f"✓ Exported capacity factor comparison to {output_file}")
print(f"\nSummary ({len(df_results)} rows):")
print(df_results.head(10))
