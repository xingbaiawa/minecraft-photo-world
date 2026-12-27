"""生成各立面、楼层切片和等轴测预览。"""

import zlib
from functools import lru_cache
from struct import pack

from materials import BlockColors

PreviewColors = dict(
	BlockColors, fern="56803b", lectern="a47845", flower_pot="99563f", smoker="6b5950",
)


def WritePNG(path, w, h, data):
	"""将 RGB 像素写入无依赖 PNG 文件。"""
	def pngChunk(t, b):
		return pack(">I", len(b)) + t + b + pack(">I", zlib.crc32(t + b))

	path.write_bytes(
		bytes.fromhex("89504e470d0a1a0a")
		+ pngChunk(b"IHDR", pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
		+ pngChunk(b"IDAT", zlib.compress(data))
		+ pngChunk(b"IEND", b"")
	)


def RenderViews(folder, name, blocks, bounds, plan):
	"""输出正立面、楼层切片和等轴测预览。"""
	colors = {**PreviewColors, **plan.get("colors", {})}
	(a, b, c), (d, e, f) = bounds

	@lru_cache(8192)
	def pixelColor(key, depth, size):
		color = bytes.fromhex(colors.get(key, "f251bc"))
		if len(color) != 3:
			raise ValueError("RGB 颜色应为六位十六进制数")
		level = max(0.63, 1 - 0.028 * depth)
		return bytes(int(v * level) for v in color) * size

	def drawView(label, width, height, coords):
		unit = min(24, 1100 / max(width, height))
		size = max(1, int(unit))
		if unit < 1:
			width = int((width - 1) * unit) + 1
			height = int((height - 1) * unit) + 1
		# 先按方块投影做深度比较，最后才放大像素。
		pixels = [None] * (width * height)
		for x, y, depth, key in coords:
			if unit < 1:
				x, y = int(x * unit), int(y * unit)
			i = y * width + x
			if pixels[i] is None or depth < pixels[i][0]:
				pixels[i] = depth, key
		bg = bytes.fromhex("dae7ed") * size
		buf = bytearray()
		for start in range(0, len(pixels), width):
			row = bytearray(1)
			for item in pixels[start : start + width]:
				if item is None:
					row.extend(bg)
				else:
					depth, key = item
					row.extend(pixelColor(key, min(depth, 14), size))
			buf.extend(row * size)
		WritePNG(folder / (name + "." + label + ".png"), width * size, height * size, buf)

	width, height, length = d - a + 1, e - b + 1, f - c + 1
	drawView("front", width, height, ((x - a, e - y, z - c, v[0]) for (x, y, z), v in blocks.items()))
	drawView("back", width, height, ((d - x, e - y, f - z, v[0]) for (x, y, z), v in blocks.items()))
	drawView("left", length, height, ((f - z, e - y, x - a, v[0]) for (x, y, z), v in blocks.items()))
	drawView("right", length, height, ((z - c, e - y, d - x, v[0]) for (x, y, z), v in blocks.items()))
	cuts = plan.get("cuts", [])
	for cut in cuts:
		if type(cut) != int or not b <= cut <= e:
			raise ValueError("楼层切片高度无效")
	for cut in dict.fromkeys([e, *cuts]):
		drawView(
			"top" if cut == e else "floor" + str(cut),
			width,
			length,
			((x - a, z - c, cut - y, v[0]) for (x, y, z), v in blocks.items() if y <= cut),
		)
	drawIsometric(folder / (name + ".iso.png"), blocks, bounds, colors)


def drawIsometric(path, blocks, bounds, colors):
	(a, b, c), (d, e, f) = bounds
	# 从 (+X, +Y, -Z) 看向建筑，按深度由远到近绘制。
	u = max(1, min(12, 1200 // (2 * (d - a + f - c + 2) + 4), 1000 // (d - a + f - c + 2 * (e - b) + 6)))
	w = (2 * (d - a + f - c) + 8) * u
	h = (d - a + f - c + 2 * (e - b) + 8) * u
	if w * h > 8000000:
		return
	canvas = [bytearray(bytes.fromhex("e8f0f4") * w) for _ in range(h)]

	@lru_cache(2048)
	def faceColors(name):
		top = bytes.fromhex(colors.get(name, "f251bc"))
		return top, bytes(int(v * 0.89) for v in top), bytes(int(v * 0.68) for v in top)

	for x, y, z in sorted(blocks, key=lambda p: p[0] + p[1] - p[2]):
		if (x + 1, y, z) in blocks and (x, y + 1, z) in blocks and (x, y, z - 1) in blocks:
			continue
		color, left, right = faceColors(blocks[x, y, z][0])
		X = (4 + 2 * (x - a + z - c)) * u
		Y = (4 + x - a + f - z + 2 * (e - y)) * u
		for side, rgb in ((-1, left), (1, right)):
			for i in range(2 * u):
				j = X + i if side == 1 else X - 1 - i
				q = Y + u - 1 - i // 2
				for row in range(q + 1, q + 1 + 2 * u):
					canvas[row][3 * j : 3 * j + 3] = rgb
				for row in range(Y - u + i // 2, q + 1):
					canvas[row][3 * j : 3 * j + 3] = color
	WritePNG(path, w, h, b"".join(bytes(1) + r for r in canvas))
