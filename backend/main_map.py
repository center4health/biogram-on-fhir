"""
main_map.py
Generates a 2x2 choropleth map of San Diego County showing
drug resistance rates (%) per ZIP code for 4 resistance phenotypes:
MRSA, VRE, CRE, CRPA.
Reads S/I/R drug data from the Antibiogram Excel ZIP Code tabs.
"""

import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../backend"))
import mappings as mp

EXCEL_FILE = os.path.join(os.path.dirname(__file__), "../Antibiogram_from_FHIR_v5.xlsx")
ZCTA_SHAPEFILE = os.path.join(os.path.dirname(__file__), "../zcta_shapefile", "tl_2023_us_zcta520.shp")
OUTPUT_FIG = os.path.join(os.path.dirname(__file__), "map_biogram_figure.png")

ZIP_TABS = ["GN_By ZIP_Code", "GP_By ZIP_Code"]

# Minimum number of base-organism isolates required to display a ZIP's resistance rate
MIN_N = 5

# Resistance phenotype definitions
# method "label"  → Resistance % = phenotype-labeled isolates / base isolates × 100
# method "drug"   → Resistance % = sum(R col) / sum(Tested col) × 100  (used when no phenotype label exists)
PHENOTYPES = {
    "MRSA": {
        "method": "drug",
        "base_organisms": ["STAPHYLOCOCCUS AUREUS"],
        "drugs": mp.MRSA_DRUGS,                    # OXACILLIN, CEFOXITIN
        "label": "MRSA\nOxacillin/Cefoxitin Resistance Rate among S. aureus (%)",
    },
    "VRE": {
        "method": "drug",
        "base_organisms": mp.VRE_TARGETS,
        "drugs": ["VANCOMYCIN"],
        "label": "VRE\nVancomycin Resistance Rate among Enterococcus (%)",
    },
    "CRE": {
        "method": "drug",
        "base_organisms": mp.ENTERO_FAMILY,
        "drugs": mp.CARBAPENEMS,                   # MEROPENEM, ERTAPENEM, IMIPENEM, DORIPENEM
        "label": "CRE\nCarbapenem Resistance Rate among Enterobacterales (%)",
    },
    "CRPA": {
        "method": "drug",
        "base_organisms": ["PSEUDOMONAS AERUGINOSA"],
        "drugs": mp.PA_CARBAPENEMS,                # MEROPENEM, IMIPENEM, DORIPENEM
        "label": "CRPA\nCarbapenem Resistance Rate among P. aeruginosa (%)",
    },
}


def load_excel_zip_data():
    """
    Parse Excel ZIP Code tabs with multi-level headers.
    Returns a flat DataFrame with columns:
      ZipCode, Organism, Location, Isolates, {DRUG}__R, {DRUG}__Tested (n), ...
    """
    frames = []
    for tab in ZIP_TABS:
        df = pd.read_excel(EXCEL_FILE, sheet_name=tab, header=[0, 1])

        # Flatten multi-level columns
        new_cols = []
        for l0, l1 in df.columns:
            l0 = str(l0).strip()
            l1 = str(l1).strip()
            if "Unnamed" in l1:
                new_cols.append(l0)
            else:
                new_cols.append(f"{l0}__{l1}")
        df.columns = new_cols

        # Forward-fill merged cells (ZipCode and Organism span multiple rows)
        df["Facility Zip Code"] = df["Facility Zip Code"].ffill()
        df["Organism"] = df["Organism"].ffill()

        frames.append(df)

    combined = pd.concat(frames, ignore_index=True)

    # Normalize ZIP: strip ZIP+4 suffix, zero-pad to 5 digits
    combined["Facility Zip Code"] = (
        combined["Facility Zip Code"]
        .astype(str).str.strip().str.split("-").str[0].str.zfill(5)
    )

    return combined


def calc_resistance_by_zip(df, config):
    """
    Two methods:
    - "label": Resistance % = phenotype-labeled isolates / base isolates × 100
               e.g. MRSA % = SA(MRSA) isolates / SA total isolates × 100
    - "drug":  Resistance % = sum(R col) / sum(Tested col) × 100
               used for VRE since no (VRE) label exists in Excel
    """
    loc_mask = df["Location"] == "Total"
    base_df = df[df["Organism"].isin(config["base_organisms"]) & loc_mask].copy()

    if config["method"] == "label":
        pheno_df = df[
            df["Organism"].str.contains(config["phenotype_label"], regex=False, na=False) & loc_mask
        ].copy()

        base_df["Isolates"] = pd.to_numeric(base_df["Isolates (n)"], errors="coerce").fillna(0)
        pheno_df["Isolates"] = pd.to_numeric(pheno_df["Isolates (n)"], errors="coerce").fillna(0)

        base_by_zip = base_df.groupby("Facility Zip Code")["Isolates"].sum()
        pheno_by_zip = pheno_df.groupby("Facility Zip Code")["Isolates"].sum()

        combined = pd.DataFrame({"base": base_by_zip, "pheno": pheno_by_zip}).fillna(0)
        combined = combined[combined["base"] > 0]
        combined["Resistance_Pct"] = combined["pheno"] / combined["base"] * 100
        combined["N"] = combined["base"]
        combined = combined.reset_index().rename(columns={"Facility Zip Code": "ZipCode"})
        return combined[["ZipCode", "Resistance_Pct", "N"]]

    else:  # method == "drug"
        # NOTE: Excel S/I/R columns are already percentages (0-100), not counts.
        # Convert to resistant count: R_count = R_pct * Tested / 100
        drug_frames = []
        for drug in config["drugs"]:
            r_col = f"{drug}__R"
            t_col = f"{drug}__Tested (n)"
            if r_col in base_df.columns and t_col in base_df.columns:
                tmp = base_df[["Facility Zip Code", r_col, t_col]].copy()
                tmp[r_col] = pd.to_numeric(tmp[r_col], errors="coerce").fillna(0)
                tmp[t_col] = pd.to_numeric(tmp[t_col], errors="coerce").fillna(0)
                tmp["R_count"] = tmp[r_col] * tmp[t_col] / 100
                grp = tmp.groupby("Facility Zip Code")[["R_count", t_col]].sum()
                grp.columns = ["R", "T"]
                drug_frames.append(grp)

        if not drug_frames:
            return pd.DataFrame(columns=["ZipCode", "Resistance_Pct", "N"])

        summed = pd.concat(drug_frames).groupby(level=0).sum()
        summed = summed[summed["T"] > 0]
        summed["Resistance_Pct"] = summed["R"] / summed["T"] * 100

        # N = number of base-organism isolates per ZIP (sample size), not the
        # summed drug-test counts, so it's comparable across phenotypes.
        base_df["Isolates"] = pd.to_numeric(base_df["Isolates (n)"], errors="coerce").fillna(0)
        n_by_zip = base_df.groupby("Facility Zip Code")["Isolates"].sum()
        summed["N"] = n_by_zip

        combined = summed.reset_index().rename(columns={"Facility Zip Code": "ZipCode"})
        return combined[["ZipCode", "Resistance_Pct", "N"]]


