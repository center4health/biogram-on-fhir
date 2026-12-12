"""
main_monthly.py
Generates a multi-panel monthly biogram heatmap figure from the master CSV.
Each panel = one calendar month. Color = %Susceptible per organism x drug.
Cells with n < 30 are shown as grey (insufficient data).
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import os
import re
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../backend"))
from dotenv import load_dotenv
import processor
import mappings as mp

load_dotenv()

BASE_PATH = os.path.expanduser(os.getenv("BASE_PATH", ""))
MASTER_CSV = os.path.join(BASE_PATH, os.getenv("MASTER_CSV", ""))
MIN_N = 30  # Minimum isolates required to display a cell

# True  = ED / inpatient / ICU cultures only (previous behavior)
# False = include outpatient cultures, matching the hospital antibiogram
EXCLUDE_OUTPATIENT = False

# True  = report lab-named resistance phenotypes (e.g. "ESBL Escherichia coli",
#         "Methicillin Resistant Staphylococcus aureus") as separate rows,
#         matching the hospital antibiogram
# False = pool them into the base species (previous behavior)
SPLIT_PHENOTYPES = True

# Months to plot, e.g. ["2026-02"]. None = last 4 complete months (previous behavior)
TARGET_MONTHS = None

# Phenotype is taken from the raw lab organism name only (not from S/I/R results),
# because the hospital antibiogram splits rows by reported organism name.
# First matching pattern wins.
PHENOTYPE_NAME_PATTERNS = {
    "ESBL": r"ESBL|EXTENDED SPECTRUM",
    "MRSA": r"\bMRSA\b|METHICILLIN[- ]?RESISTANT",
    "VRE":  r"\bVRE\b|VANCOMYCIN[- ]?RESISTANT",
    "CRE":  r"\bCRE\b|CARBAPENEM[- ]?RESISTANT",
}

_tag = ("inpt" if EXCLUDE_OUTPATIENT else "allloc") + ("_split" if SPLIT_PHENOTYPES else "_pooled")
OUTPUT_FIG = os.path.join(BASE_PATH, f"./biogram-in-a-box/monthly_biogram_figure_{_tag}.png")
OUTPUT_CSV = os.path.join(BASE_PATH, f"./biogram-in-a-box/monthly_biogram_stats_{_tag}.csv")

# --- Customize these for the figure ---
FOCUS_ORGANISMS_POOLED = [
    "ESCHERICHIA COLI",
    "KLEBSIELLA PNEUMONIAE",
    "PSEUDOMONAS AERUGINOSA",
    "STAPHYLOCOCCUS AUREUS",
    "ENTEROCOCCUS FAECALIS",
    "ENTEROCOCCUS FAECIUM",
]

FOCUS_ORGANISMS_SPLIT = [
    "ESCHERICHIA COLI",
    "ESCHERICHIA COLI (ESBL)",
    "KLEBSIELLA PNEUMONIAE",
    "KLEBSIELLA PNEUMONIAE (ESBL)",
    "PSEUDOMONAS AERUGINOSA",
    "STAPHYLOCOCCUS AUREUS",
    "STAPHYLOCOCCUS AUREUS (MRSA)",
    "ENTEROCOCCUS FAECALIS",
    "ENTEROCOCCUS FAECALIS (VRE)",
    "ENTEROCOCCUS FAECIUM",
    "ENTEROCOCCUS FAECIUM (VRE)",
]

FOCUS_ORGANISMS = FOCUS_ORGANISMS_SPLIT if SPLIT_PHENOTYPES else FOCUS_ORGANISMS_POOLED

FOCUS_DRUGS = [
    "AMPICILLIN",
    "CEFTRIAXONE",
    "CEFEPIME",
    "MEROPENEM",
    "CIPROFLOXACIN",
    "GENTAMICIN",
    "TRIMETHOPRIM/SULFAMETHOXAZOLE",
    "VANCOMYCIN",
    "OXACILLIN",
]
# --------------------------------------


def assign_report_organism(df):
    """Report_Organism = Bug_Name_Clean, plus a phenotype suffix taken from the raw lab name."""
    df['Report_Organism'] = df['Bug_Name_Clean']
    if not SPLIT_PHENOTYPES:
        return df
    for label, pattern in PHENOTYPE_NAME_PATTERNS.items():
        unlabeled = df['Report_Organism'] == df['Bug_Name_Clean']
        hit = unlabeled & df['Bug_Name_Raw'].str.contains(pattern, regex=True, na=False)
        df.loc[hit, 'Report_Organism'] = df.loc[hit, 'Bug_Name_Clean'] + f" ({label})"
    return df


def format_organism_label(org):
    """'ESCHERICHIA COLI (ESBL)' -> 'Escherichia coli (ESBL)'"""
    base, _, suffix = org.partition(" (")
    return base.capitalize() + (f" ({suffix}" if suffix else "")


def compute_monthly_stats(df, month_label):
    """Calculate %S per organism x drug for a given month's data, with deduplication matching processor.py."""
    results = []

    df = df.copy()
    df['Dedup_Key'] = df['PatientID'].astype(str) + '_' + df['Report_Organism'].astype(str)
    df = df.sort_values(['PatientID', 'Timestamp'])
    df = df[df['Timestamp'] == df.groupby('Dedup_Key')['Timestamp'].transform('min')]
    df['Isolate_Key'] = df['Dedup_Key'] + '_' + df['Timestamp'].astype(str)
    df = df.drop_duplicates(subset=['Isolate_Key', 'Drug_Name'], keep='first')

    for org in FOCUS_ORGANISMS:
        org_df = df[df['Report_Organism'] == org]
        for drug in FOCUS_DRUGS:
            drug_df = org_df[org_df['Drug_Name'] == drug]
            total = len(drug_df)
            if total == 0:
                results.append({"Month": month_label, "Organism": org, "Drug": drug, "S_pct": np.nan, "n": 0})
                continue
            s_count = drug_df['Interpretation'].isin(processor.S_SET).sum()
            results.append({
                "Month": month_label,
                "Organism": org,
                "Drug": drug,
                "S_pct": round(s_count / total * 100),
                "n": total
            })
    return results


