import pandas as pd
import os
import re
import mappings as mp
from dotenv import load_dotenv

load_dotenv()

# Configuration
BASE_PATH = os.path.expanduser(os.getenv("BASE_PATH", ""))
INPUT_FILE = os.path.join(BASE_PATH, os.getenv("MASTER_CSV", ""))
OUTPUT_DIR = os.path.join(BASE_PATH, os.getenv("CSV_OUTPUT_DIR", ""))

if not os.path.exists(OUTPUT_DIR):
    os.makedirs(OUTPUT_DIR)

# S/I/R Definition
S_SET = ['Susceptible', 'S', 'Susceptible-Dose Dependent', 'Sdd', 'Dose Dependent']
I_SET = ['Intermediate', 'I']
R_SET = ['Resistant', 'R', 'Non-Susceptible', 'Not Susceptible', 'Ns']

# Template Sorting Order
LOC_ORDER = {"ICU": 1, "In-patient (non-ICU)": 2, "ED": 3, "Other": 4, "Total": 5}

# Helper Functions
def clean_data(df):
    """Cleans and standardizes raw columns from the master CSV."""
    if 'Bug_Name' not in df.columns:
        raise KeyError("Input CSV missing 'Bug_Name' column. Please check extractor.")

    df['Bug_Name_Raw'] = df['Bug_Name'].astype(str).str.upper().str.strip()

    def standardize_name(name):
        if not isinstance(name, str): return "OTHER"
        n = name.upper().strip()
        if n in mp.ORGANISM_MAP:
            return mp.ORGANISM_MAP[n]
        
        patterns = [
            r"EXTENDED SPECTRUM BETA[- ]?LACTAMASE PRODUCING",
            r"EXTENDED SPECTRUM BETA[- ]?LACTAMASE PRODUCER",
            r"EXTENDED SPECTRUM BETA[- ]?LACTAMASE",
            r"\(ESBL\)", r"ESBL", r"BETA[- ]?LACTAMASE",
            # Subspecies notation (e.g. "KLEBSIELLA PNEUMONIAE SS. PNEUMONIAE")
            # repeats the species epithet as the subspecies name, so stripping
            # only the abbreviation left a duplicated trailing word ("KLEBSIELLA
            # PNEUMONIAE PNEUMONIAE") that then failed to match REPORT_ORGANISMS
            # / ENTERO_FAMILY etc. -- strip the whole "SS./SUBSP. <word>" clause.
            # These consume-the-next-word variants must run before the bare
            # SUBSPECIES/SUBSP./SS. patterns below (fallback if nothing follows).
            r"\bSUBSPECIES\s+\w+", r"\bSUBSP\.?\s+\w+", r"\bSS\.?\s+\w+",
            r"SUBSPECIES", r"SUBSP\.", r"SS\.",
            # Some labs report the resistance phenotype baked into the organism
            # name itself (e.g. "VANCOMYCIN RESISTANT ENTEROCOCCUS FAECALIS").
            # Strip these so Bug_Name_Clean still matches REPORT_ORGANISMS /
            # VRE_TARGETS / etc. on the plain species name -- flag_and_expand_
            # phenotypes() re-detects the phenotype separately from Bug_Name_Raw,
            # so nothing is lost by normalizing it out here.
            r"VANCOMYCIN[- ]?RESISTANT", r"\bVRE\b",
            r"METHICILLIN[- ]?RESISTANT", r"\bMRSA\b",
            r"CARBAPENEM[- ]?RESISTANT", r"\bCRE\b", r"\bCRPA\b",
        ]
        for pat in patterns: n = re.sub(pat, "", n)
        n = re.sub(r"[():.]", "", n)
        return re.sub(r"\s+", " ", n).strip()
    
    df['Bug_Name_Clean'] = df['Bug_Name'].apply(standardize_name)
    df['Drug_Name'] = df['Drug_Name'].astype(str).str.upper().str.strip()
    
    # Fill Missing Location/ZipCode for Safety
    if 'Location' not in df.columns: df['Location'] = "Other"
    if 'ZipCode' not in df.columns: df['ZipCode'] = "Unknown"
    df['Location'] = df['Location'].fillna("Other")
    df['ZipCode'] = df['ZipCode'].fillna("Unknown")

    df['Source_Clean'] = df['Source'].fillna("Unknown").astype(str).apply(lambda x: x.split(' ')[0].strip().title())

    def get_cat(name):
        if any(x in name for x in mp.GRAM_POS): return "Gram Positive"
        if any(x in name for x in mp.GRAM_NEG): return "Gram Negative"
        if any(x in name for x in mp.FUNGUS): return "Fungus"
        return "Other"
    df['Category'] = df['Bug_Name_Clean'].apply(get_cat)
    df['Interpretation'] = df['Interpretation'].fillna('Unknown').astype(str).str.title()
    return df

