"""按地面和净空条件布置树木和绿化带。"""

from functools import lru_cache
from random import Random

from custom_tree import BuildCustomTree
from materials import FlowerColors, ParseBlock
from plan_io import Check
from registry import Leaves

SoilBlocks = {"grass_block", "dirt", "coarse_dirt", "podzol", "dirt_with_roots", "moss_block"}
# 高度只计竖直原木，树梢的叶片另算。
TreeHeights = {"oak": (4, 6), "birch": (5, 7), "spruce": (6, 10), "fancy_oak": (7, 11), "dark_oak": (6, 8)}
bedFaces = ("north", "south", "west", "east")
treeDirs = ((1, 0), (-1, 0), (0, 1), (0, -1))


def newLocalRand(seed, x, z, tag=0):
	# 每处种植点单独取种子，局部改动不会改变其他花坛。
	return Random(f"{seed}/{x}/{z}/{tag}")


@lru_cache(None)
def treeBlock(spec):
	value = ParseBlock(spec)
	return value["name"], tuple(sorted(value.get("states", {}).items()))


def BuildTree(root, species, seed=0, height=None):
	"""先生成相连的树干和树冠，树枝按走向写入原木轴向。"""
	x, y, z = root
	y -= 1  # 第 0 层为土壤，第 1 层为首段原木。
	Check(isinstance(species, str) and species in TreeHeights, "未知树种")
	rng = newLocalRand(seed, x, z)
	low, high = TreeHeights[species]
	Check(
		height is None or type(height) is int and low <= height <= high,
		f"{species} 的树干高度应在 {low} 到 {high} 之间",
	)
	h = rng.randint(low, high) if height is None else height
	wood = "oak" if species == "fancy_oak" else species
	logs, leaves = {}, set()

	def placeLog(u, v, w, axis="y"):
		logs[x + u, y + v, z + w] = treeBlock(wood + "_log@" + axis)

	def placeCrown(u, v, w, radius, corners=0.5, wide=0):
		# 方形树冠只削四角，保留内部叶片。
		for i in range(-radius, radius + 1 + wide):
			for k in range(-radius, radius + 1 + wide):
				a, b = max(-i, i - wide), max(-k, k - wide)
				if radius and a == b == radius and rng.random() >= corners:
					continue
				if radius >= 3 and a + b == 2 * radius - 1 and rng.random() < 0.5:
					continue
				leaves.add((x + u + i, y + v, z + w + k))

	if species in ("oak", "birch"):
		for j in range(1, h + 1):
			placeLog(0, j, 0)
		for dy, r in ((-2, 2), (-1, 2), (0, 1), (1, 1)):
			placeCrown(0, h + dy, 0, r, 0 if dy == 1 else 0.5)
	elif species == "spruce":
		for j in range(1, h + 1):
			placeLog(0, j, 0)
		# 宽窄叶层交替，顶部收成单尖。
		tiers = [0, 1, 1, 2, 1, 2, 2, 1, 2]
		if h == 10 or h >= 8 and rng.randrange(2):
			tiers[6:] = [3, 1, 2]
		if h >= 8 and rng.randrange(2):
			tiers.pop(2)
			tiers.append(1)
		for d in range(h + 1 - rng.randint(2, min(h - 4, 3))):
			placeCrown(0, h + 1 - d, 0, tiers[d], 0)
	elif species == "fancy_oak":
		for j in range(1, h + 1):
			placeLog(0, j, 0)

		def placeTuft(u, v, w):
			for dy, r in ((-1, 1), (0, 2), (1, 2), (2, 1)):
				placeCrown(u, v + dy, w, r, 0.15 if r == 2 else 0.45)

		placeTuft(0, h, 0)
		for dx, dz in rng.sample(treeDirs, rng.randint(3, 4)):
			length = rng.randint(2, 3)
			u, v, w = 0, rng.randint(max(3, h - 5), h - 3), 0
			for step in range(length):
				u, w = u + dx, w + dz
				placeLog(u, v, w, "x" if dx else "z")
				if step == 0 or rng.randrange(2):
					v += 1
					placeLog(u, v, w)
			placeTuft(u, v, w)
	elif species == "dark_oak":
		# 深色橡树的根部占四格，树冠略偏离中心。
		dx, dz = rng.choice(treeDirs)
		for j in range(1, h + 1):
			for i in range(2):
				for k in range(2):
					placeLog(i + dx * (j >= h - 1), j, k + dz * (j >= h - 1))
		for dy, radius in ((-2, 2), (-1, 3), (0, 3), (1, 2)):
			placeCrown(dx, h + dy, dz, radius, 0, 1)
		if rng.randrange(3):
			placeCrown(dx, h + 2, dz, rng.randint(0, 1), 0, 1)
		for a, b in rng.sample(treeDirs, 2):
			u, w = dx + int(a > 0) + a, dz + int(b > 0) + b
			placeLog(u, h - 1, w, "x" if a else "z")
			placeLog(u, h - 2, w)
			placeCrown(u + a, h - 2, w + b, 1, 0.25)
			placeCrown(u + a, h - 1, w + b, 1, 0.5)
	leaf = treeBlock(wood + "_leaves")
	return {**dict.fromkeys(sorted(leaves), leaf), **logs}


