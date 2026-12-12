# mappings.py

# 1. Organism name overrides (currently unused - raw names are used as-is)
ORGANISM_MAP = {}

# 2. Antibiotic name overrides (currently unused - raw names are used as-is)
ANTIBIOTIC_RENAMES = {}

# 3. Resistance phenotype definitions (all uppercase)
ENTERO_FAMILY = [
    "ESCHERICHIA COLI", "KLEBSIELLA PNEUMONIAE", "KLEBSIELLA OXYTOCA", "KLEBSIELLA AEROGENES",
    "ENTEROBACTER CLOACAE", "ENTEROBACTER HORMAECHEI", "ENTEROBACTER ASBURIAE",
    "CITROBACTER FREUNDII", "CITROBACTER KOSERI", "PROTEUS MIRABILIS", "PROTEUS VULGARIS",
    "SERRATIA MARCESCENS", "MORGANELLA MORGANII", "PROVIDENCIA STUARTII", "PROVIDENCIA RETTGERI"
]

VRE_TARGETS = ["ENTEROCOCCUS FAECALIS", "ENTEROCOCCUS FAECIUM"]

MRSA_DRUGS = ["OXACILLIN", "CEFOXITIN"]
CARBAPENEMS = ["MEROPENEM", "ERTAPENEM", "IMIPENEM", "DORIPENEM"]
PA_CARBAPENEMS = ["MEROPENEM", "IMIPENEM", "DORIPENEM"]

# 4. Organism category definitions
GRAM_POS = [
    "STAPHYLOCOCCUS", "STREPTOCOCCUS", "ENTEROCOCCUS", "LISTERIA",
    "CORYNEBACTERIUM", "CLOSTRIDIOIDES", "CLOSTRIDIUM", "BACILLUS"
]
GRAM_NEG = [
    "ESCHERICHIA", "PSEUDOMONAS", "KLEBSIELLA", "ENTEROBACTER", "PROTEUS",
    "SERRATIA", "ACINETOBACTER", "MORGANELLA", "CITROBACTER",
    "STENOTROPHOMONAS", "BURKHOLDERIA", "HAEMOPHILUS", "NEISSERIA",
    "SALMONELLA", "SHIGELLA", "MORAXELLA", "PROVIDENCIA", "YERSINIA"
]
FUNGUS = ["CANDIDA", "ASPERGILLUS", "CRYPTOCOCCUS"]

# 5. Comorbidity keyword groups (shared by demographic_table.py and comorbidity_antibiogram.py)
# Keys = display label, Values = case-insensitive substring keywords
COMORBIDITY_GROUPS = {
    "Hypertension": [
        "hypertension", "htn",
    ],
    "Hyperlipidemia": [
        "hyperlipidemia", "dyslipidemia", "hypercholesterol",
    ],
    "Diabetes Mellitus": [
        "diabetes",
    ],
    "Chronic Kidney Disease": [
        "chronic kidney", "kidney disease", "ckd", "renal failure", "renal insufficiency",
    ],
    "Coronary Artery Disease": [
        "coronary artery disease", "coronary heart disease", "ischemic heart disease",
    ],
    "Heart Failure": [
        "heart failure", "chf", "cardiac failure",
    ],
    "COPD": [
        "copd", "chronic obstructive pulmonary",
    ],
    "Malignancy": [
        "cancer", "carcinoma", "lymphoma", "leukemia", "malignant", "neoplasm", "tumor",
    ],
    "Immunocompromised": [
        "transplant", "hiv", "immunodeficiency", "immunosuppressed", "immunocompromised", "aids",
    ],
}

# 6. ICD-10 prefix maps for syndrome and comorbidity detection
# Used by extractor.py to flag each isolate row
SYNDROME_ICD10_PREFIXES = {
    "UTI":        ("N30", "N390"),
    "bacteremia": ("R7881",),
    "sepsis":     ("A40", "A41", "R6520", "R6521", "A021", "A207"),
    "pneumonia":  ("J12", "J13", "J14", "J15", "J16", "J17", "J18"),
    "SSTI":       ("L00", "L01", "L02", "L03", "L04", "L08"),
}

COMORBIDITY_ICD10_PREFIXES = {
    "diabetes":          ("E10", "E11", "E12", "E13", "E14"),
    "hiv":               ("B20", "B21", "B22", "B23", "B24", "Z21"),
    "cancer":            ("C",),
    "ckd":               ("N18",),
    "heart_failure":     ("I50",),
    "neutropenia":       ("D70",),
    "malignancy":        ("C", "D0", "D37", "D38", "D39", "D40", "D41", "D42", "D43", "D44", "D45", "D46", "D47", "D48"),
    "immunocompromised": ("B20", "B21", "B22", "B23", "B24", "Z21", "D70", "D71", "D72", "D80", "D81", "D82", "D83", "D84", "D89", "Z940", "Z941", "Z942", "Z943", "Z944", "Z9481", "Z9482", "Z9484"),
}

# 7. Organism whitelist for the final report
# Only organisms in this list (and their phenotype variants) appear in the Excel output.
# Leave empty ([]) to include all organisms.
REPORT_ORGANISMS = [
    # Gram Negative
    "ACINETOBACTER BAUMANNII",
    "CITROBACTER FREUNDII",
    "CITROBACTER KOSERI",
    "ENTEROBACTER CLOACAE",
    "ENTEROBACTER HORMAECHEI",
    "ESCHERICHIA COLI",
    "KLEBSIELLA AEROGENES",
    "KLEBSIELLA OXYTOCA",
    "KLEBSIELLA PNEUMONIAE",
    "MORGANELLA MORGANII",
    "PROTEUS MIRABILIS",
    "PSEUDOMONAS AERUGINOSA",
    "SERRATIA MARCESCENS",

    # Gram Positive
    "STAPHYLOCOCCUS AUREUS",
    "ENTEROCOCCUS FAECALIS",
    "ENTEROCOCCUS FAECIUM",
    "STREPTOCOCCUS PNEUMONIAE",

    # Candida
    "CANDIDA ALBICANS",
    "CANDIDA GLABRATA",
    "CANDIDA TROPICALIS",
    "CANDIDA PARAPSILOSIS",
    "CANDIDA AURIS"
]
