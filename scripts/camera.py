"""按指定机位渲染方案或存档的透视图。"""

import argparse
import math
import sys
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from archive import ReadMCWorld
from camera_scene import BlockVolume, NewBlockVolume
from materials import FlowerColors
from plan_io import Check, ReadJSON
from pose import HorizontalSign, ImageFrame, OrthoWidth
from preview import PreviewColors, WritePNG
from registry import IsHalfSlab, Lanterns
from texture import HitBoxes, NewConnectionLookup, NewSunlight, SampleTexture, ShapeBoxes


def NewRayTracer(blocks, config):
	"""采样点和预览共用同一条射线，按实际碰撞盒处理半砖等非整格方块。"""
	w, h = config.get("size", [800, 450])
	Check(type(w) is int and type(h) is int and w > 0 and h > 0, "图像尺寸无效")
	center = config["eye"]
	yaw = math.radians(config["yaw"])
	pitch = math.radians(config["down"])
	sy, cy, sp, cp = math.sin(yaw), math.cos(yaw), math.sin(pitch), math.cos(pitch)
	flip = HorizontalSign(config)
	span = OrthoWidth(config)
	cx, cy0, cr, sr = ImageFrame(dict(config, size=[w, h]))
	if span:
		focal = w / span
		axis = sy * cp, -sp, cy * cp
	else:
		angle = config["hfov"]
		Check(1 < angle < 178, "水平视场角无效")
		focal = 0.5 * w / math.tan(math.radians(angle / 2))
	X0, Y0, Z0 = center
	far = config.get("far", 450)
	Check(0 < far <= 2048, "视距超出范围")
	Check(all(math.isfinite(a) for a in (X0, Y0, Z0, sy, cy, sp, cp)), "相机参数包含非有限值")
	ox, oy, oz = map(math.floor, center)
	dense = isinstance(blocks, BlockVolume)
	if dense:
		lowX, lowY, lowZ = blocks.low
		highX, highY, highZ = blocks.high
		width, layer = blocks.width, blocks.layer
		cells, palette = blocks.cells, blocks.palette
		origin = ox - lowX + (oy - lowY) * layer + (oz - lowZ) * width
		inside = lowX <= ox <= highX and lowY <= oy <= highY and lowZ <= oz <= highZ
	else:
		origin = width = layer = 0
	getBlock = blocks.get
	getConnections = NewConnectionLookup(blocks)

	def trace(px, py, layers=None):
		u, v = (px - cx) / focal, (py - cy0) / focal
		if sr:
			u, v = u * cr + v * sr, v * cr - u * sr
		u *= flip
		if span:
			# 正交图每个像素有独立的射线起点，深度从相机平面计算。
			dx, dy, dz = axis
			eye = (X0 + u * cy - v * sy * sp, Y0 - v * cp, Z0 - u * sy - v * cy * sp)
			x, y, z = map(math.floor, eye)
		else:
			eye = center
			dy = -sp - v * cp
			forward = cp - v * sp
			dx, dz = forward * sy + u * cy, forward * cy - u * sy
			x, y, z = ox, oy, oz
		X, Y, Z = eye
		i = 1 if dx > 0 else -1
		j = 1 if dy > 0 else -1
		k = 1 if dz > 0 else -1
		a = abs(1 / dx) if dx else 1e30
		b = abs(1 / dy) if dy else 1e30
		c = abs(1 / dz) if dz else 1e30
		# 从选区入口前一小段开始步进，保留原始射线深度和第一层薄片。
		if dense and (span or not inside):
			near, stop = 0, far
			for p, delta, lo, hi in (
				(X, dx, lowX, highX), (Y, dy, lowY, highY), (Z, dz, lowZ, highZ)
			):
				if not delta:
					if p < lo or p >= hi + 1:
						return None
					continue
				start, end = (lo - p) / delta, (hi + 1 - p) / delta
				if delta < 0:
					start, end = end, start
				if start > near:
					near = start
				if end < stop:
					stop = end
				if near > stop:
					return None
			if near > 1e-5:
				t0 = near - 1e-5
				x, y, z = math.floor(X + dx * t0), math.floor(Y + dy * t0), math.floor(Z + dz * t0)
		tx = (x + 1 - X if i > 0 else X - x) * a
		ty = (y + 1 - Y if j > 0 else Y - y) * b
		tz = (z + 1 - Z if k > 0 else Z - z) * c
		idx, stepY, stepZ = origin, layer * j, width * k
		if dense:
			endX = highX + 1 if i > 0 else lowX - 1
			endY = highY + 1 if j > 0 else lowY - 1
			endZ = highZ + 1 if k > 0 else lowZ - 1
		inBounds = dense and inside
		if dense and (span or not inside):
			idx = x - lowX + (y - lowY) * layer + (z - lowZ) * width
			inBounds = lowX <= x <= highX and lowY <= y <= highY and lowZ <= z <= highZ
		while True:
			if tx < ty and tx < tz:
				t = tx
				tx += a
				x += i
				idx += i
				light = 0.69
			elif ty < tz:
				t = ty
				ty += b
				y += j
				idx += stepY
				light = 1 if j < 0 else 0.58
			else:
				t = tz
				tz += c
				z += k
				idx += stepZ
				light = 0.84
			if t > far:
				return None
			if dense:
				if x == endX or y == endY or z == endZ:
					return None
				if not inBounds:
					if not (lowX <= x <= highX and lowY <= y <= highY and lowZ <= z <= highZ):
						continue
					inBounds = True
				key = cells[idx]
				if not key:
					continue
				block = palette[key]
			else:
				block = getBlock((x, y, z))
				if not block:
					continue
			m, props = block
			if m in ("barrier", "structure_void") or m.startswith("light_block"):
				continue
			if m in FlowerColors:
				# 花草用两张交叉面，空隙继续向后取样。
				hits = []
				for sign in (-1, 1):
					denom = dx + sign * dz
					if not denom:
						continue
					hit = (x + 0.5 - X + sign * (z + 0.5 - Z)) / denom
					if t - 1e-9 <= hit < min(tx, ty, tz):
						u = abs(X + dx * hit - x - 0.5)
						v = Y + dy * hit - y
						if m in ("short_grass", "fern"):
							blade = abs((u * 8 + v * 0.6) % 1 - 0.5)
							if 0 <= v < (0.92 if m == "fern" else 0.72) - u * 0.75 and blade < 0.46 - v * 0.32:
								hits.append(hit)
						elif (
							v <= 0.54
							and u < 0.07
							or 0.44 <= v <= 0.81
							and u < 0.22
							or 0.16 <= v <= 0.43
							and abs(v - u - 0.13) < 0.09
						):
							hits.append(hit)
				if not hits:
					continue
				t = min(hits)
			elif m.endswith(("_bars", "_pane", "_fence")):
				boxes = getConnections((x, y, z), m)
				result = HitBoxes((x, y, z), boxes, eye, (dx, dy, dz), t, min(tx, ty, tz))
				if not result:
					continue
				t, light = result
			elif m in Lanterns or m == "ladder" or m.endswith(("_chain", "_wall", "trapdoor", "_door", "_pressure_plate")):
				boxes = ShapeBoxes(m, props)
				result = HitBoxes((x, y, z), boxes, eye, (dx, dy, dz), t, min(tx, ty, tz))
				if not result:
					continue
				t, light = result
			elif m.endswith("_stairs"):
				props = dict(props)
				direction = props.get("weirdo_direction", 0)
				O, V, base = (X, dx, x) if direction < 2 else (Z, dz, z)
				high = direction in (0, 2)
				upper = props.get("upside_down_bit", False)
				if (Y + dy * t - y >= 0.5) != upper and (O + V * t - base >= 0.5) != high:
					end = min(tx, ty, tz)
					vert = (y + 0.5 - Y) / dy if dy else -1
					hor = (base + 0.5 - O) / V if V else -1
					if t <= vert < end and not t <= hor < vert:
						t = vert
						light = 1 if j < 0 else 0.58
					elif not t <= hor < end:
						continue
					else:
						t = hor
						light = 0.69 if direction < 2 else 0.84
			elif m.endswith("_carpet"):
				if Y + dy * t - y > 0.0625:
					hit = (y + 0.0625 - Y) / dy if dy else -1
					if not t <= hit < min(tx, ty, tz):
						continue
					t = hit
					light = 1
			elif IsHalfSlab(m):
				top = ("minecraft:vertical_half", "top") in props
				if (Y + dy * t - y >= 0.5) != top:
					hit = (y + 0.5 - Y) / dy if dy else -1
					if not t <= hit < min(tx, ty, tz):
						continue
					t = hit
					light = 1 if j < 0 else 0.58
			if t > far:
				return None
			if layers is not None and not layers(
				m, props, (x, y, z), (X + t * dx, Y + t * dy, Z + t * dz), light, t
			):
				continue
			return m, t, (x, y, z), light

	return trace


