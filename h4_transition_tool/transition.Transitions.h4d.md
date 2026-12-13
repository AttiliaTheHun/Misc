### Notes on the file format

The file contains 15 transition classes (an array?)

Each class contains:
name length (short?)
name string (asccii chars)
entries lenght (short?) 0 always 93 -> 5d
entires (array basically)

Each entry contains:
code (wtf?) - base 4 encoded value of the `mask` field from a terrain transition
definitions (byte array) - if the first byte is 0x01, there are 160 bytes following
                         - if it is 0x04, there are 544 upcomming bytes


***** 201 = 0xc9   1233 = 04 d1

numClasses: byte              - 0x0f = 15
[Class]
nameLength: short
name: array(nameLength)
numEntries: int               - 0x5d = 93
[Entry]
code: int                     - 0x21 = 33
definitionType: byte          - 0x01 or 0x04
definition: array(160) or array(544) based on definitionsType