def flag_and_expand_phenotypes(df):
    """Detects resistance phenotypes (ESBL, CRE, MRSA, VRE, CRPA) and expands rows accordingly."""
    df['Isolate_ID'] = df['PatientID'].astype(str) + "_" + df['Timestamp'] + "_" + df['Bug_Name_Clean']
    
    # 1. Target Populations
    mask_entero = df['Bug_Name_Clean'].isin(mp.ENTERO_FAMILY)
    ids_entero = set(df.loc[mask_entero, 'Isolate_ID'].unique())
    
    mask_pa = (df['Bug_Name_Clean'] == "PSEUDOMONAS AERUGINOSA")
    ids_pa = set(df.loc[mask_pa, 'Isolate_ID'].unique())

    # 2. Positive Flags
    mask_esbl = (
        (df['Bug_Name_Raw'].str.contains("ESBL|EXTENDED SPECTRUM", na=False)) |
        ((df['Drug_Name'] == 'CEFTRIAXONE') & (df['Interpretation'].isin(R_SET)))
    ) & mask_entero
    ids_esbl = set(df.loc[mask_esbl, 'Isolate_ID'].unique())

    mask_cre = (
        (df['Bug_Name_Raw'].str.contains("CRE|CARBAPENEM RESISTANT", na=False)) |
        (mask_entero & df['Drug_Name'].isin(mp.CARBAPENEMS) & df['Interpretation'].isin(R_SET))
    )
    ids_cre = set(df.loc[mask_cre, 'Isolate_ID'].unique())

    mask_crpa = (mask_pa & df['Drug_Name'].isin(mp.PA_CARBAPENEMS) & df['Interpretation'].isin(R_SET))
    ids_crpa = set(df.loc[mask_crpa, 'Isolate_ID'].unique())

    mask_vre = (
        (df['Bug_Name_Raw'].str.contains("VRE|VANCOMYCIN RESISTANT", na=False)) |
        (df['Bug_Name_Clean'].isin(mp.VRE_TARGETS) & (df['Drug_Name'] == 'VANCOMYCIN') & df['Interpretation'].isin(R_SET))
    )
    ids_vre = set(df.loc[mask_vre, 'Isolate_ID'].unique())

    mask_mrsa = (
        (df['Bug_Name_Raw'].str.contains("MRSA|METHICILLIN RESISTANT", na=False)) |
        ((df['Bug_Name_Clean'] == "STAPHYLOCOCCUS AUREUS") & df['Drug_Name'].isin(mp.MRSA_DRUGS) & df['Interpretation'].isin(R_SET))
    )
    ids_mrsa = set(df.loc[mask_mrsa, 'Isolate_ID'].unique())

    # 3. Negative Flags
    ids_non_esbl = ids_entero - ids_esbl
    ids_non_cre = ids_entero - ids_cre
    ids_non_crpa = ids_pa - ids_crpa

    dfs_to_concat = [df]
    def append_subset(ids, suffix, replace_name=None):
        if len(ids) > 0:
            subset = df[df['Isolate_ID'].isin(list(ids))].copy()
            if replace_name:
                subset['Bug_Name_Clean'] = replace_name
            else:
                subset['Bug_Name_Clean'] = subset['Bug_Name_Clean'] + f" ({suffix})"
            dfs_to_concat.append(subset)

    append_subset(ids_esbl, "ESBL")
    append_subset(ids_cre, "CRE")
    append_subset(ids_crpa, "CR")
    append_subset(ids_vre, "VRE")
    append_subset(ids_mrsa, "", replace_name="STAPHYLOCOCCUS AUREUS (MRSA)")
    
    append_subset(ids_non_esbl, "non-ESBL/AmpC")
    append_subset(ids_non_cre, "non-CRE")
    append_subset(ids_non_crpa, "non-CR")

    return pd.concat(dfs_to_concat, ignore_index=True)

