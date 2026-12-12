import pandas as pd
import os
import re
from datetime import datetime, date
from dateutil import parser
from dotenv import load_dotenv
import mappings as mp

load_dotenv()

# Configuration
BASE_PATH = os.path.expanduser(os.getenv("BASE_PATH", ""))
OUTPUT_FILE = os.path.join(BASE_PATH, os.getenv("MASTER_CSV", ""))

LOCATION_MAP = {}


# ---------------------------------------------------------------------------
# Location mapping
# ---------------------------------------------------------------------------

def load_location_mapping():
    global LOCATION_MAP

    file_path = os.path.join(BASE_PATH, os.getenv("LOCATION_MAPPING_CSV", ""))
    df = pd.read_csv(file_path, sep='\t')
    df['Raw_Unit_Name'] = df['Raw_Unit_Name'].str.strip().str.upper()
    df['Category'] = df['Category'].str.strip()

    LOCATION_MAP = dict(zip(df['Raw_Unit_Name'], df['Category']))

# ---------------------------------------------------------------------------
# FHIR code helpers
# ---------------------------------------------------------------------------

def get_snomed_code(code_entry):
    codings = code_entry.get("coding", [])
    for c in codings:
        if "snomed" in c.get("system", "").lower():
            return c.get("code")
    return codings[0].get("code") if codings else None

def get_loinc_code(code_entry):
    codings = code_entry.get("coding", [])
    for c in codings:
        if "loinc" in c.get("system", "").lower():
            return c.get("code")
    return codings[0].get("code") if codings else None

def get_source_from_based_on(entry):
    based_on_list = entry.get("basedOn", [])
    for item in based_on_list:
        if "display" in item:
            return item["display"]
    return None

def get_zip_code(patient_resource):
    if not patient_resource:
        return "Unknown"
    for addr in patient_resource.get('address', []):
        if 'postalCode' in addr:
            return addr['postalCode']
    return "Unknown"

def _match_location_period(encounters, time_str):
    """Try to match a timestamp against encounter location periods. Returns loc_name or None."""
    try:
        obs_dt = parser.parse(time_str).replace(tzinfo=None)
        for enc in encounters:
            for loc_entry in enc.get('location', []):
                period = loc_entry.get('period', {})
                start_str = period.get('start')
                end_str = period.get('end')
                loc_ref = loc_entry.get('location', {})
                loc_name = loc_ref.get('display', loc_ref.get('reference', ''))
                if start_str:
                    start_dt = parser.parse(start_str).replace(tzinfo=None)
                    end_dt = parser.parse(end_str).replace(tzinfo=None) if end_str else datetime.max
                    if start_dt <= obs_dt <= end_dt:
                        return loc_name
    except Exception:
        pass
    return None


def determine_location(encounter_resource, obs_time_str, effective_dt=None, issued_dt=None):
    if not encounter_resource:
        return "Other"
    try:
        encounters = encounter_resource if isinstance(encounter_resource, list) else [encounter_resource]

        # 1. Try each timestamp in order: collectedDateTime → effectiveDateTime → issued
        target_name = ""
        found = False

        for time_str in filter(None, [obs_time_str, effective_dt, issued_dt]):
            result = _match_location_period(encounters, time_str)
            if result:
                target_name = result
                found = True
                break

        # 2. Fallback to Encounter Class (try all encounters)
        if not found:
            for enc in encounters:
                code = enc.get('class', {}).get('code', '')
                if code:
                    target_name = code
                    break

        # 3. Map to Categories
        name_upper = str(target_name).upper()

        # Exact match
        if name_upper in LOCATION_MAP:
            return LOCATION_MAP[name_upper]

        # Contains match (check if any LOCATION_MAP key is contained in the name)
        for key, category in LOCATION_MAP.items():
            if key in name_upper:
                return category

        # Keyword fallback -- word-boundary matching only. Short keywords like
        # "ED" or "IMP" match as substrings inside ordinary words (e.g.
        # "PROCEDURES" contains "ED"), which was silently misclassifying
        # unrelated units (like radiation oncology procedure areas) as ED.
        def _kw_match(name, keywords):
            return any(re.search(rf"\b{re.escape(kw)}\b", name) for kw in keywords)

        if _kw_match(name_upper, ["ICU", "INTENSIVE"]):
            return "ICU"
        elif _kw_match(name_upper, ["ED", "EMERGENCY"]):
            return "ED"
        elif _kw_match(name_upper, ["WARD", "INPATIENT", "IMP", "PERIOP", "EAST", "WEST", "NORTH", "SOUTH"]):
            return "In-patient (non-ICU)"
        elif _kw_match(name_upper, ["AMB", "OUTPATIENT"]):
            return "Other"
        else:
            return "Other"
    except Exception:
        return "Other"

