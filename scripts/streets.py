"""按路面标高和临街方向生成信号灯、过街标线、路灯与站亭。"""

from plan_io import Check, IsNumberList

normals = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
opposite = {"north": "south", "south": "north", "east": "west", "west": "east"}


def number(p, key, default, low, high):
	n = p.get(key, default)
	Check(type(n) is int and low <= n <= high, f"{key} 应为 {low} 到 {high} 之间的整数")
	return n


class StreetFrame:
	"""保存单个街道设施的方向和局部尺寸。"""

	"""局部三轴依次朝向正视图右侧、上方和观察者。"""

	def __init__(self, part):
		pos = part.get("pos")
		Check(IsNumberList(pos, 3) and all(type(v) is int for v in pos), "街道设施需要整数坐标 pos")
		self.x, self.y, self.z = pos
		self.front = part.get("front")
		Check(self.front in normals, "街道设施需要指定正面方向")
		self.dx, self.dz = normals[self.front]

	def point(self, u, h, d):
		return [self.x - u * self.dz + d * self.dx, self.y + h, self.z + u * self.dx + d * self.dz]

	def box(self, block, start, end=None):
		return {"from": self.point(*start), "to": self.point(*(end or start)), "block": block}


def trafficLight(p, frame):
	"""杆底为原点，灯箱下沿与路面之间留出 clearance 格。"""
	style = p.get("layout", "vertical")
	Check(style in ("vertical", "horizontal", "pedestrian"), "信号灯排列方式无效")
	flat = style == "horizontal"
	colors = ["red", "green"] if style == "pedestrian" else ["red", "yellow", "green"]
	active = p.get("active", "unknown")
	Check(active in [*colors, "off", "unknown"], "信号灯颜色与排列方式不匹配")
	reverse = p.get("reverse", False)
	Check(type(reverse) is bool and (flat or not reverse), "仅横向信号灯可反转排列")
	if reverse:
		colors.reverse()
	arm = number(p, "arm", 0, -32, 32)
	base = number(p, "clearance", 2 if style == "pedestrian" else 5 if arm else 3, 1, 48)
	compact = p.get("compact", False)
	Check(type(compact) is bool, "紧凑灯箱标记应为布尔值")
	margin = 0 if compact else 1
	radius = margin + int(flat)
	top = base + (1 if flat else len(colors)) + margin
	body = p.get("frame", "black_concrete")
	pole = p.get("pole", "polished_blackstone_wall")
	box = frame.box
	yield box(p.get("base", "polished_andesite"), (0, 0, 0))
	if arm:
		Check(abs(arm) > radius + int(compact), "悬臂应伸至灯箱中心，立杆需位于灯箱外侧")
		yield box(pole, (0, 1, 0), (0, top - 1, 0))
		yield box(p.get("beam", "gray_concrete"), (0, top, 0), (arm, top, 0))
	elif base > 1:
		yield box(pole, (0, 1, 0), (0, base - 1, 0))
	yield box(body, (arm - radius, base, 0), (arm + radius, top, 0))
	yield box(body, (arm - radius + margin, base + margin, -1), (arm + radius - margin, top - 1, -1))
	yield box(p.get("visor", "polished_blackstone_slab@bottom"),
		(arm - radius, top, 1), (arm + radius, top, 1))
	if compact:
		# 用竖直活板门贴住两端，避免光源直接露在侧面。
		for side in (-1, 1):
			u = arm + side * (radius + 1)
			normal = (-side * frame.dz, side * frame.dx)
			direction = ((1, 0), (-1, 0), (0, 1), (0, -1)).index(normal)
			panel = {"name": "dark_oak_trapdoor", "states": {"direction": direction, "open_bit": True}}
			yield box(panel, (u, base, 0), (u, top - 1, 0))
	# 常亮光源藏在所选灯片背后，关灯时不放置光源。
	sources = {"red": "shroomlight", "yellow": "ochre_froglight", "green": "verdant_froglight"}
	for i, color in enumerate(colors):
		u = arm + i - 1 if flat else arm
		h = base + margin if flat else top - 1 - i
		tint = "lime" if color == "green" else color
		if color == active:
			yield box(p.get("light", sources[color]), (u, h, 0))
			glass = tint + "_stained_glass"
		elif active == "unknown":
			glass = tint + "_concrete"
		else:
			glass = "black_stained_glass"
		yield box(glass, (u, h, 1))


def crossing(p, frame):
	"""从近侧左端开始，标线沿行车方向延伸，停止线仅覆盖驶入车道。"""
	width = number(p, "width", None, 3, 128)
	length = number(p, "length", 4, 1, 32)
	stripe = number(p, "stripe_width", 1, 1, width)
	gap = number(p, "gap", 1, 1, width)
	period = stripe + gap
	count = (width + gap) // period
	Check(count >= 2, "过街标线至少需要两条")
	first = (width + gap - count * period) // 2
	paint = p.get("stripe", "white_concrete")
	for i in range(count):
		u = first + i * period
		yield frame.box(paint, (u, 0, 0), (u + stripe - 1, 0, 1 - length))
	if "stop" in p:
		span = p["stop"]
		Check(IsNumberList(span, 2) and all(type(n) is int for n in span)
			and 0 <= span[0] <= span[1] < width, "停止线应落在驶入车道内")
		d = number(p, "setback", 2, 1, 16)
		yield frame.box(paint, (span[0], 0, d), (span[1], 0, d))


def streetLamp(p, frame):
	height = number(p, "height", 7, 4, 32)
	reach = number(p, "reach", 2, 1, 10)
	box = frame.box
	yield box(p.get("base", "polished_andesite"), (0, 0, 0))
	yield box(p.get("pole", "polished_blackstone_wall"), (0, 1, 0), (0, height - 2, 0))
	yield box(p.get("beam", "polished_blackstone_slab@bottom"), (0, height - 1, 0), (0, height - 1, reach))
	yield box(p.get("light", "sea_lantern"), (0, height - 2, reach))


def busStop(p, frame):
	"""站亭背墙为原点所在平面，座椅朝向上车侧，前沿下方留空。"""
	width = number(p, "width", 9, 6, 32)
	depth = number(p, "depth", 4, 3, 8)
	height = number(p, "height", 5, 4, 12)
	edge, top = width - 1, height - 1
	post = p.get("pole", "gray_concrete")
	box = frame.box
	for i in (0, edge):
		yield box(post, (i, 0, 0), (i, top - 1, 0))
		yield box(post, (i, top - 1, 1), (i, top - 1, depth - 1))
	yield box(p.get("glass", "light_blue_stained_glass_pane"), (1, 0, 0), (edge - 1, top - 1, 0))
	yield box(p.get("cover", "smooth_stone_slab@bottom"), (0, top, 0), (edge, top, depth - 1))
	yield box(p.get("trim", "cyan_concrete"), (0, top, depth - 1), (edge, top, depth - 1))
	yield box(p.get("light", "sea_lantern"), (edge // 2, top, depth - 2))
	yield box(p.get("seat", "spruce_stairs@" + opposite[frame.front]), (1, 0, 1), (edge // 2, 0, 1))
	yield box(p.get("panel", "white_concrete"), (edge - 1, 1, 0), (edge - 1, top - 1, 0))


StreetFeatures = {
	"traffic_light": trafficLight,
	"crosswalk": crossing,
	"street_lamp": streetLamp,
	"bus_stop": busStop,
}


def ExpandStreet(part):
	"""展开信号灯、过街设施和站亭图元。"""
	return StreetFeatures[part["type"]](part, StreetFrame(part))
