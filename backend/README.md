# Antibiogram FHIR Pipeline

Receives microbiology FHIR JSON from AWS (S3/SQS) and generates an antibiogram Excel report.

## Data Flow

```
AWS S3 / SQS
    ↓
extractor.py  →  <MASTER_CSV>
    ↓
processor.py  →  <CSV_OUTPUT_DIR>/*.csv
    ↓
formatting.py →  <OUTPUT_EXCEL>
```

## Files

| File | Role |
|---|---|
| `main.py` | Entry point: S3 batch load on startup, then SQS listening |
| `extractor.py` | Parses FHIR JSON → appends rows to master CSV |
| `processor.py` | Cleans data, expands resistance phenotypes, calculates S/I/R stats |
| `formatting.py` | Converts stats CSVs → styled Excel |
| `mappings.py` | Organism lists, drug classes, report whitelist |
| `main_monthly.py` | Monthly %S heatmap (organism × drug) from master CSV |
| `main_map.py` | MRSA / VRE / CRE / CRPA resistance % map by ZIP code, from the Excel report |

## Setup

```bash
pip install pandas boto3 openpyxl python-dateutil python-dotenv
pip install numpy matplotlib geopandas   # only for main_monthly.py / main_map.py

cp .env.example .env   # fill in values
python main.py
```

| Variable | Description |
|---|---|
| `BASE_PATH` | Base directory for all files below |
| `AWS_REGION`, `SQS_QUEUE_URL` | SQS settings |
| `TARGET_BUCKET_NAME`, `TARGET_PREFIX` | S3 bucket and prefix |
| `LOCATION_MAPPING_CSV` | Unit mapping file (tab-separated: `Raw_Unit_Name`, `Category` = `ICU` / `In-patient (non-ICU)` / `ED` / `Other`) |
| `MASTER_CSV` | Master dataset |
| `CSV_OUTPUT_DIR` | Stats CSV directory |
| `OUTPUT_EXCEL` | Excel report |

## Key Concepts

### Data Scope
- Only results dated **2026-01-01** or later.
- Outpatient cultures: excluded in the Excel report (`processor.py`), so rows are `ICU → In-patient (non-ICU) → ED → Total`. Included in `main_monthly.py` by default (`EXCLUDE_OUTPATIENT = False`), matching the hospital antibiogram.
- Only organisms in `REPORT_ORGANISMS` are reported (empty = all).

### S/I/R
- **S**: Susceptible, Susceptible-Dose Dependent
- **I**: Intermediate
- **R**: Resistant, Non-Susceptible

### Resistance Phenotypes
Detected from the lab organism name or from results:

| Phenotype | Organisms | Criteria |
|---|---|---|
| ESBL | `ENTERO_FAMILY` | Name has ESBL, or Ceftriaxone = R |
| CRE | `ENTERO_FAMILY` | Name has CRE, or any `CARBAPENEMS` = R |
| CR | *P. aeruginosa* | Any `PA_CARBAPENEMS` = R |
| VRE | `VRE_TARGETS` | Name has VRE, or Vancomycin = R |
| MRSA | *S. aureus* | Name has MRSA, or Oxacillin/Cefoxitin = R |

A flagged isolate is counted in both the base organism row and the phenotype row (e.g. `ESCHERICHIA COLI (ESBL)`). `non-ESBL/AmpC`, `non-CRE` and `non-CR` rows are also generated.

### Isolate Counting
Only the **first isolate** (earliest `Timestamp`) per patient + organism + location is counted. `Total` is deduplicated separately across all locations. `main_monthly.py` applies the same rule within each month.

## Output

Excel tabs (`TAB_CONFIG` in `formatting.py`):

| Category | Tabs |
|---|---|
| GN / GP | `Total`, `By Source_Urine`, `By Source_Blood`, `By ZIP_Code` |
| Candida | `Total`, `By_Source_Blood`, `By_Source_Sterile_Sites`, `By_ZIP_Code` |

Each row: `Isolates (n)`, then per drug `Tested (n)`, `S`, `I`, `R` (%). The ZIP column holds the patient's ZIP code.

## Customization

- **Add an organism**: add to `GRAM_POS` / `GRAM_NEG` / `FUNGUS`, phenotype lists if needed, and `REPORT_ORGANISMS` (uppercase).
- **Add an Excel tab**: add `"<Tab name>": ["<Source keyword>"]` to `TAB_CONFIG`. The keyword matches the first word of the specimen source (Title case).
