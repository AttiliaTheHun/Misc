# H4 transition tool
This is not a proof of concept how to turn H4 from boy to a girl. This is a tool that simplifies inspection of Heroes 4 map files. The idea is that we need to figure out how the engine chooses the terrain assets when transitioning from one terrain into another.

This tool is mostly vibe-coded and you need just Python to run it. You also need to use the H4 Resource Extractor (serach online), open heroes.h4r, open "terrain" and then extract all the PNGs into a folder. The folder should contain just the PNGs, they should not be in subfolders. Without this the "Grid" tab is much less usefull. Maybe I can keep the terrain assets in the repo for just a while, but I gotta remove them eventually.

### wtf so many scripts dude what the...
- `h4tool.py` - the main tool
- `h4dump.py` - dumps terrain transition data from all maps in a folder into a csv file
- `h4analyze.py` - show info for the dump made by `h4dump.py`
- `h4core.py` - library for the other scripts