# ---------------------------------------------------------------------------
# ICD-10 extraction helpers
# ---------------------------------------------------------------------------

def _normalize_icd10(code: str) -> str:
    """Remove dots and uppercase: 'N39.0' → 'N390'"""
    return code.replace(".", "").upper().strip()

def _extract_icd10_from_codings(codings: list) -> list:
    """Extract normalized ICD-10 codes from a FHIR coding array."""
    codes = []
    for c in codings:
        system = c.get("system", "").lower()
        if "icd-10" in system or "icd10" in system:
            code = c.get("code", "")
            if code:
                codes.append(_normalize_icd10(code))
    return codes

def _any_prefix_match(codes: list, prefixes: tuple) -> bool:
    return any(code.startswith(p) for code in codes for p in prefixes)

# ---------------------------------------------------------------------------
# Demographics / Syndromes / Comorbidities
# ---------------------------------------------------------------------------

_RACE_KEYWORD_MAP = [
    ("WHITE", "White"),
    ("BLACK OR AFRICAN AMERICAN", "Black or African American"),
    ("AFRICAN AMERICAN", "Black or African American"),
    ("ASIAN", "Asian"),
    ("NATIVE HAWAIIAN OR OTHER PACIFIC ISLANDER", "Native Hawaiian or Other Pacific Islander"),
    ("NATIVE HAWAIIAN", "Native Hawaiian or Other Pacific Islander"),
    ("PACIFIC ISLANDER", "Native Hawaiian or Other Pacific Islander"),
    ("AMERICAN INDIAN OR ALASKA NATIVE", "American Indian or Alaska Native"),
    ("AMERICAN INDIAN", "American Indian or Alaska Native"),
    ("ALASKA NATIVE", "American Indian or Alaska Native"),
    ("OTHER RACE", "Other Race"),
    ("OTHER", "Other Race"),
]


def _normalize_race_text(text):
    if not text:
        return "Unknown/Not reported"
    t = text.strip().upper()
    if t in ("UNKNOWN", "UNKNOWN/NOT REPORTED", "NOT REPORTED", "ASKED BUT UNKNOWN", ""):
        return "Unknown/Not reported"
    for keyword, category in _RACE_KEYWORD_MAP:
        if keyword in t:
            return category
    return "Other Race"


def _extract_race(patient_res):
    for ext in patient_res.get("extension", []):
        if "us-core-race" not in ext.get("url", ""):
            continue
        categories = []
        for sub in ext.get("extension", []):
            if sub.get("url") == "ombCategory":
                display = sub.get("valueCoding", {}).get("display", "")
                cat = _normalize_race_text(display)
                if cat != "Unknown/Not reported":
                    categories.append(cat)
        unique = list(dict.fromkeys(categories))
        if len(unique) > 1:
            return "Two or More Races"
        if len(unique) == 1:
            return unique[0]
        for sub in ext.get("extension", []):
            if sub.get("url") == "text":
                raw = sub.get("valueString", "")
                parts = [p.strip() for p in raw.split(",") if p.strip()]
                if len(parts) > 1:
                    return "Two or More Races"
                return _normalize_race_text(raw)
    return "Unknown/Not reported"


