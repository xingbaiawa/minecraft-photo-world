"""在 D65 白点下比较 sRGB 色样。"""

from functools import lru_cache
from math import atan2, cos, degrees, exp, hypot, radians, sin, sqrt

from plan_io import Check


def linearChannel(n):
	v = n / 255
	return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def LabColor(rgb):
	"""将 sRGB 色样转换到 D65 CIELAB。"""
	return labSample(*rgb)


@lru_cache(4096)
def labSample(red, green, blue):
	r, g, b = map(linearChannel, (red, green, blue))

	def transform(v):
		return v ** (1 / 3) if v > 216 / 24389 else (24389 / 27 * v + 16) / 116

	x = transform((0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047)
	y = transform(0.2126729 * r + 0.7151522 * g + 0.0721750 * b)
	z = transform((0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883)
	return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def ColorDistance(first, second):
	"""CIEDE2000，明度、色度和色相系数均为 1。"""
	l1, a1, b1 = first
	l2, a2, b2 = second

	def factor(c):
		return sqrt(c ** 7 / (c ** 7 + 25 ** 7))

	g = (1 - factor((hypot(a1, b1) + hypot(a2, b2)) / 2)) / 2
	a1 *= 1 + g
	a2 *= 1 + g
	c1, c2 = hypot(a1, b1), hypot(a2, b2)
	h1, h2 = degrees(atan2(b1, a1)) % 360, degrees(atan2(b2, a2)) % 360
	dh, h = h2 - h1, (h1 + h2) / 2
	if not c1 * c2:
		dh, h = 0, h1 + h2
	elif abs(dh) > 180 + 1e-12:
		dh += 360 if dh < 0 else -360
		h += 180 if h < 180 else -180
	l, c = (l1 + l2) / 2, (c1 + c2) / 2
	t = (
		1 - 0.17 * cos(radians(h - 30)) + 0.24 * cos(radians(2 * h))
		+ 0.32 * cos(radians(3 * h + 6)) - 0.20 * cos(radians(4 * h - 63))
	)
	rotation = -2 * factor(c) * sin(radians(60 * exp(-((h - 275) / 25) ** 2)))
	dl = (l2 - l1) / (1 + 0.015 * (l - 50) ** 2 / sqrt(20 + (l - 50) ** 2))
	dc = (c2 - c1) / (1 + 0.045 * c)
	hue = 2 * sqrt(c1 * c2) * sin(radians(dh / 2)) / (1 + 0.015 * c * t)
	return sqrt(dl * dl + dc * dc + hue * hue + rotation * dc * hue)


def RankColors(row, surface, registry):
	"""候选仅来自外形判断或定向色卡。近似预览色不参与材质投票。"""
	def summary(rgb):
		l, a, b = LabColor(rgb)
		return {"lab": [round(v, 3) for v in (l, a, b)], "chroma": round(hypot(a, b), 3)}

	row["color"] = summary(row["rgb"])
	check = row.get("light_check", {})
	rgb = row["rgb"] if row.get("light") == "lit" else check.get("corrected")
	if not rgb or min(rgb) < 16 or max(rgb) >= 250:
		return
	card = surface.get("swatches", {})
	Check(isinstance(card, dict), "色卡应按方块名填写")
	names = set(card)
	for block in [row.get("block"), *row.get("alternatives", [])]:
		if block:
			name = block if isinstance(block, str) else block["name"]
			names.add(name.split("@")[0].removeprefix("minecraft:"))
	sample = LabColor(rgb)
	comparison = []
	for name in sorted(names):
		Check(name in registry, f"色卡方块无效 {name}")
		value = card.get(name)
		if isinstance(value, dict):
			value = value.get(row.get("face"), value.get("default"))
		proxy = value is None
		if proxy:
			value = list(bytes.fromhex(registry[name]["color"]))
		Check(isinstance(value, list) and len(value) == 3 and all(type(v) is int and 0 <= v <= 255 for v in value),
			"色卡需要三个 0 到 255 的整数")
		candidate = LabColor(value)
		comparison.append({
			"name": name, "preview": proxy, "delta_e00": round(ColorDistance(sample, candidate), 3),
			"delta_l": round(sample[0] - candidate[0], 3),
		})
	row["color"].update(
		compared_rgb=rgb, candidates=sorted(comparison, key=lambda r: r["delta_e00"])[:12],
	)
