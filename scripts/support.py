"""检查独立结构及附着方块的支撑情况。"""

import argparse
import sys
from collections import deque
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from materials import FlowerColors
from plan_io import ReadJSON, WriteJSON
from vegetation import SoilBlocks


def CheckSupport(blocks, limit=20):
	# 以最大连通体为基准统计其余结构，与绝对高度无关。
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
				low[i] = min(low[i], v)
				high[i] = max(high[i], v)
			for p in (
				(x - 1, y, z),
				(x + 1, y, z),
				(x, y - 1, z),
				(x, y + 1, z),
				(x, y, z - 1),
				(x, y, z + 1),
			):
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
	for (x, y, z), (name, states) in blocks.items():
		offset = None
		if name in ("lantern", "soul_lantern"):
			offset = (0, 1 if dict(states).get("hanging") else -1, 0)
		elif name == "ladder":
			offset = {2: (0, 0, 1), 3: (0, 0, -1), 4: (1, 0, 0), 5: (-1, 0, 0)}.get(
				dict(states).get("facing_direction")
			)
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


# 兼容旧方案脚本的导入名。
inspect = CheckSupport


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