def _extract_ethnicity(patient_res):
    for ext in patient_res.get("extension", []):
        if "us-core-ethnicity" not in ext.get("url", ""):
            continue
        for sub in ext.get("extension", []):
            if sub.get("url") == "ombCategory":
                display = sub.get("valueCoding", {}).get("display", "").upper()
                if "NOT HISPANIC" in display or "NON-HISPANIC" in display:
                    return "Not Hispanic or Latino"
                if "HISPANIC" in display:
                    return "Hispanic or Latino"
        for sub in ext.get("extension", []):
            if sub.get("url") == "text":
                raw = sub.get("valueString", "").upper()
                if "NOT HISPANIC" in raw or "NON-HISPANIC" in raw:
                    return "Not Hispanic or Latino"
                if "HISPANIC" in raw:
                    return "Hispanic or Latino"
    return "Unknown/Not reported"


def extract_demographics(patient_res, encounter_res) -> dict:
    """Extract age, gender, race, and ethnicity. Called once per patient."""
    result = {"age": None, "male": None, "race": "Unknown/Not reported", "ethnicity": "Unknown/Not reported"}
    if not patient_res:
        return result

    # Gender
    gender = patient_res.get("gender", "").lower()
    result["male"] = 1 if gender == "male" else (0 if gender == "female" else None)

    # Age: birthDate vs encounter start date
    birth_raw = patient_res.get("birthDate")
    if birth_raw:
        try:
            birth_date = parser.parse(str(birth_raw)).date()
            enc = encounter_res[0] if isinstance(encounter_res, list) else encounter_res
            ref_date = None
            if enc:
                start_str = enc.get("period", {}).get("start")
                if start_str:
                    ref_date = parser.parse(start_str).date()
            ref_date = ref_date or date.today()

            years = ref_date.year - birth_date.year
            if (ref_date.month, ref_date.day) < (birth_date.month, birth_date.day):
                years -= 1
            result["age"] = years
        except Exception:
            pass

    # Race and Ethnicity
    result["race"] = _extract_race(patient_res)
    result["ethnicity"] = _extract_ethnicity(patient_res)

    return result


def extract_syndromes(encounter_res, fhir_json) -> dict:
    """
    Extract syndrome flags from encounter diagnosis ICD-10 codes.
    Mirrors old script's ICD-10 based approach (vs. specimen source heuristic).
    """
    result = {k: 0 for k in mp.SYNDROME_ICD10_PREFIXES}

    codes = []

    # encounter.diagnosis[].condition.coding[]
    enc = encounter_res[0] if isinstance(encounter_res, list) else encounter_res
    if enc:
        for dx in enc.get("diagnosis", []):
            codings = dx.get("condition", {}).get("coding", [])
            codes.extend(_extract_icd10_from_codings(codings))

    # condition.encounter-diagnosis (custom FHIR aggregation)
    for cond in fhir_json.get("condition", {}).get("encounter-diagnosis", []):
        codings = cond.get("code", {}).get("coding", [])
        codes.extend(_extract_icd10_from_codings(codings))

    for syndrome, prefixes in mp.SYNDROME_ICD10_PREFIXES.items():
        if _any_prefix_match(codes, prefixes):
            result[syndrome] = 1

    return result


def extract_comorbidities(fhir_json) -> dict:
    """
    Extract comorbidity flags from active problem-list ICD-10 codes.
    Skips resolved/inactive/remission conditions.
    """
    result = {k: 0 for k in mp.COMORBIDITY_ICD10_PREFIXES}

    codes = []
    for cond in fhir_json.get("condition", {}).get("problem-list-item", []):
        # Skip inactive conditions
        status_codings = cond.get("clinicalStatus", {}).get("coding", [])
        if any(c.get("code", "").lower() in ("inactive", "resolved", "remission")
               for c in status_codings):
            continue
        codings = cond.get("code", {}).get("coding", [])
        codes.extend(_extract_icd10_from_codings(codings))

    for comorbidity, prefixes in mp.COMORBIDITY_ICD10_PREFIXES.items():
        if _any_prefix_match(codes, prefixes):
            result[comorbidity] = 1

    return result

