import os
import glob

folder = "terrain" # Change this if your PNGs are in a subfolder
pattern = os.path.join(folder, "*.png")
files = sorted(glob.glob(pattern))

html = "<html><head><title>H4 Asset Contact Sheet</title>"
html += "<style>body{font-family:sans-serif; background:#222; color:white;} "
html += ".grid{display:flex; flex-wrap:wrap;} "
html += ".item{margin:10px; text-align:center; background:#333; padding:5px;} "
html += "img{background:url('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAYAAACNMs+9AAAAFUlEQVR42mNk+M9Qz0AEYBxVSF+FABJADveWkH6oAAAAAElFTkSuQmCC'); border:1px solid #555;}"
html += "</style></head><body>"
html += f"<h1>Asset Contact Sheet ({len(files)} files)</h1>"
html += "<p>Checkerboard background indicates transparency. Hover over image for filename.</p>"
html += "<div class='grid'>"

for f in files:
    name = os.path.basename(f)
    html += f"<div class='item'>"
    html += f"<a href='{f}' target='_blank'><img src='{f}' width='150' height='150'></a><br>"
    html += f"<span style='font-size:12px;'>{name}</span>"
    html += f"</div>"

html += "</div></body></html>"

with open("contact_sheet.html", "w") as f:
    f.write(html)
print("Created contact_sheet.html. Open it in your web browser.")