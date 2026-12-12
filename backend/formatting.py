import pandas as pd
import re
import os
import logging
import mappings as mp
from pathlib import Path
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from dotenv import load_dotenv

load_dotenv()

# Configuration
BASE_PATH = os.path.expanduser(os.getenv("BASE_PATH", ""))
INPUT_DIR = Path(BASE_PATH) / os.getenv("CSV_OUTPUT_DIR", "")
OUTPUT_FILE = Path(BASE_PATH) / os.getenv("OUTPUT_EXCEL", "")

# Maps each Excel tab name to a list of source keywords to match against CSV filenames
TAB_CONFIG = {
    "GN": {
        "GN_Total": ["Total"],
        "GN_By Source_Urine": ["Urine"],
        "GN_By Source_Blood": ["Blood"],
        "GN_By ZIP_Code": ["By ZIP_Code"]
    },
    "GP": {
        "GP_Total": ["Total"],
        "GP_By Source_Urine": ["Urine"],
        "GP_By Source_Blood": ["Blood"],
        "GP_By ZIP_Code": ["By ZIP_Code"]
    },
    "Candida": {
        "Candida_Total": ["Total"],
        "Candida_By_Source_Blood": ["Blood"],
        "Candida_By_Source_Sterile_Sites": [
            "Csf", "Cerebrospinal", "Pleural", "Peritoneal", "Synovial", "Bone", "Joint", "Pericardial"
        ],
        "Candida_By_ZIP_Code": ["By ZIP_Code"]
    }
}

class ExcelFormatter:
    def __init__(self, input_dir, output_file):
        self.input_dir = input_dir
        self.output_file = output_file

    def transform_header(self, df):
        new_cols = []
        for col in df.columns:
            match = re.match(r"(.+) \((S|I|R|Tested \(n\))\)", col)
            if match:
                new_cols.append(f"{match.group(1)}__{match.group(2)}")
            else:
                new_cols.append(col)
        df.columns = new_cols
        return df

    def prepare_data(self):
        sheets = {}
        
        for category, tabs in TAB_CONFIG.items():
            for sheet_name, source_list in tabs.items():
                combined_df = pd.DataFrame()
                
                for src in source_list:
                    expected_filename = f"{category}_{src}.csv"
                    file_path = self.input_dir / expected_filename
                    
                    if file_path.exists():
                        df = pd.read_csv(file_path)
                        
                        if len(source_list) > 1:
                            df.insert(0, "Sterile Site", src)
                        
                        combined_df = pd.concat([combined_df, df], ignore_index=True)

                if not combined_df.empty:
                    rename_map = {"Bug_Name": "Organism", "ZipCode": "Facility Zip Code"}
                    combined_df.rename(columns=rename_map, inplace=True)
                    
                    if "ZIP" in sheet_name and "HHSA Region" not in combined_df.columns:
                        combined_df.insert(0, "HHSA Region", "")

                    combined_df = self.transform_header(combined_df)
                    sheets[sheet_name] = combined_df
                    print(f"[INFO] Prepared Sheet: [{sheet_name}] (Rows: {len(combined_df)})")
        
        return sheets

    def apply_styles(self):
        print("[INFO] Applying Styles & Merging Cells...")
        wb = load_workbook(self.output_file)
        
        align_center_base = Alignment(horizontal="center", vertical="center", wrap_text=True)
        header_font = Font(bold=True)
        fill_gray = PatternFill("solid", fgColor="DDDDDD")
        border = Border(left=Side(style="thin"), right=Side(style="thin"),
                        top=Side(style="thin"), bottom=Side(style="thin"))

        for ws in wb.worksheets:
            # 1. Header
            headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
            headers = [str(h) if h else "" for h in headers]
            ws.insert_rows(1)
            
            current_drug = None
            start_col = 0
            
            for i, col_name in enumerate(headers, start=1):
                if "__" not in col_name:
                    # Non-drug column: spans both header rows
                    ws.merge_cells(start_row=1, start_column=i, end_row=2, end_column=i)
                    ws.cell(row=1, column=i, value=col_name)
                    
                    width = 12
                    if "Organism" in col_name: width = 35
                    elif "Location" in col_name: width = 20
                    elif "Zip" in col_name: width = 15
                    elif "Sterile" in col_name: width = 15
                    ws.column_dimensions[get_column_letter(i)].width = width
                else:
                    # Drug column: row 1 = drug name (merged), row 2 = S/I/R metric
                    drug, metric = col_name.split("__", 1)
                    ws.cell(row=2, column=i, value=metric)
                    
                    if drug != current_drug:
                        if current_drug:
                            ws.merge_cells(start_row=1, start_column=start_col, end_row=1, end_column=i-1)
                            ws.cell(row=1, column=start_col, value=current_drug)
                        current_drug = drug
                        start_col = i
                    
                    if i == len(headers):
                        ws.merge_cells(start_row=1, start_column=start_col, end_row=1, end_column=i)
                        ws.cell(row=1, column=start_col, value=current_drug)

            for row in ws.iter_rows(min_row=1, max_row=2):
                for cell in row:
                    cell.fill = fill_gray
                    cell.border = border
                    cell.font = header_font
                    cell.alignment = align_center_base

            # 2. Data Merging
            merge_cols = []
            for idx, h in enumerate(headers, 1):
                if h in ["Organism", "Facility Zip Code", "HHSA Region", "Sterile Site"]:
                    merge_cols.append(idx)
            
            for col_idx in merge_cols:
                start_row = 3
                current_val = ws.cell(row=3, column=col_idx).value
                
                for row in range(4, ws.max_row + 2):
                    val = ws.cell(row=row, column=col_idx).value
                    if val != current_val or row > ws.max_row:
                        if row - start_row > 1:
                            ws.merge_cells(start_row=start_row, start_column=col_idx,
                                           end_row=row-1, end_column=col_idx)

                            top = ws.cell(row=start_row, column=col_idx)
                            h_align = "left" if "Organism" in str(headers[col_idx-1]) else "center"
                            top.alignment = Alignment(vertical="center", horizontal=h_align, wrap_text=True)
                        
                        current_val = val
                        start_row = row

            # 3. Body Alignment
            for row in ws.iter_rows(min_row=3):
                for cell in row:
                    if cell.column not in merge_cols:
                        cell.alignment = align_center_base
            
            ws.freeze_panes = "A3"

        wb.save(self.output_file)
        print("[INFO] Formatting Complete.")

    def run(self):
        sheets = self.prepare_data()
        if not sheets:
            print("[ERROR] No data found to write.")
            return

        with pd.ExcelWriter(self.output_file, engine='openpyxl') as writer:
            for sheet_name, df in sheets.items():
                df.to_excel(writer, sheet_name=sheet_name, index=False)
        
        self.apply_styles()

def main():
    formatter = ExcelFormatter(INPUT_DIR, OUTPUT_FILE)
    formatter.run()

if __name__ == "__main__":
    main()