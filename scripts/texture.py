"""透视预览用的方块表面采样和连接件碰撞盒。"""

from functools import lru_cache
from math import floor

from materials import FlowerColors
from plan_io import Check, IsNumberList
from registry import IsHalfSlab, Lanterns, Leaves

furnitureBoxes = {
	"flower_pot": ((0.3125, 0, 0.3125, 0.6875, 0.375, 0.6875),),
	"bed": ((0, 0.1875, 0, 1, 0.5625, 1), (0.0625, 0, 0.0625, 0.9375, 0.1875, 0.9375)),
	"lectern": (
		(0, 0, 0, 1, 0.125, 1), (0.25, 0.125, 0.25, 0.75, 0.875, 0.75),
		(0, 0.875, 0, 1, 1, 1),
	),
}


def textureNoise(a, b, c):
	n = (a * 45989 + b * 1597334677 + c * 3812015801) & 0xFFFFFFFF
	n = ((n ^ (n >> 16)) * 2246822519) & 0xFFFFFFFF
	return ((n ^ (n >> 13)) & 255) / 255


@lru_cache(1024)
def connectionBoxes(fence, arms):
	r = 0.125 if fence else 0.0625
	a, b = 0.5 - r, 0.5 + r
	result = [(a, 0, a, b, 1, b)]
	for i, connect in enumerate(arms):
		if not connect:
			continue
		for bottom, top in ((0.375, 0.5625), (0.75, 0.9375)) if fence else ((0, 1),):
			low, high = (0.5, 1) if i % 2 == 0 else (0, 0.5)
			result.append((low, bottom, a, high, top, b) if i < 2 else (a, bottom, low, b, top, high))
	return result


def blockConnections(blocks, pos, name):
	x, y, z = pos
	fence = name.endswith("_fence")

	def joins(other):
		if other in FlowerColors or other in Lanterns or other in ("air", "water", "lava", "ladder"):
			return False
		if other.endswith(("_pane", "_fence", "_bars")):
			return other == name or other.endswith("_pane") and name.endswith("_pane")
		return not IsHalfSlab(other) and other not in Leaves and not other.endswith("_carpet")

	arms = tuple(
		joins(blocks.get((x + i, y, z + k), ("air",))[0]) for i, k in ((1, 0), (-1, 0), (0, 1), (0, -1))
	)
	return connectionBoxes(fence, arms)


def NewConnectionLookup(blocks):
	"""NewConnectionLookup 只在当前镜头内复用相邻连接，避免跨方案残留。"""
	@lru_cache(8192)
	def lookup(pos, name):
		return blockConnections(blocks, pos, name)

	return lookup


def edgeBox(direction, depth):
	if direction == 2:
		return 0, 0, 1 - depth, 1, 1, 1
	if direction == 3:
		return 0, 0, 0, 1, 1, depth
	if direction == 4:
		return 1 - depth, 0, 0, 1, 1, 1
	return 0, 0, 0, depth, 1, 1


@lru_cache(2048)
def ShapeBoxes(name, states):
	"""ShapeBoxes 按放置状态生成局部碰撞盒，坐标范围为 0 到 1。"""
	if name in furnitureBoxes:
		return furnitureBoxes[name]
	props = dict(states)
	if name.endswith("_chain"):
		axis = "xyz".index(props.get("pillar_axis", "y"))
		box = [0.40625] * 3 + [0.59375] * 3
		box[axis], box[axis + 3] = 0, 1
		return (tuple(box),)
	if name in Lanterns:
		base = 0.0625 if props.get("hanging") else 0
		return (
			(0.1875, base, 0.1875, 0.8125, base + 0.6875, 0.8125),
			(0.375, base + 0.6875, 0.375, 0.625, 1 if base else 0.875, 0.625),
		)
	if name.endswith("_pressure_plate"):
		return ((0.0625, 0, 0.0625, 0.9375, 0.0625, 0.9375),)
	if name.endswith("_door"):
		face = ("east", "south", "west", "north").index(props.get("minecraft:cardinal_direction", "south"))
		if props.get("open_bit"):
			face = (face + (-1 if props.get("door_hinge_bit") else 1)) % 4
		return (edgeBox((5, 3, 4, 2)[face], 0.1875),)
	if name == "ladder":
		return (edgeBox(props.get("facing_direction", 2), 0.125),)
	if name.endswith("trapdoor"):
		if props.get("open_bit"):
			direction = (5, 4, 3, 2)[props.get("direction", 0)]
			return (edgeBox(direction, 0.1875),)
		base = 0.8125 if props.get("upside_down_bit") else 0
		return ((0, base, 0, 1, base + 0.1875, 1),)
	boxes = []
	if props.get("wall_post_bit", True):
		boxes.append((0.25, 0, 0.25, 0.75, 1, 0.75))
	for face in ("north", "south", "west", "east"):
		arm = props.get("wall_connection_type_" + face, "none")
		if arm == "none":
			continue
		height = 1 if arm == "tall" else 0.875
		a, b = (0, 0.5) if face in ("north", "west") else (0.5, 1)
		if face in ("north", "south"):
			boxes.append((0.3125, 0, a, 0.6875, height, b))
		else:
			boxes.append((a, 0, 0.3125, b, height, 0.6875))
	return tuple(boxes)


