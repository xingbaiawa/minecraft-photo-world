"""绘制基础图元，所有坐标已包含分组及阵列偏移。"""

from itertools import product
from math import isqrt, sqrt
from random import Random

from plan_io import Check


def BlockPos(v):
	"""校验并规范化整数 XYZ 坐标。"""
	Check(len(v) == 3 and all(type(i) is int for i in v), f"坐标必须为三个整数，收到 {v}")
	return tuple(v)


def BlockBounds(blocks):
	"""返回已占用方块的 XYZ 闭区间。"""
	return [tuple(fn(p[i] for p in blocks) for i in range(3)) for fn in (min, max)]


def AddPos(a, b):
	"""将区块偏移加到世界坐标上。"""
	return a[0] + b[0], a[1] + b[1], a[2] + b[2]


def GroupParts(part, offset):
	"""逐次返回阵列偏移与选中的子构件。固定顺序用于还原，种子只用于可变样段。"""
	offset = AddPos(offset, BlockPos(part.get("offset", [0, 0, 0])))
	step = BlockPos(part.get("step", [0, 0, 0]))
	count = part.get("count", 1)
	Check(type(count) is int and 1 <= count <= 10000, "阵列重复次数无效")
	children = part.get("parts") or ([part["part"]] if "part" in part else [])
	Check(isinstance(children, list) and children, "分组或阵列缺少子构件")
	order = part.get("order")
	if "order" in part or "variant_seed" in part:
		Check(part.get("type") == "repeat" and "part" not in part, "样段选择仅用于 repeat.parts")
		options = {}
		for child in children:
			Check(isinstance(child, dict), "候选样段必须是图元对象")
			key = child.get("label")
			Check(isinstance(key, str) and key.strip() and key not in options, "候选样段需要唯一的名称")
			options[key] = child
		if "order" in part:
			Check("variant_seed" not in part and isinstance(order, list) and len(order) == count
				and all(isinstance(k, str) and k in options for k in order), "样段顺序与名称或次数不符")
		else:
			seed = part["variant_seed"]
			Check(type(seed) is int and len(options) >= 2, "变化阵列需要整数种子及至少两个样段")
			rng = Random(seed)
			order = []
			keys = sorted(options)
			while len(order) < count:
				batch = keys.copy()
				rng.shuffle(batch)
				if order and batch[0] == order[-1]:
					batch[0], batch[1] = batch[1], batch[0]
				order.extend(batch)
	for i in range(count):
		yield offset, children if order is None else (options[order[i]],)
		offset = AddPos(offset, step)


def drawRoundPart(p, kind, center, setBlock):
	x, y, z = center
	r, h = p["radius"], p["height"]
	Check(type(r) is int and type(h) is int and 0 <= r <= 1024 and 1 <= h <= 384, "半径或高度超出范围")

	def radiusAt(j):
		t = j / max(h - 1, 1)
		return round(r * (sqrt(1 - t * t) if kind == "dome" else 1 - t if kind == "cone" else 1))

	for j in range(h):
		radius = radiusAt(j)
		inner = radiusAt(min(j + 1, h - 1)) if p.get("hollow") else 0
		# 坡度较陡时补到下一圈，防止壳体断开。
		for a in range(-radius, radius + 1):
			edge = isqrt(radius * radius - a * a)
			start = min(
				isqrt(max(0, inner * inner - a * a)), isqrt(max(0, radius * radius - (abs(a) + 1) ** 2))
			)
			for c in range(start, edge + 1):
				setBlock((x + a, y + j, z + c))
				if c:
					setBlock((x + a, y + j, z - c))


