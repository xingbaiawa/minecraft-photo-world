"""Flag detached voxel islands and check selected attachments without editing the world."""
import argparse
import json
import sys
from collections import deque
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from materials import FLOWERS
from vegetation import SOIL


def inspect(blocks, limit=20):
    # Report all components relative to the largest, irrespective of absolute Y.
    remaining = set(blocks)
    largest = None
    extras = []
    count = detached = 0
    while remaining:
        first = remaining.pop()
        q = deque([first])
        low, high = list(first), list(first)
        size = 0
        while q:
            x, y, z = q.popleft()
            size += 1
            for i, v in enumerate((x, y, z)):
                if v < low[i]:
                    low[i] = v
                if v > high[i]:
                    high[i] = v
            for p in ((x-1,y,z),(x+1,y,z),(x,y-1,z),(x,y+1,z),(x,y,z-1),(x,y,z+1)):
                if p in remaining:
                    remaining.remove(p)
                    q.append(p)
        item = (size, low, high)
        count += 1
        if largest is None:
            largest = item
            continue
        largest, other = max(largest, item), min(largest, item)
        detached += other[0]
        if len(extras) < limit or other > extras[-1]:
            extras.append(other)
            extras.sort(reverse=True)
            del extras[limit:]
    missing = []
    failures = 0
    for (x,y,z), (name, states) in blocks.items():
        offset = None
        if name in ("lantern", "soul_lantern"):
            offset = (0, 1 if dict(states).get("hanging") else -1, 0)
        elif name == "ladder":
            offset = {2:(0,0,1),3:(0,0,-1),4:(1,0,0),5:(-1,0,0)}.get(dict(states).get("facing_direction"))
        elif name in FLOWERS or name in ("gravel", "sand", "red_sand") or name.endswith("_concrete_powder"):
            offset = (0,-1,0)
        if offset:
            support = (x+offset[0], y+offset[1], z+offset[2])
            if (support not in blocks or blocks[support][0] in ("water","lava","flowing_water","flowing_lava")
                    or name in FLOWERS and blocks[support][0] not in SOIL):
                failures += 1
                if len(missing) < limit:
                    missing.append(dict(pos=[x,y,z], block=name, expected=support))
    return dict(components=count, detached_blocks=detached, missing_supports=failures,
                islands=[dict(blocks=n, bounds=[a,b]) for n,a,b in extras], examples=missing)


if __name__ == "__main__":
    from archive import read
    from build import compile_plan
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    blocks = read(args.source)[0] if args.source.suffix.lower() == ".mcworld" else compile_plan(
        json.loads(args.source.read_text(encoding="utf-8-sig")))
    report = inspect(blocks)
    with args.output.open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(report["components"], "components,", report["missing_supports"], "missing supports")