def HitThinBlock(blocks, pos, name, eye, ray, t, until):
	"""检查射线是否命中薄型连接方块。"""
	return HitBoxes(pos, blockConnections(blocks, pos, name), eye, ray, t, until)


def HitBoxes(pos, boxes, eye, ray, t, until):
	"""检查射线是否命中一个或多个碰撞盒。"""
	best = None
	for box in boxes:
		near, far, axis = -1e30, until, 0
		for i in range(3):
			a = pos[i] + box[i] - eye[i]
			b = pos[i] + box[i + 3] - eye[i]
			if not ray[i]:
				if not a <= 0 <= b:
					far = -1e30
					break
				continue
			lo, hi = a / ray[i], b / ray[i]
			if lo > hi:
				lo, hi = hi, lo
			if lo > near:
				near, axis = lo, i
			if hi < far:
				far = hi
			if near >= far:
				break
		if max(near, t) < far and (best is None or near < best[0]):
			best = max(near, t), (0.69, 1 if ray[1] < 0 else 0.58, 0.84)[axis]
	return best


def NewSunlight(blocks, config):
	"""按方块缓存局部遮蔽，预览使用世界坐标下的光源方向。"""
	vector = config.get("sun")
	if vector is None:
		return None

	Check(IsNumberList(vector, 3) and vector[1] > 0, "日照方向应指向地平线上方")
	length = max(map(abs, vector))
	steps = [tuple(round(n * (c / length)) for c in vector) for n in range(1, 49)]
	skip = set(FlowerColors) | {"water", "glass", "flowing_water", "torch", "ladder"}
	def solid(x, y, z):
		block = blocks.get((x, y, z))
		return block and block[0] not in skip and block[0] not in Leaves and not block[0].endswith(("_glass", "_pane"))

	@lru_cache(65536)
	def lightAt(pos):
		x, y, z = pos
		shade = 1.0
		for dx, dy, dz in steps:
			if solid(x + dx, y + dy, z + dz):
				shade = 0.74
				break
		neighbors = sum(1 for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)) if solid(x + a, y + 1, z + b))
		return shade * (1 - neighbors * 0.045)

	return lightAt