def drawArch(p, xs, ys, zs, setBlock):
	axis = p.get("axis", "x")
	Check(axis in ("x", "z"), "拱门宽度方向只能是 x 或 z")
	width = len(xs) if axis == "x" else len(zs)
	rise = p.get("rise", width // 2)
	Check(width >= 3 and type(rise) is int and 1 <= rise < len(ys), "拱门跨度或拱高无效")
	shape = p.get("shape", "round")
	Check(shape in ("round", "pointed"), "拱形应为 round 或 pointed")
	for x, z in product(xs, zs):
		i = x - xs.start if axis == "x" else z - zs.start
		u = 2 * i / (width - 1) - 1
		if shape == "pointed":
			# 两段圆弧在中央相交。偶数跨度的两个中列共用拱顶。
			t = min(i, width - 1 - i) / ((width - 1) // 2)
			height = sqrt(t * (4 - t) / 3)
		else:
			height = sqrt(max(0, 1 - u * u))
		top = ys[-1] - rise + round(rise * height)
		for y in range(ys.start, top + 1):
			setBlock((x, y, z))


def drawRoof(p, kind, xs, ys, zs, setBlock):
	axis = p.get("ridge_axis", "x")
	Check(axis in ("x", "z"), "屋脊方向只能是 x 或 z")

	def edgeDist(x, z):
		dx, dz = min(x - xs.start, xs[-1] - x), min(z - zs.start, zs[-1] - z)
		return min(dx, dz) if kind == "hip_roof" else dz if axis == "x" else dx

	span = edgeDist(xs[len(xs) // 2], zs[len(zs) // 2])
	Check(span > 0, "屋面宽度不足")

	def roofHeight(d):
		return round(d * (len(ys) - 1) / span)

	for x, z in product(xs, zs):
		d = edgeDist(x, z)
		bottom = 0
		if d and not p.get("solid"):
			bottom = min(roofHeight(d), roofHeight(d - 1) + (0 if p.get("backed") else 1))
		for j in range(bottom, roofHeight(d) + 1):
			setBlock((x, ys[j], z))


def drawBox(p, lo, hi, xs, ys, zs, setBlock):
	if not p.get("hollow") or min(len(xs), len(ys), len(zs)) <= 2:
		for pos in product(xs, ys, zs):
			setBlock(pos)
		return
	# 保持落块顺序。内层行只需绘制两个端点。
	for x in xs:
		for y in ys:
			edge = x in (lo[0], hi[0]) or y in (lo[1], hi[1])
			for z in zs if edge else (lo[2], hi[2]):
				setBlock((x, y, z))


def drawLine(a, c, sizes, setBlock):
	n = max(sizes) - 1
	for j in range(n + 1):
		setBlock(tuple(round(u + (v - u) * j / max(1, n)) for u, v in zip(a, c)))


def drawStairs(task, p, a, c, sizes, lo, hi, ys, setBlock):
	# 首末级取对角位置，横向跨度为梯宽。
	axis = p.get("axis", "x")
	Check(axis in ("x", "z") and a[1] < c[1], "楼梯应沿 x 或 z 轴从低到高布置")
	along = 0 if axis == "x" else 2
	across = 2 - along
	Check(sizes[along] == sizes[1], "楼梯每前进一格应升高一格")
	direction = 1 if c[along] > a[along] else -1
	facing = along + int(direction < 0)
	for j, y in enumerate(ys):
		for k in range(lo[across], hi[across] + 1):
			u = a[along] + direction * j
			x, z = (u, k) if along == 0 else (k, u)
			if "under" in p and (x, y - 1, z) not in task.blocks:
				task.expandPart({"pos": [x, y - 1, z], "block": p["under"]})
			setBlock((x, y, z))
			placed = task.blocks.get((x, y, z))
			Check(placed is not None, "踏步不能使用空气")
			if placed[0].endswith("_stairs"):
				states = dict(placed[1])
				states.update(weirdo_direction=facing, upside_down_bit=False)
				task.blocks[x, y, z] = (placed[0], tuple(sorted(states.items())))
			if p.get("cut", False):
				for level in range(y + 1, y + 4):
					task.blocks.pop((x, level, z), None)
					if task.targets:
						task.owners.pop((x, level, z), None)


def DrawPart(task, p, offset, setBlock):
	"""按图元类型将方块写入当前方案。"""
	kind = p.get("type", "box")

	def partPos(key):
		return AddPos(BlockPos(p[key]), offset)

	if "pos" in p:
		setBlock(partPos("pos"))
		return
	if kind in ("tower", "cylinder", "cone", "dome"):
		drawRoundPart(p, kind, partPos("center"), setBlock)
		return

	a, c = partPos("from"), partPos("to")
	lo = tuple(map(min, a, c))
	hi = tuple(map(max, a, c))
	sizes = [hi[i] - lo[i] + 1 for i in range(3)]
	Check(-64 <= lo[1] <= hi[1] <= 319 and max(sizes) <= 100000, "图元范围无效")
	if kind == "line":
		drawLine(a, c, sizes, setBlock)
		return

	Check(sizes[0] * sizes[1] * sizes[2] <= 64000000, "单个区域过大，请分段生成")
	xs, ys, zs = [range(i, j + 1) for i, j in zip(lo, hi)]
	if kind == "staircase":
		drawStairs(task, p, a, c, sizes, lo, hi, ys, setBlock)
	elif kind == "arch":
		drawArch(p, xs, ys, zs, setBlock)
	elif kind in ("gable_roof", "hip_roof"):
		drawRoof(p, kind, xs, ys, zs, setBlock)
	elif kind == "box":
		drawBox(p, lo, hi, xs, ys, zs, setBlock)
	else:
		raise ValueError(f"未知图元 {kind}")
