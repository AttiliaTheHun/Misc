import json
import sys
from PIL import Image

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

def render_png(arr, width, out_path, skip=0, scale=8):
    """Render arr[skip:] as a bitmap of given pixel width."""
    data = arr[skip:]
    bytes_per_row = (width + 7) // 8
    rows = len(data) // bytes_per_row
    img = Image.new("L", (width, rows), 0)
    for r in range(rows):
        for b in range(bytes_per_row):
            byte = data[r * bytes_per_row + b] & 0xFF
            for bit in range(8):
                x = b * 8 + bit
                if x < width and (byte >> bit) & 1:
                    img.putpixel((x, r), 255)
    img = img.resize((width * scale, rows * scale), Image.NEAREST)
    img.save(out_path)
    print(f"  {out_path}: width={width}, rows={rows}")

if __name__ == "__main__":
    data = load_json(sys.argv[1])
    mcode = int(sys.argv[2]) if len(sys.argv) > 2 else 33
    name = sys.argv[3] if len(sys.argv) > 3 else "land 1"
    entry = get_entry(data, name, mcode)
    print(f"land 1 mCode {mcode}, length {len(entry)} bytes")
    
    # Try different widths and skip offsets
    for skip in [0, 1]:
        for w in [16, 20, 32, 40]:
            render_png(entry, w, f"/tmp/shape_w{w}_skip{skip}.png",
                       skip=skip, scale=8)