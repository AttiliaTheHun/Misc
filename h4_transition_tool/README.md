# H4 transition tool
This is not a proof of concept how to turn H4 from boy to a girl. This is a ~~tool~~ set of tools that simplifies inspection of Heroes 4 map files. The idea is that we need to figure out how the engine chooses the terrain assets when transitioning from one terrain into another.

This tool is mostly vibe-coded and you need just Python to run it. You also need to use the H4 Resource Extractor (search online), open heroes.h4r, open "terrain" and then extract all the PNGs into a folder. The folder should contain just the PNGs, they should not be in subfolders. Without this the "Grid" tab is much less usefull. Maybe I can keep the terrain assets in the repo for just a while, but I gotta remove them eventually.

For more information, check [[REPORT.md]]

## Ideas
- I could try if all `unknown_mask` and `sub` combinations from the range are valid. I could first check the dump if they are all represented and then use the editor script to see which ones load and which make it crash

## Findings so far
In the map file, a tile is stored as
```
short	terrain_type
byte	road_type
byte	cave_type
short	unknown_short1
short	unknown_short2
byte	num_terrain_intersections
array	terrain_intersections
byte    num_road_intersections
array   road_intersections
```

Fields `unknown_short1` and `unknown_short2` seem to have a constant value accross all maps available to me.

Each terrain intersection is stored as
```
short	terrain_type
short	unknown_mask
byte	sub
```

Each road transition is stored as
```
byte	road_type
short	unknown_mask
byte	sub
```

The field `unknown_mask` only ever reaches values `0-93`, this data comes from all the ~120 maps that ship with the game and the few ones I made in the editor.

The field `sub` only ever reaches values `0x00 - 0x14` by the same data source. The disribution is:
```
0x00 - 0x09 and 0x0f - 0x13 for terrain transitions, 0x0f - 0x13 fill up to 90% of all occurences
0x00 - 0x0e for road transitions, 0x0a - 0x0e fill up to 90% of all occurences
```
I am not sure what this distribution means, but there are values that are reserved for each thing and the values that are shared appear only rarely (source `dump.csv`).

Assigning different values to the `sub` field has various strange effects. Some values our right crash the map editor when you try to load the map. The value `0xff` seems to apply a very extreme alpha mask on the tile to the point that the original terrain is barely recognizable. Many values in the range seem to apply such mask in less of an extreme. There was also a sequence of values that seemed to produce the same result, I do not remember what numbers it were. For that reason the AI thinks the `sub` value is first `AND`ed with some mask which results in some values collapsing to the same output. It also thinks this value could be used as an index in some lookup array and the crashes mean the editor is reaching outside the array. I am not sure, but it seems like the only value left that could play in determining the file of the asset that is used for the transition.

As for the `unknown_mask` value, the values `0-93` seem all to be represented equally within the dump. Also, the file `transition.Transitions.h4d` contains an array of 7 classes, each classes containing 93 definitions of something. I would say this is hardly a conincidence. Those 93 somethings, I do not know what they are. An idea would be that they define a transformation that is applied onto the intruding terrain's texture to achieve the actual shapes you can see on the map, but we did not figure out which it was. Also, changing the `unknown_mask` value of a field one can achieve the transition moving from one corner of the tile to another with the `sub` value staying unchanged, meaning the `unknown_mask` also plays a role in the transition texture's placement.

There is more to the asset selection problem though. There are 100 textures for each terrain, many terrains having two sets of assets (basically identical, but one seems more dark). Out of these textures, there are some that represent a full tile (the diamond) and other are a tile that has a piece cut off. Other are cut off even more to the point where it is difficult to see the diamond in them. Many also look like a visualisation of a sound wave in FL studio. Yet another assets though are just a 1px thick line, kind of a noodle. There are ~10 such noodles in the textures. Regular terrains seem to all have the same shapes of the assets, but there are some other terrains (geometric one like enchanted stone) that only have full tiles and noodles. You can achive good-looking transitions if you use the soundwave assets and place them at various places in the tile, that much I have tested. That can not be it tho as some terrains do not have those. What confuses me is this: if there are premade assets of partial tiles but there are also some weird masks and from the editor it looks like there is an alpha chanel applied somewhere, why do we have so many ways of doing the same thing? The game could simply put a full tile of the intruding terrain on there and just apply the transformation. Or it could just use the assets and do not apply any transformations. And what are the noodles good for? 

Another observation is this: do we even know how the base terrain asset is selected? For a tile that has no transitions, there are no variables you could use to encode more information to it, yet the tiles all seem to look different. That means the engine must select the textures on its own, yet in deterministic fashion. The map looks the same on reload. What kind of seed does it use though, the tile's coordinates? Does it use assets in a repeating order?

I tried to reverse engineer a few functions in Ghidra and it seems the game actually has a lookup table for the values of `unknown_mask` which I believed to have retrieved, but the visualisation I made from this mask did not look very good. Moreover, if the game used a fixed lookup table, why would the transitions file with the definitions be good for then? There is also the matter of the transition classes that are defined in the transition file. It probably means the game also needs to translate the pair of terrains to a transition class first so that it can choose a definition. And we are not dealing in 3+ terrain transitions yet.

That being said, I feel like I found so much and yet I still have no idea whatsoever about how the transitions are done.