# ---------------------------------------------------------------------------
# Main parse function
# ---------------------------------------------------------------------------

def parse_microbiology(fhir_json, filename):
    rows = []
    patient_id = os.path.splitext(os.path.basename(filename))[0]

    observations = fhir_json.get("observation", {}).get("micro", [])
    patient_res  = fhir_json.get("patient")
    encounter_res = fhir_json.get("encounter")

    zip_code = get_zip_code(patient_res)

    # Extract once per patient (same values for all rows of this patient)
    demographics = extract_demographics(patient_res, encounter_res)
    syndromes    = extract_syndromes(encounter_res, fhir_json)
    comorbids    = extract_comorbidities(fhir_json)

    for report in observations:
        if "hasMember" not in report:
            continue

        # Extract collectedDateTime at report level (shared by all susceptibility results)
        collected_dt = (report.get("specimen", {})
                              .get("_entry", {})
                              .get("collection", {})
                              .get("collectedDateTime"))

        for bug_ref in report["hasMember"]:
            bug_entry = bug_ref.get("_entry", {})
            bug_code_obj = bug_entry.get("code", {})
            bug_name = bug_code_obj.get("text")
            bug_snomed = get_snomed_code(bug_code_obj)
            source_name = get_source_from_based_on(bug_entry)

            if not bug_name or "hasMember" not in bug_entry:
                continue

            # Flatten Method/Drug hierarchy
            items_to_check = []
            for member_ref in bug_entry["hasMember"]:
                member_entry = member_ref.get("_entry", {})
                if "Method" in member_ref.get("display", ""):
                    if "hasMember" in member_entry:
                        items_to_check.extend(member_entry["hasMember"])
                else:
                    items_to_check.append(member_ref)

            for suscep_ref in items_to_check:
                suscep_entry = suscep_ref.get("_entry", {})
                drug_code_obj = suscep_entry.get("code", {})
                drug_name = drug_code_obj.get("text")
                drug_loinc = get_loinc_code(drug_code_obj)

                if not source_name:
                    source_name = get_source_from_based_on(suscep_entry)

                # Interpretation (S/I/R)
                interpretation = "Unknown"
                if "interpretation" in suscep_entry:
                    raw = suscep_entry["interpretation"]
                    if isinstance(raw, list) and raw:
                        interpretation = raw[0].get("text", "Unknown")
                    elif isinstance(raw, dict):
                        interpretation = raw.get("text", "Unknown")

                if interpretation == "Unknown":
                    continue

                # MIC Value
                mic_value = suscep_entry.get("valueString")
                if not mic_value and "valueQuantity" in suscep_entry:
                    qty = suscep_entry["valueQuantity"]
                    mic_value = f"{qty.get('value')} {qty.get('unit', '')}"

                timestamp = suscep_entry.get("effectiveDateTime", datetime.now().isoformat())
                issued = suscep_entry.get("issued")

                if timestamp < "2026-01-01":
                    continue

                # Try collectedDateTime → effectiveDateTime → issued for location matching
                location = determine_location(encounter_res, collected_dt, timestamp, issued)

                if bug_name and drug_name:
                    rows.append({
                        "PatientID":     patient_id,
                        "ZipCode":       zip_code,
                        "Location":      location,
                        "Timestamp":     timestamp,
                        "Source":        source_name,
                        "Bug_Name":      bug_name,
                        "Bug_Code":      bug_snomed,
                        "Drug_Name":     drug_name,
                        "Drug_Code":     drug_loinc,
                        "Result_Value":  mic_value,
                        "Interpretation": interpretation,
                        **demographics,
                        **syndromes,
                        **comorbids,
                    })
    return rows
