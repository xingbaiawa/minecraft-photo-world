"""Single-use Bedrock Overworld writer. Only the Python standard library."""
import json
import struct
import time
import zipfile
from collections import defaultdict
from functools import lru_cache
from struct import pack

class Long(int):
    pass

def string(s):
    b = s.encode("utf8")
    return pack("<H", len(b)) + b

def tag(v):
    if isinstance(v, bool):
        return 1, pack("<B", v)
    if isinstance(v, Long):
        return 4, pack("<q", v)
    if isinstance(v, int):
        return 3, pack("<i", v)
    if isinstance(v, str):
        return 8, string(v)
    if isinstance(v, list):
        return 9, pack("<Bi", 3, len(v)) + pack("<%di" % len(v), *v)
    if isinstance(v, dict):
        buf = bytearray()
        for k, val in v.items():
            kind, data = tag(val)
            buf.extend(bytes([kind]) + string(k) + data)
        return 10, bytes(buf) + b"\0"
    raise TypeError(v)

def nbt(data):
    return b"\x0a\0\0" + tag(data)[1]

def metadata(title, spawn):
    flat = {"biome_id": 1, "block_layers": [{"block_name": "minecraft:air", "count": 1}],
            "encoding_version": 6, "structure_options": None, "world_version": "version.post_1_18"}
    data = nbt(dict(LevelName=title, StorageVersion=9, WorldVersion=1,
                    Generator=2, FlatWorldLayers=json.dumps(flat), RandomSeed=Long(1),
                    GameType=1, Difficulty=0, commandsEnabled=True, showcoordinates=True,
                    hasBeenLoadedInCreative=True, spawnradius=0, spawnMobs=False,
                    SpawnX=spawn[0], SpawnY=spawn[1], SpawnZ=spawn[2],
                    Time=Long(5000), LastPlayed=Long(time.time()), baseGameVersion="*",
                    NetworkVersion=819, InventoryVersion="1.21.90",
                    lastOpenedWithVersion=[1,21,90,0,0],
                    MinimumCompatibleClientVersion=[1,21,90,0,0],
                    NetherScale=8, dofiretick=False, domobspawning=False,
                    dodaylightcycle=False, doweathercycle=False))
    return pack("<II", 10, len(data)) + data

def crc_entry(n):
    for _ in range(8):
        n = (n >> 1) ^ (0x82f63b78 if n & 1 else 0)
    return n

CRC_TABLE = tuple(map(crc_entry, range(256)))

def checksum(data):
    c = 0xffffffff
    for b in data:
        c = (c >> 8) ^ CRC_TABLE[(c ^ b) & 255]
    c ^= 0xffffffff
    return (((c >> 15) | (c << 17)) + 0xa282ead8) & 0xffffffff

def records(items):
    """LevelDB journal fragments never straddle a 32 KiB page."""
    left = 32768
    for data in items:
        start = True
        while data:
            if left < 7:
                yield bytes(left)
                left = 32768
            part, data = data[:left-7], data[left-7:]
            typ = (2 if start else 3) if data else (1 if start else 4)
            yield pack("<IHB", checksum(bytes([typ])+part), len(part), typ) + part
            left -= 7 + len(part)
            start = False

def sized(b):
    n = len(b)
    head = bytearray()
    while n >= 128:
        head.append(128 | (n & 127))
        n >>= 7
    head.append(n)
    return bytes(head) + b

def manifest():
    return b"".join(records([b"\x01" + sized(b"leveldb.BytewiseComparator")
                            + b"\x02\x01\x03\x02\x04\x00"]))

@lru_cache(None)
def entry(block):
    name, states = block
    return nbt(dict(name="minecraft:"+name, states=dict(states), version=18168865))

AIR = ("air", ())

def section(sy, cells):
    palette = {AIR: 0}
    indices = [0]*4096
    for pos, block in cells.items():
        indices[pos] = palette.setdefault(block, len(palette))
    bits = next(b for b in (1,2,3,4,5,6,8,16) if len(palette) <= 1 << b)
    per = 32 // bits
    words = [0]*((4096+per-1)//per)
    for i, idx in enumerate(indices):
        words[i//per] |= idx << (bits*(i%per))
    return (pack("<BBbB", 9, 1, sy, bits*2) + pack("<%dI" % len(words), *words)
            + pack("<I", len(palette)) + b"".join(map(entry, palette)))

def chunks(blocks):
    groups = defaultdict(lambda: defaultdict(dict))
    for (x,y,z), b in blocks.items():
        i = ((x & 15) << 8) | ((z & 15) << 4) | (y & 15)
        groups[x//16,z//16][y//16][i] = b
    for coord, layers in sorted(groups.items()):
        key = pack("<ii", *coord)
        yield key+b",", bytes([41])
        yield key+b"6", pack("<i", 2)
        heights = [0]*256
        for sy, cells in sorted(layers.items()):
            yield key+b"/"+pack("<b", sy), section(sy, cells)
            for i in cells:
                j = (i >> 8) + (i & 240)
                heights[j] = max(heights[j], sy*16 + (i & 15) + 65)
        yield key+b"+", pack("<256h", *heights) + pack("<Bi", 0, 1)*24

def batches(blocks):
    for seq, (key, val) in enumerate(chunks(blocks), 1):
        yield pack("<QIB", seq, 1, 1) + sized(key) + sized(val)

def write(path, title, spawn, blocks):
    """Write a minimal Bedrock world archive.

    ``blocks`` maps (x, y, z) to (short block name, sorted state pairs).  The
    archive intentionally contains only the Overworld records needed by a
    normal Bedrock client.  Coordinate limits are checked by build.py.
    """
    if not blocks:
        raise ValueError("at least one non-air block is required")
    if any(len(pos) != 3 for pos in blocks):
        raise ValueError("block positions must be [x, y, z]")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as f:
        f.writestr("level.dat", metadata(title, spawn))
        f.writestr("levelname.txt", title.encode())
        f.writestr("db/CURRENT", b"MANIFEST-000000\n")
        f.writestr("db/MANIFEST-000000", manifest())
        with f.open("db/000001.log", "w") as out:
            for part in records(batches(blocks)):
                out.write(part)
