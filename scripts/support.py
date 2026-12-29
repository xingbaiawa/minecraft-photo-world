"""检查独立结构及附着方块的支撑情况。"""

import argparse
import sys
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from materials import FlowerColors
from plan_io import ReadJSON, WriteJSON
from registry import BlockRegistry, Lanterns
from traversability import HasLadderBack, LadderBack
from vegetation import SoilBlocks


doorBlocks = {name for name, info in BlockRegistry.items() if "door_hinge_bit" in info.get("states", {})}


def checkDoor(blocks, pos, name, states):
	"""上下半扇各自保存状态，只校验配对、上下位置和门槛。"""
	x, y, z = pos
	upper = dict(states).get("upper_block_bit", False)
	pair = x, y - 1 if upper else y + 1, z
	other, props = blocks.get(pair, ("air", ()))
	if other != name or dict(props).get("upper_block_bit", False) == upper:
		return pair, "door_pair"
	if not upper:
		base = x, y - 1, z
		below = blocks.get(base, ("air", ()))[0]
		if below in ("air", "water", "lava", "flowing_water", "flowing_lava") or below in FlowerColors:
			return base, "door_base"
	return None


def connectedParts(blocks):
	"""一列用高度位图记录，连续区间沿四邻列扩展。"""
	columns = {}
	for x, y, z in blocks:
		key = x, z
		columns[key] = columns.get(key, 0) | (1 << (y + 64))

	for (x0, z0), bits in columns.items():
		while bits:
			queue = [(x0, z0, bits & -bits)]
			minX = maxX = x0
			minZ = maxZ = z0
			minY, maxY = 384, -1
			size = 0
			while queue:
				x, z, contact = queue.pop()
				mask = columns[x, z]
				common = mask & contact
				while common:
					bit = common & -common
					lo = (bit - 1) & ~mask
					start = lo.bit_length()
					end = ((mask + bit) & ~mask).bit_length() - 1
					run = (1 << end) - (1 << start)
					mask ^= run
					columns[x, z] = mask
					size += end - start
					minX, maxX = min(minX, x), max(maxX, x)
					minZ, maxZ = min(minZ, z), max(maxZ, z)
					minY, maxY = min(minY, start), max(maxY, end - 1)
					for a, b in ((x-1, z), (x+1, z), (x, z-1), (x, z+1)):
						touch = columns.get((a, b), 0) & run
						if touch:
							queue.append((a, b, touch))
					common = mask & contact
			yield size, [minX, minY - 64, minZ], [maxX, maxY - 64, maxZ]
			bits = columns[x0, z0]


def CheckSupport(blocks, limit=20):
	"""检查附着方块支撑及孤立结构。"""
	largest = None
	extras = []
	count = detached = 0
	for item in connectedParts(blocks):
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
	for (x, y, z), (name, states) in blocks.items():
		if name in doorBlocks:
			issue = checkDoor(blocks, (x, y, z), name, states)
			if issue:
				failures += 1
				if len(missing) < limit:
					expected, reason = issue
					missing.append({"pos": [x, y, z], "block": name, "expected": expected, "reason": reason})
			continue
		offset = None
		if name in Lanterns:
			offset = (0, 1 if dict(states).get("hanging") else -1, 0)
		elif name == "ladder":
			back = LadderBack((x, y, z), states)
			if not back or not HasLadderBack(blocks, back):
				failures += 1
				if len(missing) < limit:
					missing.append({"pos": [x, y, z], "block": name, "expected": back, "reason": "ladder_back"})
			continue
		elif (
			name in FlowerColors
			or name in ("gravel", "sand", "red_sand")
			or name.endswith("_concrete_powder")
		):
			offset = (0, -1, 0)
		if offset:
			support = (x + offset[0], y + offset[1], z + offset[2])
			if (
				support not in blocks
				or blocks[support][0] in ("water", "lava", "flowing_water", "flowing_lava")
				or name in FlowerColors
				and blocks[support][0] not in SoilBlocks
			):
				failures += 1
				if len(missing) < limit:
					missing.append({"pos": [x, y, z], "block": name, "expected": support})
	return {
		"components": count,
		"detached_blocks": detached,
		"missing_supports": failures,
		"islands": [{"blocks": n, "bounds": [a, b]} for n, a, b in extras],
		"examples": missing,
	}


def main():
	from archive import ReadMCWorld
	from build_task import CompilePlan

	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("source", type=Path)
	parser.add_argument("output", type=Path)
	args = parser.parse_args()
	blocks = (
		ReadMCWorld(args.source)[0]
		if args.source.suffix.lower() == ".mcworld"
		else CompilePlan(ReadJSON(args.source))
	)
	report = CheckSupport(blocks)
	WriteJSON(args.output, report)
	print(report["components"], "个连通体，", report["missing_supports"], "处缺少支撑")


if __name__ == "__main__":
	main()