def main():
    if not os.path.exists(MASTER_CSV):
        print(f"[ERROR] Master CSV not found: {MASTER_CSV}")
        return

    df = pd.read_csv(MASTER_CSV)

    df['Timestamp'] = pd.to_datetime(df['Timestamp'], errors='coerce')
    df = df[df['Timestamp'] >= '2026-01-01']
    print(f"[INFO] Filtered to 2026 data: {len(df)} rows")

    if EXCLUDE_OUTPATIENT:
        # Exclude outpatient cultures (no ED/inpatient encounter location match)
        df['Location'] = df['Location'].replace("Outpatient", "Other")
        culture_loc = (df.groupby(['PatientID', 'Timestamp'])['Location']
                         .agg(lambda x: x.mode().iat[0]))
        df['Location'] = df.set_index(['PatientID', 'Timestamp']).index.map(culture_loc).values
        df = df[df['Location'] != 'Other']
        print(f"[INFO] Excluding outpatient (Other) cultures: {len(df)} rows")
    else:
        print("[INFO] Including outpatient (Other) cultures")

    df = processor.clean_data(df)
    df = assign_report_organism(df)
    print(f"[INFO] Phenotype split by lab name: {SPLIT_PHENOTYPES}")
    df['Month'] = df['Timestamp'].dt.to_period('M').dt.strftime('%Y-%m')

    all_months = sorted(df['Month'].dropna().unique())
    print(f"[INFO] Found {len(all_months)} months: {all_months}")

    if TARGET_MONTHS:
        months = [m for m in TARGET_MONTHS if m in all_months]
        missing = [m for m in TARGET_MONTHS if m not in all_months]
        if missing:
            print(f"[WARN] Requested months not in data: {missing}")
    else:
        # Exclude the current (potentially incomplete) month
        months = all_months[:-1][-4:]
    print(f"[INFO] Using months: {months}")

    if not months:
        print("[ERROR] Not enough complete months to display.")
        return

    # Compute stats per month
    all_results = []
    for month in months:
        month_df = df[df['Month'] == month]
        all_results.extend(compute_monthly_stats(month_df, month))

    results_df = pd.DataFrame(all_results)

    # Save stats and print a "%S (n)" table per month for comparison with the hospital antibiogram
    os.makedirs(os.path.dirname(OUTPUT_CSV), exist_ok=True)
    results_df.to_csv(OUTPUT_CSV, index=False)
    print(f"[INFO] Stats saved: {OUTPUT_CSV}")

    short_drug = {'TRIMETHOPRIM/SULFAMETHOXAZOLE': 'TMP-SMX'}
    for month in months:
        m = results_df[results_df['Month'] == month].copy()
        m['cell'] = [f"{int(s)}% ({int(n)})" if n > 0 else "-" for s, n in zip(m['S_pct'], m['n'])]
        table = (m.pivot(index='Organism', columns='Drug', values='cell')
                   .reindex(index=FOCUS_ORGANISMS, columns=FOCUS_DRUGS))
        table.index = [format_organism_label(o) for o in table.index]
        table.columns = [short_drug.get(d, d) for d in table.columns]
        print(f"\n=== {month}: %S (n tested), no MIN_N filter ===")
        print(table.to_string())
    print()

    # --- Plot: 2x2 grid ---
    n_months = len(months)
    n_cols = min(n_months, 2)
    n_rows = (n_months + 1) // 2
    panel_h = 1.5 * len(FOCUS_ORGANISMS)  # 9 inches for the original 6 organisms
    fig, axes = plt.subplots(n_rows, n_cols, figsize=(13 * n_cols, panel_h * n_rows),
                             sharey=True, squeeze=False)
    axes = np.array(axes).flatten()

    cmap = plt.cm.RdYlGn
    norm = mcolors.Normalize(vmin=0, vmax=100)
    for ax, month in zip(axes, months):
        month_data = results_df[results_df['Month'] == month]
        pivot = month_data.pivot(index='Organism', columns='Drug', values='S_pct')
        pivot = pivot.reindex(index=FOCUS_ORGANISMS, columns=FOCUS_DRUGS)
        n_pivot = month_data.pivot(index='Organism', columns='Drug', values='n')
        n_pivot = n_pivot.reindex(index=FOCUS_ORGANISMS, columns=FOCUS_DRUGS)

        # Only show cells where n >= MIN_N
        masked = np.where(n_pivot.values >= MIN_N, pivot.values, np.nan)
        ax.imshow(masked, cmap=cmap, norm=norm, aspect='auto')

        ax.set_xticks(range(len(FOCUS_DRUGS)))
        ax.set_xticklabels([d.replace('TRIMETHOPRIM/SULFAMETHOXAZOLE', 'TMP-SMX') for d in FOCUS_DRUGS],
                           rotation=45, ha='right', fontsize=22)
        ax.set_yticks(range(len(FOCUS_ORGANISMS)))
        ax.set_yticklabels([format_organism_label(o) for o in FOCUS_ORGANISMS], fontsize=22)
        ax.set_title(month, fontsize=24, fontweight='bold')

        # Annotate cells
        for i, org in enumerate(FOCUS_ORGANISMS):
            for j, drug in enumerate(FOCUS_DRUGS):
                val = pivot.iloc[i, j]
                n = n_pivot.iloc[i, j]
                if pd.isna(n) or n == 0:
                    continue
                if n < MIN_N:
                    continue
                else:
                    ax.text(j, i, f"{int(val)}%\n(n={int(n)})",
                            ha='center', va='center', fontsize=18,
                            color='black' if 20 < val < 80 else 'white')

    # Hide unused axes if months < 4
    for ax in axes[len(months):]:
        ax.set_visible(False)

    fig.suptitle('Monthly Antibiogram — %Susceptible by Organism and Antibiotic',
                 fontsize=30, fontweight='bold')
    plt.tight_layout(rect=[0, 0, 0.93, 0.97])

    cbar_ax = fig.add_axes([0.95, 0.15, 0.015, 0.7])
    cbar = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap),
                        cax=cbar_ax, orientation='vertical')
    cbar.set_label('%Susceptible', fontsize=20)

    plt.savefig(OUTPUT_FIG, dpi=300, bbox_inches='tight')
    print(f"[INFO] Figure saved: {OUTPUT_FIG}")


if __name__ == "__main__":
    main()
