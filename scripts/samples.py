"""按标注读取无交错 PNG 的局部色样。"""

from statistics import median
from struct import unpack
import zlib

from plan_io import Check


def imageRows(path):
	with path.open("rb") as source:
		Check(source.read(8) == b"\x89PNG\r\n\x1a\n", "自动取色需要 PNG 原图")
		header = None
		decoder = zlib.decompressobj()
		pending = bytearray()
		left = 0
		while True:
			size, tag = unpack(">I4s", source.read(8))
			Check(size <= 64 << 20, "PNG 数据段过大")
			data = source.read(size)
			Check(len(data) == size and zlib.crc32(data, zlib.crc32(tag)) == unpack(">I", source.read(4))[0],
				"PNG 校验失败")
			if tag == b"IHDR":
				Check(header is None, "重复的 PNG 头")
				w, h, depth, mode, codec, method, interlace = unpack(">IIBBBBB", data)
				Check(depth == 8 and mode in (2, 6) and not (codec or method or interlace),
					"需要无交错的 8 位 RGB 或 RGBA PNG")
				Check(0 < w <= 32768 and 0 < h <= 32768 and w * h <= 64000000, "PNG 尺寸无效")
				header = w, h, 3 if mode == 2 else 4
				stride = w * header[2] + 1
				left = h
				yield header
			elif tag == b"IDAT":
				Check(header and not decoder.unused_data, "PNG 数据顺序无效")
				while data:
					pending.extend(decoder.decompress(data, max(65536, stride * 2)))
					data = decoder.unconsumed_tail
					offset = 0
					while len(pending) - offset >= stride:
						Check(left > 0, "PNG 行数超出范围")
						yield pending[offset:offset + stride]
						left -= 1
						offset += stride
					del pending[:offset]
			elif tag == b"IEND":
				Check(header and not left and not pending and decoder.eof and not decoder.unused_data, "PNG 未完整解码")
				return
			elif tag == b"tRNS":
				raise ValueError("带透明色键的图片需要先转为 RGBA")


def restoreRow(row, previous, step):
	mode = row[0]
	Check(mode <= 4, "未知 PNG 行过滤器")
	if not mode:
		return
	for n in range(1, len(row)):
		left = row[n - step] if n > step else 0
		up = previous[n]
		if mode == 1:
			value = left
		elif mode == 2:
			value = up
		elif mode == 3:
			value = (left + up) // 2
		else:
			corner = previous[n - step] if n > step else 0
			a, b = abs(up - corner), abs(left - corner)
			c = abs(up + left - 2 * corner)
			value = left if a <= b and a <= c else up if b <= c else corner
		row[n] = (row[n] + value) & 255


def SampleRegions(path, regions):
	"""同一文件单次解码，仅保留取样列之前的必要像素。"""
	stream = imageRows(path)
	w, h, step = next(stream)
	windows = {}
	samples = [[] for _ in regions]
	last = 0
	for i, region in enumerate(regions):
		x, y, a, b = region
		Check(all(type(v) is int for v in region) and 0 <= x <= a < w and 0 <= y <= b < h
			and (a - x + 1) * (b - y + 1) <= 4096, "色样应在图内且不超过 4096 像素")
		last = max(last, a + 1)
		for j in range(y, b + 1):
			windows.setdefault(j, []).append((i, 1 + step * x, 1 + step * (a + 1)))
	Check(sum((v - u) // step for rows in windows.values() for _, u, v in rows) <= 500000, "色样总面积过大")
	prev = bytearray(1 + step * last)
	end = max(windows)
	for y, raw in enumerate(stream):
		if y > end:
			continue
		row = raw[:len(prev)]
		restoreRow(row, prev, step)
		for i, start, stop in windows.get(y, []):
			for n in range(start, stop, step):
				if step == 3 or row[n + 3] == 255:
					samples[i].append(tuple(row[n:n + 3]))
		prev = row
	for pixels in samples:
		Check(pixels, "色样没有不透明像素")
		yield [round(median(c)) for c in zip(*pixels)]


def LoadSamples(data, folder):
	"""从项目图片批量填入局部中位色样。"""
	byImage = {}
	for item in data["surfaces"].values():
		for row in item["observations"]:
			if "region" not in row:
				continue
			Check("rgb" not in row, "取色区和手填 RGB 不能同时指定")
			path = (folder / data["images"][row["view"]]).resolve()
			byImage.setdefault(path, []).append(row)
	for path, rows in byImage.items():
		for row, rgb in zip(rows, SampleRegions(path, [row["region"] for row in rows])):
			row["rgb"] = rgb