def RenderCamera(blocks, config, target, colors=None, rows=None):
	"""按透视或正交相机生成带材质的 PNG 预览。"""
	colors = {**PreviewColors, **(colors or {}), **config.get("colors", {})}
	trace = NewRayTracer(blocks, config)
	w, h = config.get("size", [800, 450])
	Check(w * h <= 9000000 and max(w, h) <= 8192, "预览图不能超过 900 万像素，单边不超过 8192 像素")
	ss = config.get("samples", 1)
	Check(type(ss) is int and ss in (1, 2, 3), "每轴采样数只能为 1、2 或 3")
	sky = bytes.fromhex("d1dee9")
	pixels = bytearray()
	cache = {}
	cx, cy, cr, sr = ImageFrame(dict(config, size=[w, h]))
	pitch = math.radians(config["down"])
	eyeY = config["eye"][1]
	span = OrthoWidth(config)
	field = span if span else 2 * math.tan(math.radians(config["hfov"]) / 2)
	verticalStep = math.cos(pitch) * field / w
	verticalAxis = math.sin(pitch)

	def shade(hit, px, py):
		if hit is None:
			return sky
		m, t, pos, light = hit
		if m in FlowerColors and m not in ("short_grass", "fern"):
			y = eyeY - verticalAxis * t - ((py - cy) * cr - (px - cx) * sr) * verticalStep * (1 if span else t)
			if y - pos[1] < 0.44:
				m = "grass_block"
		key = (m, light, int(t // 8))
		if key not in cache:
			rgb = bytes.fromhex(colors.get(m, "89888a"))
			Check(len(rgb) == 3, "RGB 颜色应为六位十六进制数")
			haze = min(0.33, int(t // 8) * 8 * 0.0007)
			cache[key] = bytes(int(s * haze + r * light * (1 - haze)) for r, s in zip(rgb, sky))
		return cache[key]

	detailed = config.get("textured", True)
	sunlight = NewSunlight(blocks, config) if detailed else None
	palette = {m: bytes.fromhex(rgb) for m, rgb in colors.items()} if detailed else {}
	Check(all(len(rgb) == 3 for rgb in palette.values()), "RGB 颜色应为六位十六进制数")

	def pixelAt(px, py):
		if not detailed:
			return shade(trace(px, py), px, py)
		red = green = blue = 0.0
		weight = 1.0

		def blend(m, props, pos, hit, light, t):
			nonlocal weight, red, green, blue
			if m in FlowerColors and m not in ("short_grass", "fern") and hit[1] - pos[1] < 0.44:
				m = "grass_block"
			rgb, alpha = SampleTexture(m, props, pos, hit, light, palette)
			if not alpha:
				return False
			haze = min(0.33, t * 0.0007)
			scale = alpha * weight
			if sunlight and m not in Lanterns and m not in ("glowstone", "sea_lantern"):
				scale *= sunlight(pos)
			red += scale * (sky[0] * haze + rgb[0] * (1 - haze))
			green += scale * (sky[1] * haze + rgb[1] * (1 - haze))
			blue += scale * (sky[2] * haze + rgb[2] * (1 - haze))
			weight *= 1 - alpha
			return weight < 0.012

		trace(px, py, blend)
		if weight == 1:
			return sky
		return round(red + weight * sky[0]), round(green + weight * sky[1]), round(blue + weight * sky[2])

	offsets = [((a + 0.5) / ss, (b + 0.5) / ss) for a in range(ss) for b in range(ss)]
	for row in range(*rows) if rows else range(h):
		pixels.append(0)
		for col in range(w):
			if ss == 1:
				pixels.extend(pixelAt(col + 0.5, row + 0.5))
			else:
				samples = [pixelAt(col + x, row + y) for x, y in offsets]
				pixels.extend(round(sum(c) / len(samples)) for c in zip(*samples))
	if target is None:
		return pixels
	WritePNG(target, w, h, pixels)


# 兼容旧方案脚本的导入名。
render_camera = RenderCamera


def alignBlocks(blocks, cfg):
	# 坐标换轴时，原木轴向和踏步高边也要跟着旋转。
	align = cfg["alignment"]
	sx, sz = align.get("sign", [1, 1])
	a, b, c = align.get("offset", [0, 0, 0])
	Check(sx in (1, -1) and sz in (1, -1), "轴方向只能为 1 或 -1")
	flip = align.get("swap_xz", False)

	def mapPos(pos):
		x, y, z = pos
		if cfg.get("inverse", False):
			x, y, z = (x - a) * sx, y - b, (z - c) * sz
			return (z, y, x) if flip else (x, y, z)
		return ((z if flip else x) * sx + a, y + b, (x if flip else z) * sz + c)

	def mapState(item):
		name, states = item
		if flip and "pillar_axis" in dict(states):
			props = dict(states)
			props["pillar_axis"] = {"x": "z", "z": "x", "y": "y"}[props["pillar_axis"]]
			return name, tuple(sorted(props.items()))
		if name.endswith("_stairs") and "weirdo_direction" in dict(states):
			props = dict(states)
			direction = props["weirdo_direction"]
			if direction in range(4):
				delta = [(1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)]
				v = tuple(i - j for i, j in zip(mapPos(delta[direction]), mapPos((0, 0, 0))))
				props["weirdo_direction"] = delta.index(v)
				return name, tuple(sorted(props.items()))
		return item

	return {mapPos(p): mapState(m) for p, m in blocks.items()}


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("source", type=Path)
	parser.add_argument("camera", type=Path)
	parser.add_argument("png", type=Path)
	args = parser.parse_args()
	cfg = ReadJSON(args.camera)
	colors = {}
	if args.source.suffix.lower() == ".mcworld":
		blocks, _ = ReadMCWorld(args.source)
	else:
		from build_task import CompilePlan

		plan = ReadJSON(args.source)
		blocks = CompilePlan(plan)
		colors = plan.get("colors", {})
	if "alignment" in cfg:
		blocks = alignBlocks(blocks, cfg)
	bounds = [tuple(fn(p[i] for p in blocks) for i in range(3)) for fn in (min, max)]
	RenderCamera(NewBlockVolume(blocks, bounds), cfg, args.png, colors)


if __name__ == "__main__":
	main()