def main():
    if not os.path.exists(EXCEL_FILE):
        print(f"[ERROR] Excel file not found: {EXCEL_FILE}")
        return

    if not os.path.exists(ZCTA_SHAPEFILE):
        print(f"[ERROR] Shapefile not found: {ZCTA_SHAPEFILE}")
        print("Download with:")
        print("  curl -L https://www2.census.gov/geo/tiger/TIGER2023/ZCTA520/tl_2023_us_zcta520.zip -o /tmp/zcta.zip")
        print(f"  unzip /tmp/zcta.zip -d {os.path.dirname(ZCTA_SHAPEFILE)}")
        return

    print("[INFO] Loading Excel ZIP data...")
    zip_df = load_excel_zip_data()
    print(f"[INFO] Organisms in Excel: {sorted(zip_df['Organism'].dropna().unique())[:10]} ...")

    # Load and filter shapefile to San Diego County ZIPs only
    print("[INFO] Loading shapefile...")
    gdf = gpd.read_file(ZCTA_SHAPEFILE)
    gdf = gdf.rename(columns={"ZCTA5CE20": "ZipCode"})
    SD_ZIP_PREFIXES = ("919", "920", "921", "922")
    gdf = gdf[gdf["ZipCode"].str.startswith(SD_ZIP_PREFIXES)].copy()
    print(f"[INFO] San Diego ZIPs in shapefile: {len(gdf)}")

    # --- Plot: 2x2 choropleth ---
    fig, axes = plt.subplots(2, 2, figsize=(20, 16))
    axes = axes.flatten()

    cmap = "YlOrRd"  # yellow (low resistance) → red (high resistance)

    for ax, (phenotype, config) in zip(axes, PHENOTYPES.items()):
        zip_stats = calc_resistance_by_zip(zip_df, config)
        print(f"[INFO] {phenotype}: {len(zip_stats)} ZIPs with data")

        merged = gdf.merge(zip_stats, on="ZipCode", how="left")

        # Treat ZIPs with too few samples as "No data" (insufficient sample size)
        low_n = merged["N"] < MIN_N
        merged.loc[low_n, "Resistance_Pct"] = pd.NA

        vmax = merged["Resistance_Pct"].max()
        if pd.isna(vmax) or vmax == 0:
            vmax = 1

        merged.plot(
            column="Resistance_Pct",
            ax=ax,
            cmap=cmap,
            vmin=0,
            vmax=vmax,
            legend=True,
            legend_kwds={"label": "Resistance (%)", "shrink": 0.7, "orientation": "vertical"},
            missing_kwds={"color": "lightgrey", "label": f"No data / N < {MIN_N}"},
            edgecolor="white",
            linewidth=0.3,
        )

        # Annotate displayed (non-grey) ZIPs with their sample size (N)
        for _, row in merged.iterrows():
            if pd.isna(row["Resistance_Pct"]) or row["geometry"] is None:
                continue
            point = row["geometry"].representative_point()
            ax.annotate(
                f"n={int(row['N'])}",
                xy=(point.x, point.y),
                ha="center", va="center",
                fontsize=5,
                color="black",
                bbox=dict(boxstyle="round,pad=0.1", facecolor="white", edgecolor="none", alpha=0.6),
            )

        # Set colorbar label fontsize
        ax.get_figure().axes[-1].yaxis.label.set_fontsize(20)
        ax.get_figure().axes[-1].tick_params(labelsize=18)

        ax.set_title(config["label"], fontsize=14, fontweight="bold", style="italic")
        ax.set_axis_off()

    fig.suptitle(
        "San Diego County — Drug Resistance Rate by ZIP Code",
        fontsize=30,
        fontweight="bold",
    )
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    plt.savefig(OUTPUT_FIG, dpi=1200, bbox_inches="tight")
    print(f"[INFO] Figure saved: {OUTPUT_FIG}")


if __name__ == "__main__":
    main()
