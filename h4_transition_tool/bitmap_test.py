import json
import sys

def load_json(path):
    with open(path) as f:
        return json.load(f)

def get_def_name(d):
    return "".join(chr(c) for c in d["mName"])

def get_entry(data, class_name, mcode):
    for d in data["mDefinitionList"]:
        if get_def_name(d) == class_name:
            for e in d["mEntryList"]:
                if e["mCode"] == mcode:
                    return e["mEntryDefinition"]
    return None

def render_bitmap(arr, width_bits, on="#", off="."):
    """Render arr as a bitmap where each width_bits bits form a row."""
    if width_bits % 8 != 0:
        return f"(width {width_bits} is not a multiple of 8)"
    bytes_per_row = width_bits // 8
    rows = len(arr) // bytes_per_row
    leftover = len(arr) - rows * bytes_per_row
    lines = [f"({rows} rows of {width_bits} bits, {leftover} leftover bytes)"]
    for r in range(rows):
        row_bytes = arr[r * bytes_per_row:(r+1) * bytes_per_row]
        bits = ""
        for b in row_bytes:
            b = b & 0xFF
            for i in range(8):
                bits += on if (b >> i) & 1 else off
        lines.append(bits)
    return "\n".join(lines)

if __name__ == "__main__":
    data = load_json(sys.argv[1])
    name = sys.argv[2] if len(sys.argv) > 2 else "land 1"
    # Test several mCodes from land 1
    for mcode in [33, 201, 3]:
        print(f"\n{'='*60}")
        print(f"land 1, mCode = {mcode}")
        print(f"{'='*60}")
        entry = get_entry(data, name, mcode)
        if entry is None:
            print("  (not found)")
            continue
        print(f"  length = {len(entry)} bytes")
        for wb in [8, 16, 32]:
            print(f"\n--- {wb}-bit-wide interpretation ---")
            print(render_bitmap(entry, wb))