def SampleTexture(m, props, pos, hit, light, colors):
	"""每面按 16×16 采样，叶片空隙的透明度为零。"""
	x, y, z = pos
	face = 0 if light == 0.69 else 2 if light == 0.84 else 1
	a, b = (2, 1) if face == 0 else (0, 1) if face == 2 else (0, 2)
	u = max(0, min(15, floor((hit[a] - pos[a]) * 16)))
	v = max(0, min(15, floor((hit[b] - pos[b]) * 16)))
	seed = x * 71 + y * 251 + z * 359
	grain = textureNoise(u, v, seed)
	alpha = 1.0
	level = light * (0.97 + 0.06 * grain)
	rgb = colors.get(m, (137, 136, 138))
	if m in Leaves:
		cluster = textureNoise(u // 3, v // 3, seed)
		if 0.68 * grain + 0.32 * cluster < 0.35:
			return rgb, 0.0
		if m == "azalea_leaves_flowered":
			rgb = (224, 147, 194) if cluster > 0.86 else colors.get("azalea_leaves", (90, 132, 58))
		level *= 0.71 + 0.38 * cluster + 0.31 * grain
	elif m == "glass" or m.endswith(("_glass", "_pane")):
		border = min(u, v, 15 - u, 15 - v) == 0
		stripe = (u - v) % 16 in (1, 2, 5)
		alpha = 0.72 if border else 0.39 if stripe else 0.16 if m in ("glass", "glass_pane") else 0.31
		if border or stripe:
			rgb = tuple(int(n * 0.58 + 102) for n in rgb)
	elif m in ("water", "flowing_water"):
		level *= 0.88 + 0.22 * textureNoise(u // 6, v, seed)
		alpha = 0.34
	elif m.endswith("_door"):
		level *= 0.68 if u % 5 == 0 or v in (0, 15) else 0.9 + 0.2 * textureNoise(u, 0, seed)
	elif m in ("short_grass", "fern"):
		level *= 0.74 + 0.35 * grain
	elif m == "grass_block":
		if face != 1 and (light == 0.58 or v < 12 - int(3 * textureNoise(u, 1, seed))):
			rgb = colors["dirt"]
		level *= 0.84 + 0.29 * grain
	elif m.endswith("_log"):
		axis = "xyz".index(dict(props).get("pillar_axis", "y"))
		if axis == face:
			ring = max(abs(u - 7.5), abs(v - 7.5))
			level *= 1.36 if ring % 3 > 1 else 1.04
		else:
			level *= 0.69 + 0.46 * textureNoise(v if axis == a else u, 0, seed) + 0.13 * grain
	elif m == "brick_block" or m.endswith(("_planks", "_bricks", "_tiles")):
		pitch = 4 if m.endswith("_planks") else 8
		if v % pitch == 0 or (u + 8 * (v // pitch % 2)) % 16 == 0:
			level *= 0.73
		else:
			level *= 0.9 + 0.17 * textureNoise(u // 6, v, seed)
	elif m in ("furnace", "smoker", "blast_furnace") and face != 1:
		side = (("west", "east"), (), ("north", "south"))[face][hit[face] - pos[face] > 0.5]
		if ("minecraft:cardinal_direction", side) in props:
			if 2 <= u <= 13 and (2 <= v <= 5 or 8 <= v <= 12):
				level *= 0.27 if m != "blast_furnace" or u % 3 else 0.74
			elif v in (0, 6, 14, 15) or u in (0, 15):
				level *= 0.69
		elif m == "smoker" and v % 5 < 2:
			level *= 0.6
	elif m == "barrel":
		axis = (1, 1, 2, 2, 0, 0)[dict(props)["facing_direction"]]
		if face == axis:
			level *= 0.57 if min(u, v, 15 - u, 15 - v) < 2 else 0.85 if u % 4 == 0 else 1.12
		else:
			if (u if axis == a else v) in (2, 3, 12, 13):
				rgb = (72, 66, 62)
			elif (v if axis == a else u) % 4 == 0:
				level *= 0.7
	elif m == "crafting_table":
		if face == 1 and (u in (1, 5, 10, 14) or v in (1, 5, 10, 14)):
			level *= 0.43
		elif face != 1 and (u < 3 or u > 12 or v in (0, 12, 15)):
			level *= 0.54
	elif m == "bookshelf" and face != 1:
		if v % 8 in (0, 7):
			rgb = colors["oak_planks"]
		else:
			rgb = ((135, 61, 41), (97, 124, 88), (197, 147, 65), (63, 91, 120))[
				int(textureNoise(u // 2, v // 8, seed) * 3.99)
			]
	elif m.endswith("_grate"):
		if u % 4 not in (0, 1) and v % 4 not in (0, 1):
			return rgb, 0.0
		level *= 0.78 if u % 4 == 1 or v % 4 == 1 else 1
	elif m in Lanterns:
		base = 1 if ("hanging", True) in props else 0
		if face != 1 and base + 1 < v < base + 10 and 3 < u < 12:
			rgb = (101, 241, 249) if m == "soul_lantern" else (255, 199, 99)
			level = 1.07
		else:
			level *= 0.68
	elif m == "ladder" and face != 1:
		if not (2 <= u <= 3 or 12 <= u <= 13 or 2 < u < 13 and v % 4 < 2):
			return rgb, 0.0
	elif m in ("sea_lantern", "glowstone") or m.endswith("_froglight"):
		level = 1.09
	elif m.endswith("_bulb") and ("lit", True) in props and 2 < u < 13 and 2 < v < 13:
		rgb = (255, 188, 98)
		level = 1.09
	r, g, b = rgb
	return (min(255, r * level), min(255, g * level), min(255, b * level)), alpha