# Statistics & Report Generation

def calculate_stats(df_subset, group_cols):
    if df_subset.empty: return None

    # 1. Deduplication (Use Group Columns)
    # We construct a deduplication key using ALL grouping columns (e.g., Zip+Bug+Location)
    grouping_key_cols = ['PatientID'] + group_cols
    df_subset = df_subset.copy() # Safe copy
    df_subset['Dedup_Key'] = df_subset[grouping_key_cols].astype(str).agg('_'.join, axis=1)
    
    # Sort and keep first isolate (earliest Timestamp) per Dedup_Key
    df_subset = df_subset.sort_values(['PatientID', 'Timestamp'])
    first_ts = df_subset.groupby('Dedup_Key')['Timestamp'].transform('min')
    df_final = df_subset[df_subset['Timestamp'] == first_ts].copy()

    # 2. Isolate Key (Dedup Key + Timestamp)
    df_final['Isolate_Key'] = df_final['Dedup_Key'] + "_" + df_final['Timestamp']
    df_final = df_final.drop_duplicates(subset=['Isolate_Key', 'Drug_Name'], keep='first')

    # 3. Counts
    isolate_counts = df_final.groupby(group_cols)['Isolate_Key'].nunique().reset_index(name='Isolates (n)')
    
    # 4. Aggregation
    df_final['is_S'] = df_final['Interpretation'].isin(S_SET).astype(int)
    df_final['is_I'] = df_final['Interpretation'].isin(I_SET).astype(int)
    df_final['is_R'] = df_final['Interpretation'].isin(R_SET).astype(int)

    stats = df_final.groupby(group_cols + ['Drug_Name']).agg(
        Tested_val=('Interpretation', 'count'),
        Susceptible_n=('is_S', 'sum'),
        Intermediate_n=('is_I', 'sum'),
        Resistant_n=('is_R', 'sum')
    ).reset_index()

    stats['S'] = (stats['Susceptible_n'] / stats['Tested_val'] * 100).fillna(0).round(0).astype(int)
    stats['I'] = (stats['Intermediate_n'] / stats['Tested_val'] * 100).fillna(0).round(0).astype(int)
    stats['R'] = (stats['Resistant_n'] / stats['Tested_val'] * 100).fillna(0).round(0).astype(int)

    # 5. Pivot - include Tested_val per drug alongside S, I, R
    wide = stats.pivot(index=group_cols, columns='Drug_Name', values=['Tested_val', 'S', 'I', 'R'])
    all_drugs = sorted(stats['Drug_Name'].unique())

    order_SIR = []
    for drug in all_drugs:
        order_SIR.append(('Tested_val', drug))
        order_SIR.append(('S', drug))
        order_SIR.append(('I', drug))
        order_SIR.append(('R', drug))

    wide = wide[order_SIR]

    for col in wide.columns:
        wide[col] = wide[col].apply(lambda x: f"{int(round(x))}" if pd.notnull(x) else "")

    # Column name
    def col_name(metric, drug):
        if metric == 'Tested_val':
            return f"{drug} (Tested (n))"
        return f"{drug} ({metric})"

    wide.columns = [col_name(metric, drug) for metric, drug in wide.columns]
    wide = wide.reset_index()

    # Final merge (Tested (n) per drug replaces the single tested_counts column)
    final = pd.merge(isolate_counts, wide, on=group_cols, how='left')

    if 'Bug_Name_Clean' in final.columns:
        final.rename(columns={'Bug_Name_Clean': 'Bug_Name'}, inplace=True)

    return final