def isSoil(blocks, pos):
	return blocks.get(pos, (None,))[0] in SoilBlocks


def findGround(blocks, x, z, low, high):
	# 每列只检查指定高度范围内最上面的非空气方块。
	for y in range(high, low - 1, -1):
		p = x, y, z
		if p in blocks:
			return p if isSoil(blocks, p) else None
	return None


@lru_cache(None)
def nearbyOffsets(spacing):
	return tuple(
		(i, k)
		for i in range(1 - spacing, spacing)
		for k in range(1 - spacing, spacing)
		if i * i + k * k < spacing * spacing
	)


def groveSites(lo, hi, spacing, density, seed):
	"""每个小格内随机选点，相邻格共享局部密度。"""
	x0, _, z0 = lo
	x1, _, z1 = hi
	if not density:
		return
	cell = max(2, spacing * 2 // 3)
	patchRates = {}
	for passID in (0, 1):
		for i in range(x0 // cell, x1 // cell + 1):
			for k in range(z0 // cell, z1 // cell + 1):
				rng = newLocalRand(seed, i, k, 10 + passID)
				x = rng.randint(max(x0, i * cell), min(x1, i * cell + cell - 1))
				z = rng.randint(max(z0, k * cell), min(z1, k * cell + cell - 1))
				patch = x // (spacing * 3), z // (spacing * 3)
				if patch not in patchRates:
					patchRates[patch] = density * (0.25 + 0.75 * newLocalRand(seed, *patch, 3).random())
				if rng.random() < patchRates[patch]:
					yield x, z


def resolveSpecies(p, resolve):
	"""显式指定的原木和树叶应与树种一致，原木轴向由枝干决定。"""
	wood = set()
	for key, suffix in (("trunk", "_log"), ("leaves", "_leaves")):
		if key in p:
			name, _ = resolve(p[key])
			Check(name.endswith(suffix), f"{key} 应使用后缀为 {suffix} 的方块")
			wood.add(name.removesuffix(suffix))
	species = p.get("species", next(iter(wood), "oak"))
	Check(isinstance(species, str), "树种名称无效")
	Check(not wood or wood == {"oak" if species == "fancy_oak" else species}, "树种与树干或树叶不匹配")
	return species


def hedgeColumns(x0, z0, length, span, front, style, seed, height, base, accent, flowers):
	"""从步道向花坛后侧逐列生成绿篱。"""
	alongX = front in ("north", "south")
	# 同一段共用配色、轮廓和花种，段首错开。
	rng = newLocalRand(seed, x0, z0, 2)
	u = 0
	while u < length:
		run = min(length - u, rng.randint(4, 8))
		dark = rng.random() < 0.38
		flower = (
			treeBlock(rng.choice(flowers))
			if flowers and style != "trimmed" and rng.random() < (0.8 if style == "layered" else 0.55)
			else None
		)
		nflowers = min(run, rng.randint(1, 3)) if flower else 0
		first = rng.randint(0, run - nflowers) if flower else 0
		inset = rng.randrange(min(3, span)) if style == "natural" else 0
		tall = rng.random() < 0.7
		for i in range(run):
			end = min(i, run - i - 1)
			for j in range(span):
				v = j if front in ("north", "west") else span - 1 - j
				a, b = (u + i, v) if alongX else (v, u + i)
				x, z = x0 + a, z0 + b
				material, h = base, height
				if style != "trimmed":
					rear = j * 2 >= span
					material = accent if (rear and not dark) or (span == 1 and dark) else base
					if style == "natural":
						if j < inset or end == 0 and rng.random() < 0.55:
							continue
						h = min(height, 1 + int(tall and end > 0) + int(rear and end > 1 and tall))
						if span > 2 and j in (inset, span - 1):
							h = max(1, h - 1)
					else:
						h = 1 if not rear and span > 1 else height
						if not tall or end == 0:
							h = max(1, h - 1)
					if flower and j == inset and first <= i < first + nflowers:
						material, h = flower, 1
					elif span > 2 and j == 0 and end == 0:
						continue
				yield x, z, h, material, material == flower
		u += run


def PlantTrees(blocks, jobs, protected, resolve, report=None, sourceMap=None, paths=None):
	"""结构全部落位后再种植，保留已有方块及通行净空。"""
	foliage = set()
	bases = set()
	zones = [(lo, hi) for p, lo, hi in jobs if p["type"] == "plant_clearance"]

	def canPlant(pos):
		x, y, z = pos
		return (
			-64 <= y <= 319
			and max(abs(x), abs(z)) < 30000000
			and pos not in protected
			and not any(a <= x <= d and b <= y <= e and c <= z <= f for (a, b, c), (d, e, f) in zones)
		)

	def hasTreeNearby(x, z, distance):
		return any((x + i, z + k) in bases for i, k in nearbyOffsets(distance))

	def placeTree(root, species, seed, height=None, design=None):
		x, y, z = root
		if design is not None:
			candidate = BuildCustomTree(root, design, resolve, seed)
			feet = [(u, w) for (u, v, w), (m, _) in candidate.items() if v == y and m.endswith("_log")]
		else:
			size = 2 if species == "dark_oak" else 1
			feet = [(x + i, z + k) for i in range(size) for k in range(size)]
		if not all(isSoil(blocks, (u, y - 1, v)) for u, v in feet):
			return "地面不适合种植"
		if design is None:
			candidate = BuildTree(root, species, seed, height)
		for pos, (m, _) in candidate.items():
			if not canPlant(pos) or pos in blocks and (pos not in foliage or m.endswith("_log")):
				return f"{pos} 有障碍或超出范围"
			if m in Leaves:
				u, v, w = pos
				for level in (v - 1, v - 2):
					below = blocks.get((u, level, w))
					if below and below[0] not in SoilBlocks and below[0] not in Leaves:
						return f"{pos} 下方净空不足"
		for pos, value in candidate.items():
			if pos not in blocks:
				blocks[pos] = value
				if sourceMap is not None:
					sourceMap[pos] = paths[id(p)]
				if value[0] in Leaves:
					foliage.add(pos)
		bases.update(feet)
		return None

	def placeShrub(x, z, height, material, y0, y1):
		site = findGround(blocks, x, z, y0, y1)
		if site is None:
			return 0
		y = site[1]
		count = 0
		for level in range(1, height + 1):
			pos = x, y + level, z
			if pos in blocks or not canPlant(pos):
				break
			blocks[pos] = material
			if sourceMap is not None:
				sourceMap[pos] = paths[id(p)]
			count += 1
		return count

	def leaf(key):
		value = resolve(key)
		Check(value[0] in Leaves, "绿篱应使用树叶方块")
		props = dict(value[1])
		props.update(persistent_bit=True, update_bit=False)
		return value[0], tuple(sorted(props.items()))

	priority = {"tree": 0, "custom_tree": 0, "grove": 1, "greenbelt": 2, "plant_clearance": 3}
	for p, lo, hi in sorted(jobs, key=lambda item: priority[item[0]["type"]]):
		kind = p["type"]
		seed = p.get("seed", 0)
		Check(type(seed) is int, "种植种子必须为整数")
		Check(
			-64 <= lo[1] <= hi[1] <= 319 and max(abs(q) for q in (*lo[::2], *hi[::2])) < 30000000,
			"种植区域超出主世界范围",
		)
		if kind == "plant_clearance":
			continue
		if kind == "custom_tree":
			error = placeTree(lo, None, seed, design=p)
			Check(not error, f"装饰树在 {lo} 处无法落位，{error}")
			result = {"type": kind, "root": lo, "branches": len(p["branches"]), "crowns": len(p["crowns"])}
		elif kind == "tree":
			species = resolveSpecies(p, resolve)
			height = p.get("height")
			error = placeTree(lo, species, seed, height)
			Check(not error, f"{species} 在 {lo} 处无法落位，{error}")
			result = {"type": kind, "root": lo, "species": species}
		else:
			x0, y0, z0 = lo
			x1, y1, z1 = hi
			width, depth = x1 - x0 + 1, z1 - z0 + 1
			Check(
				width * depth <= 1000000 and width * depth * (y1 - y0 + 1) <= 8000000,
				"种植区域过大，请分区生成",
			)
			if kind == "grove":
				spacing = p.get("spacing", 5)
				density = p.get("density", 0.72)
				species = p.get("species", {"oak": 6, "birch": 2, "fancy_oak": 1})
				if isinstance(species, str):
					species = {species: 1}
				Check(type(spacing) is int and 3 <= spacing <= 24, "林地株距应在 3 到 24 之间")
				Check(type(density) in (int, float) and 0 <= density <= 1, "林地密度应在 0 到 1 之间")
				Check(
					isinstance(species, dict)
					and species
					and all(
						s in TreeHeights and type(w) is int and 1 <= w <= 100000 for s, w in species.items()
					),
					"树种无效或权重不是正整数",
				)
				slope = p.get("max_slope")
				Check(slope is None or type(slope) is int and 0 <= slope <= 32, "林地坡度限制无效")
				planted = {}
				names = sorted(species)
				weights = [species[n] for n in names]
				for x, z in groveSites(lo, hi, spacing, density, seed):
					site = findGround(blocks, x, z, y0, y1)
					if not site or hasTreeNearby(x, z, spacing):
						continue
					if slope is not None:
						adjacent = [
							findGround(blocks, x + i, z + k, y0, y1)
							for i, k in ((1, 0), (-1, 0), (0, 1), (0, -1))
						]
						if any(q is None or abs(q[1] - site[1]) > slope for q in adjacent):
							continue
					root = x, site[1] + 1, z
					rng = newLocalRand(seed, x, z, 1)
					chosen = rng.choices(names, weights)[0]
					if chosen == "dark_oak" and (
						x == x1
						or z == z1
						or any(hasTreeNearby(x + i, z + k, spacing) for i, k in ((1, 0), (0, 1), (1, 1)))
					):
						continue
					if not placeTree(root, chosen, seed):
						planted[chosen] = planted.get(chosen, 0) + 1
					Check(len(blocks) <= 8000000, "非空气方块数量超过 800 万")
				result = {
					"type": kind,
					"bounds": [lo, hi],
					"trees": sum(planted.values()),
					"species": planted,
				}
			else:
				style = p.get("style", "layered")
				height = p.get("height", 2 if style != "trimmed" else 1)
				front = p.get("front", "south" if width >= depth else "east")
				Check(style in ("trimmed", "layered", "natural"), "未知绿篱样式")
				Check(type(height) is int and 1 <= height <= 3, "绿篱高度应在 1 到 3 之间")
				Check(front in bedFaces, "花坛朝向无效")
				base = leaf(p.get("block", "oak_leaves"))
				accent = leaf(p.get("accent", "dark_oak_leaves"))
				flowers = p.get("flowers", [])
				Check(
					isinstance(flowers, list)
					and all(isinstance(f, str) and f in FlowerColors for f in flowers),
					"花卉列表含不支持的种类",
				)
				alongX = front in ("north", "south")
				length, span = (width, depth) if alongX else (depth, width)
				planted = blooms = 0
				for x, z, h, material, isFlower in hedgeColumns(
					x0, z0, length, span, front, style, seed, height, base, accent, flowers
				):
					n = placeShrub(x, z, h, material, y0, y1)
					planted += n
					if isFlower:
						blooms += n
				result = {"type": kind, "bounds": [lo, hi], "blocks": planted, "flowers": blooms}
		Check(len(blocks) <= 8000000, "非空气方块数量超过 800 万")
		if report is not None:
			report.append(result)
