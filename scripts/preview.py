"""生成各立面、楼层切片和等轴测预览。"""

import zlib
from struct import pack

from materials import BlockColors

PreviewColors = {
	"air": "ffffff",
	"stone": "858581",
	"stone_bricks": "82817d",
	"cobblestone": "696964",
	"brick_block": "ae5945",
	"white_concrete": "e7e6dd",
	"oak_planks": "c29962",
	"spruce_planks": "825333",
	"dark_oak_planks": "503522",
	"glass": "8fcadd",
	"glass_pane": "94cbdb",
	"bookshelf": "a27447",
	"glowstone": "ffd16b",
	"sea_lantern": "dcfff4",
	"deepslate_tiles": "373640",
	"blackstone": "28242c",
	"red_terracotta": "a34632",
	"sandstone": "e2cd94",
	"gold_block": "efc438",
	"dirt": "896143",
	"polished_andesite": "939496",
	"iron_block": "c9ced1",
	"obsidian": "251f32",
	"grass_block": "729349",
	"red_wool": "b13228",
	"white_wool": "efefeb",
	"blue_wool": "384d99",
	"oak_stairs": "b3874c",
	"spruce_stairs": "775134",
	"stone_brick_stairs": "777675",
	"dark_oak_stairs": "51351f",
	"oak_log": "735237",
	"spruce_log": "493427",
	"light_blue_stained_glass": "69b5d3",
}
for k, v in zip(
	[
		"white",
		"orange",
		"magenta",
		"light_blue",
		"yellow",
		"lime",
		"pink",
		"gray",
		"light_gray",
		"cyan",
		"purple",
		"blue",
		"brown",
		"green",
		"red",
		"black",
	],
	[
		"e7e6dd",
		"df710b",
		"af32a4",
		"2894ca",
		"edb41d",
		"61a51b",
		"d76992",
		"424549",
		"8b8b85",
		"167780",
		"66219b",
		"31429b",
		"6a422a",
		"456225",
		"a93527",
		"17171d",
	],
):
	PreviewColors[k + "_concrete"] = v

PreviewColors.update(BlockColors)


def WritePNG(path, w, h, data):
	def pngChunk(t, b):
		return pack(">I", len(b)) + t + b + pack(">I", zlib.crc32(t + b))

	path.write_bytes(
		bytes.fromhex("89504e470d0a1a0a")
		+ pngChunk(b"IHDR", pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
		+ pngChunk(b"IDAT", zlib.compress(data))
		+ pngChunk(b"IEND", b"")
	)


def RenderViews(folder, name, blocks, bounds, plan):
	colors = {**PreviewColors, **plan.get("colors", {})}
	(a, b, c), (d, e, f) = bounds

	def drawView(label, w, h, coords):
		unit = min(24, 1100 / max(w, h))
		if unit >= 1:
			unit = int(unit)
		pixels = {}
		for x, y, depth, key in coords:
			p = (int(x * unit), int(y * unit))
			if p not in pixels or depth < pixels[p][0]:
				pixels[p] = depth, key
		size = max(1, int(unit))
		if unit >= 1:
			# 大图缩小，小图按整数倍放大。
			unit = size
		else:
			w, h = int((w - 1) * unit) + 1, int((h - 1) * unit) + 1
		bg = bytes.fromhex("dae7ed")
		buf = bytearray()
		for y in range(h):
			row = bytearray()
			for x in range(w):
				item = pixels.get((x * size, y * size))
				if not item:
					row.extend(bg * size)
					continue
				dep, key = item
				col = bytes.fromhex(colors.get(key, "f251bc"))
				if len(col) != 3:
					raise ValueError("RGB 颜色应为六位十六进制数")
				rgb = bytes(int(v * max(0.63, 1 - 0.028 * dep)) for v in col)
				row.extend(rgb * size)
			buf.extend((bytes(1) + row) * size)
		WritePNG(folder / (name + "." + label + ".png"), w * size, h * size, buf)

	for label, width, projection in [
		("front", d - a + 1, lambda x, y, z: (x - a, e - y, z - c)),
		("back", d - a + 1, lambda x, y, z: (d - x, e - y, f - z)),
		("left", f - c + 1, lambda x, y, z: (f - z, e - y, x - a)),
		("right", f - c + 1, lambda x, y, z: (z - c, e - y, d - x)),
	]:
		drawView(label, width, e - b + 1, ((*projection(*pos), v[0]) for pos, v in blocks.items()))
	for cut in [e] + plan.get("cuts", []):
		if type(cut) != int or not b <= cut <= e:
			raise ValueError("楼层切片高度无效")
		drawView(
			"top" if cut == e else "floor" + str(cut),
			d - a + 1,
			f - c + 1,
			((x - a, z - c, cut - y, v[0]) for (x, y, z), v in blocks.items() if y <= cut),
		)
	# 从 (+X, +Y, -Z) 看向建筑，按深度由远到近绘制。
	u = max(1, min(12, 1200 // (2 * (d - a + f - c + 2) + 4), 1000 // (d - a + f - c + 2 * (e - b) + 6)))
	w = (2 * (d - a + f - c) + 8) * u
	h = (d - a + f - c + 2 * (e - b) + 8) * u
	if w * h > 8000000:
		return
	canvas = [bytearray(bytes.fromhex("e8f0f4") * w) for _ in range(h)]
	for x, y, z in sorted(blocks, key=lambda p: p[0] + p[1] - p[2]):
		if (x + 1, y, z) in blocks and (x, y + 1, z) in blocks and (x, y, z - 1) in blocks:
			continue
		color = bytes.fromhex(colors.get(blocks[x, y, z][0], "f251bc"))
		X = (4 + 2 * (x - a + z - c)) * u
		Y = (4 + x - a + f - z + 2 * (e - y)) * u
		for side, k in ((-1, 0.89), (1, 0.68)):
			rgb = bytes(int(v * k) for v in color)
			for i in range(2 * u):
				j = X + i if side == 1 else X - 1 - i
				q = Y + u - 1 - i // 2
				for row in range(q + 1, q + 1 + 2 * u):
					canvas[row][3 * j : 3 * j + 3] = rgb
				for row in range(Y - u + i // 2, q + 1):
					canvas[row][3 * j : 3 * j + 3] = color
	WritePNG(folder / (name + ".iso.png"), w, h, b"".join(bytes(1) + r for r in canvas))


# 兼容旧方案脚本的导入名。
COLORS = PreviewColors