def analyze_and_expand_location(df, primary_group_cols, output_filename):
    """
    Splits data into Locations (ICU, ED, etc) and a Total row, then merges.
    """
    if df.empty: return

    # 1. Stats by Location
    stats_loc = calculate_stats(df, primary_group_cols + ['Location'])
    
    # 2. Stats for Total (Ignore Location)
    stats_total = calculate_stats(df, primary_group_cols)
    if stats_total is not None:
        stats_total['Location'] = 'Total'

    # 3. Combine
    combined = pd.concat([stats_loc, stats_total], ignore_index=True)
    if combined.empty: return

    # 4. Sort (ICU -> In-patient -> ED -> Total)
    combined['Loc_Rank'] = combined['Location'].map(LOC_ORDER).fillna(99)
    
    # Rename 'Bug_Name_Clean' to 'Bug_Name' in primary_group_cols if needed for sorting
    sort_keys = [col if col != 'Bug_Name_Clean' else 'Bug_Name' for col in primary_group_cols]
    sort_keys.append('Loc_Rank')
    
    combined = combined.sort_values(sort_keys)
    combined = combined.drop(columns=['Loc_Rank'])

    save_path = os.path.join(OUTPUT_DIR, output_filename)
    combined.to_csv(save_path, index=False)
    print(f"[INFO] Created: {output_filename}")

def main():
    if not os.path.exists(INPUT_FILE):
        print("[ERROR] Input CSV not found. Please run extractor.py first.")
        return

    print("[INFO] Processor Started...")
    df = pd.read_csv(INPUT_FILE)

    # 0. Exclude outpatient cultures (no ED/inpatient encounter location match)
    df['Location'] = df['Location'].replace("Outpatient", "Other")
    culture_loc = (df.groupby(['PatientID', 'Timestamp'])['Location']
                     .agg(lambda x: x.mode().iat[0]))
    df['Location'] = df.set_index(['PatientID', 'Timestamp']).index.map(culture_loc).values
    df = df[df['Location'] != 'Other']
    print(f"[INFO] Excluding outpatient (Other) cultures: {len(df)} rows")

    # 1. Clean Data (Verified Logic)
    df = clean_data(df)

    # 2. Whitelist Filter
    if mp.REPORT_ORGANISMS:
        df = df[df['Bug_Name_Clean'].isin(mp.REPORT_ORGANISMS)]

    # 3. Expand Phenotypes (Verified Logic)
    df_expanded = flag_and_expand_phenotypes(df)
    
    sources = ["Total"] + list(df_expanded['Source_Clean'].unique())
    categories = ["Gram Positive", "Gram Negative", "Fungus"]
    
    for cat in categories:
        cat_prefix = "GN" if cat == "Gram Negative" else "GP" if cat == "Gram Positive" else "Candida"
        df_cat = df_expanded[df_expanded['Category'] == cat].copy()
        
        if df_cat.empty: continue

        # --- Report 1: Standard (Source Breakdown) ---
        for src in sources:
            if src == "Unknown": continue
            
            subset = df_cat.copy() if src == "Total" else df_cat[df_cat['Source_Clean'] == src].copy()
            if subset.empty: continue

            # Group by [Bug], then inside logic splits by [Location]
            analyze_and_expand_location(
                subset, 
                ['Bug_Name_Clean'], 
                f"{cat_prefix}_{src}.csv"
            )

        # --- Report 2: ZIP Code Breakdown ---
        # Group by [Zip, Bug], then inside logic splits by [Location]
        zip_subset = df_cat[df_cat['ZipCode'] != 'Unknown'].copy()
        if not zip_subset.empty:
            analyze_and_expand_location(
                zip_subset, 
                ['ZipCode', 'Bug_Name_Clean'], 
                f"{cat_prefix}_By ZIP_Code.csv"
            )

    print(f"[INFO] Processing Complete. Files saved to: {OUTPUT_DIR}")

if __name__ == "__main__":
    main()