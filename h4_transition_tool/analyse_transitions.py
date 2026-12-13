import json
import sys

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def get_def_name(d):
    return "".join(chr(c) for c in d["mName"])

def analyze_classes(data):
    print("=== Analyzing differences between classes ===")
    defs = data["mDefinitionList"]
    
    land1 = next((d for d in defs if get_def_name(d) == "land 1"), None)
    land2 = next((d for d in defs if get_def_name(d) == "land 2"), None)
    
    if not land1 or not land2:
        print("Error: Could not find 'land 1' or 'land 2' in the JSON.")
        return

    # Get a valid mCode that exists in land1
    mcode_to_test = land1["mEntryList"][0]["mCode"]
    print(f"Using mCode {mcode_to_test} for comparison.")

    # Find the matching entry in land2
    e1 = next((e for e in land1["mEntryList"] if e["mCode"] == mcode_to_test), None)
    e2 = next((e for e in land2["mEntryList"] if e["mCode"] == mcode_to_test), None)
    
    if not e1 or not e2:
        print(f"Error: mCode {mcode_to_test} not found in both definitions.")
        return
        
    arr1 = e1["mEntryDefinition"]
    arr2 = e2["mEntryDefinition"]
    
    print(f"land 1 mCode {mcode_to_test} length: {len(arr1)}")
    print(f"land 2 mCode {mcode_to_test} length: {len(arr2)}")
    
    if len(arr1) != len(arr2):
        print("Warning: Arrays are different lengths!")

    diffs = []
    for i, (v1, v2) in enumerate(zip(arr1, arr2)):
        if v1 != v2:
            diffs.append((i, v1, v2))
    
    print(f"Number of differing values: {len(diffs)}")
    for i, v1, v2 in diffs[:20]: # show first 20
        print(f"  index {i:3d}: land1={v1:4d}, land2={v2:4d}")
    
    print("\nAll mCodes in land 1:")
    print([e["mCode"] for e in land1["mEntryList"]])

def render_mask(data, class_name, mcode, width=16):
    defs = data["mDefinitionList"]
    target_def = next((d for d in defs if get_def_name(d) == class_name), None)
    if not target_def:
        print(f"Class {class_name} not found.")
        return
    
    entry = next((e for e in target_def["mEntryList"] if e["mCode"] == mcode), None)
    if not entry:
        print(f"mCode {mcode} not found in {class_name}.")
        return
        
    arr = entry["mEntryDefinition"]
    print(f"\n=== Rendering {class_name} mCode {mcode} (len {len(arr)}) ===")
    
    # Render as ASCII art (assuming it's a byte array of alpha values)
    for i in range(0, len(arr), width):
        row = arr[i:i+width]
        line = "".join("#" if v > 0 else "." for v in row)
        print(line)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python analyze_transitions.py transitions.json")
        sys.exit(1)
        
    data = load_json(sys.argv[1])
    
    # 1. Compare classes
    analyze_classes(data)
    
    # 2. Render the first few valid masks
    # We need to find out what mCodes are actually in the file.
    defs = data["mDefinitionList"]
    land1 = next((d for d in defs if get_def_name(d) == "land 1"), None)
    if land1:
        mcodes = [e["mCode"] for e in land1["mEntryList"]]
        if mcodes:
            # Render the first one
            render_mask(data, "land 1", mcodes[0], width=16)
            # Render another one
            if len(mcodes) > 1:
                render_mask(data, "land 1", mcodes[1], width=16)