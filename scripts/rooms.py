"""按房间用途沿墙布置设施，保留门口、窗前和通行空间。"""

from collections import deque

from build_helper import AddPos, BlockPos
from plan_io import Check
from registry import BlockRegistry

layouts = {
	"classroom": ("lectern", "bookshelf", "cartography_table", "bookshelf"),
	"clinic": ("cauldron", "barrel", "white_concrete", "brewing_stand"),
	"laundry": ("cauldron", "barrel", "loom"),
	"bakery": ("barrel", "smoker", "crafting_table", "furnace"),
	"forge": ("blast_furnace", "smithing_table", "anvil", "barrel"),
	"study": ("bookshelf", "lectern", "cartography_table", "barrel"),
	"library": ("bookshelf", "cartography_table", "bookshelf"),
	"workshop": ("crafting_table", "smithing_table", "barrel"),
	"storage": ("barrel", "barrel", "barrel", "barrel"),
	"office": ("cartography_table", "bookshelf", "oak_planks"),
	"kitchen": ("crafting_table", "barrel", "smoker"),
}
steps = ((1, 0), (-1, 0), (0, 1), (0, -1))


def roomSize(lo, hi):
	x, y, z = lo
	a, b, c = hi
	Check(2 <= b - y + 1 <= 64 and 3 <= a - x + 1 <= 128 and 3 <= c - z + 1 <= 128, "房间净尺寸无效")
	return (a - x + 1) * (c - z + 1)


def reachableArea(cells, start):
	if start not in cells:
		return set()
	queue = deque([start])
	seen = {start}
	while queue:
		x, y, z = queue.popleft()
		for dx, dz in steps:
			p = (x + dx, y, z + dz)
			if p not in seen and p in cells:
				queue.append(p)
				seen.add(p)
	return seen


def roomFloor(blocks, lo, hi, stand):
	roomSize(lo, hi)
	y = lo[1]
	return {
		(x, y, z)
		for x in range(lo[0], hi[0] + 1)
		for z in range(lo[2], hi[2] + 1)
		if stand(blocks, (x, y, z))
	}


def RoomAccess(blocks, row, checkPos, stand):
	"""核验房间入口、可达面积和设施。"""
	lo, hi = map(checkPos, (row["from"], row["to"]))
	start = checkPos(row["entry"])
	total = roomSize(lo, hi)
	minimum = row.get("minimum", (total + 1) // 2)
	Check(type(minimum) is int and 1 <= minimum <= total, "房间可达面积阈值无效")
	area = reachableArea(roomFloor(blocks, lo, hi, stand), start)
	needs = row.get("fixtures", {})
	Check(
		isinstance(needs, dict) and all(
			k in BlockRegistry and k != "air" and type(n) is int and n > 0 for k, n in needs.items()
		),
		"设施需求应为方块名和正整数数量",
	)
	counts = dict.fromkeys(needs, 0)
	seen = set()
	for x, y, z in area:
		for dx, dz in steps:
			p = (x + dx, y, z + dz)
			if lo[0] <= p[0] <= hi[0] and lo[2] <= p[2] <= hi[2]:
				name = blocks.get(p, ("air",))[0]
				if name in counts and p not in seen:
					seen.add(p)
					counts[name] += 1
	missing = {k: n - counts[k] for k, n in needs.items() if n > counts[k]}
	return {
		"kind": "room", "id": row["id"], "entry": start, "area": len(area),
		"minimum": minimum, "fixtures": counts, "missing": missing,
		"passed": len(area) >= minimum and not missing,
	}


def wallRun(candidates, area, entry, length):
	"""沿同一面墙找一排设施，整排保留连续的操作面。"""
	available = set(candidates)
	options = []
	for x, y, z in candidates:
		for dx, dz in ((1, 0), (0, 1)):
			row = [(x + i * dx, y, z + i * dz) for i in range(length)]
			if not available.issuperset(row):
				continue
			for s in (-1, 1):
				side = (s * dz, s * dx)
				if not all((a + side[0], y, c + side[1]) in area for a, _, c in row):
					continue
				d = min(abs(a - entry[0]) + abs(c - entry[2]) for a, _, c in row)
				options.append((d, row, steps.index(side)))
	for _, row, direction in sorted(options, key=lambda item: -item[0]):
		left = area.difference(row)
		if reachableArea(left, entry) == left:
			return row, direction
	raise ValueError("没有足够的连续墙面，请调整预留位置或逐件布置")


def placeFixture(task, key, furniture, pos, direction):
	block = furniture.get(key, key)
	if key not in furniture and key in ("barrel", "smoker", "furnace", "blast_furnace", "lectern", "anvil"):
		if key == "barrel":
			states = {"facing_direction": (5, 4, 3, 2)[direction]}
		else:
			states = {"minecraft:cardinal_direction": ("east", "west", "south", "north")[direction]}
		block = {"name": key, "states": states}
	Check(task.resolveBlock(block)[0] != "air", "设施不能使用空气")
	task.newBlockWriter({"block": block})(pos)


def FurnishRoom(task, part, offset):
	"""在可达的房间边缘布置基础设施。"""
	from quality import canStand

	def position(p):
		return AddPos(BlockPos(p), offset)

	lo, hi = position(part["from"]), position(part["to"])
	entry = position(part["entry"])
	kind = part["purpose"]
	Check(kind in layouts, "房间用途无效")
	arrangement = part.get("arrangement", "spread")
	Check(arrangement in ("spread", "run"), "室内布置方式无效")
	furniture = part.get("furniture", {})
	Check(set(furniture) <= set(layouts[kind]), "设施替换项与用途不符")
	cells = roomFloor(task.blocks, lo, hi, canStand)
	area = reachableArea(cells, entry)
	reserved = {entry, *map(position, part.get("keep", []))}
	Check(reserved <= area, "入口或预留点在房间内不可达")
	center = ((lo[0] + hi[0]) // 2, (lo[2] + hi[2]) // 2)
	candidates = []
	for x, y, z in sorted(area):
		if arrangement == "spread" and (x == center[0] or z == center[1]):
			continue
		if x not in (lo[0], hi[0]) and z not in (lo[2], hi[2]):
			continue
		if any(abs(x - a) + abs(z - c) <= 1 for a, _, c in reserved):
			continue
		near = [
			task.blocks.get((x + dx, y + dy, z + dz), ("air",))[0]
			for dx, dz in (*steps, (0, 0)) for dy in (-1, 0, 1)
		]
		if any("glass" in m or m.endswith(("_stairs", "_door", "_pane")) or m == "ladder" for m in near):
			continue
		if (x, y, z) in task.blocks:
			continue
		candidates.append((x, y, z))

	if arrangement == "run":
		row, direction = wallRun(candidates, area, entry, len(layouts[kind]))
		for key, pos in zip(layouts[kind], row):
			placeFixture(task, key, furniture, pos, direction)
		return

	placed = []

	def distance(p):
		return min(abs(p[0] - q[0]) + abs(p[2] - q[2]) for q in [entry, *placed])

	for key in layouts[kind]:
		for p in sorted(candidates, key=distance, reverse=True):
			left = area - {p}
			if reachableArea(left, entry) != left:
				continue
			if not all(any((x + dx, y, z + dz) in left for dx, dz in steps) for x, y, z in [*placed, p]):
				continue
			area = left
			candidates.remove(p)
			placed.append(p)
			x, y, z = p
			i = next(j for j, (dx, dz) in enumerate(steps) if (x + dx, y, z + dz) in left)
			placeFixture(task, key, furniture, p, i)
			break
		else:
			raise ValueError(f"房间没有足够的可用墙边位置放置 {key}")
