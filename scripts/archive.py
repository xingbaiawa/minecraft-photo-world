"""从基岩版存档读取主世界选区，只处理单日志格式。"""

import re
import struct
import zipfile
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from struct import unpack_from

from bedrock import RecordChecksum
from plan_io import Check


def ReadRecords(f):
	"""读取并校验 LevelDB 写入日志中的记录。"""
	partial = None
	while True:
		page = f.read(32768)
		if not page:
			break
		i = 0
		while i + 7 <= len(page):
			crc, n, t = unpack_from("<IHB", page, i)
			i += 7
			part = page[i : i + n]
			i += n
			Check(len(part) == n and RecordChecksum(bytes([t]) + part) == crc, "日志校验失败")
			Check(t in ((1, 2) if partial is None else (3, 4)), "日志分片顺序无效")
			partial = (partial or b"") + part
			if t in (1, 4):
				yield partial
				partial = None
		Check(not any(page[i:]), "页尾填充无效")
	Check(partial is None, "日志记录不完整")


def readBytes(f, n):
	Check(0 <= n <= 67108864, "字段长度无效")
	b = f.read(n)
	Check(len(b) == n, "字段数据不完整")
	return b


def readNumber(f, fmt):
	return struct.unpack("<" + fmt, readBytes(f, struct.calcsize("<" + fmt)))[0]


def readVarBytes(f):
	n = 0
	for bit in range(0, 35, 7):
		a = readNumber(f, "B")
		n |= (a & 127) << bit
		if a < 128:
			return readBytes(f, n)
	raise ValueError("变长整数无效")


def readString(f):
	return readBytes(f, readNumber(f, "H")).decode("utf8")


def ReadNBTValue(f, t, depth=0):
	"""读取关卡数据和区块调色板使用的小端 NBT 值。"""
	Check(depth < 10, "调色板嵌套过深")
	if t in range(1, 7):
		return readNumber(f, "?hiqfd"[t - 1])
	if t == 8:
		return readString(f)
	if t == 9:
		kind, count = struct.unpack("<Bi", readBytes(f, 5))
		Check(kind == 3 and 0 <= count <= 1024, "需要整数列表")
		return list(struct.unpack(f"<{count}i", readBytes(f, count * 4)))
	if t == 10:
		obj = {}
		while True:
			kind = readNumber(f, "B")
			if not kind:
				return obj
			key = readString(f)
			obj[key] = ReadNBTValue(f, kind, depth + 1)
	raise ValueError(f"不支持的调色板标签 {t}")


@lru_cache(32768)
def blockState(name, props):
	return name.removeprefix("minecraft:"), props


def decodeSubChunk(data, sy):
	f = BytesIO(data)
	version, layers = readBytes(f, 2)
	Check(version in (8, 9), "只支持 v8 和 v9 子区块")
	if version == 9:
		Check(readNumber(f, "b") == sy, "子区块 Y 坐标不一致")
	if not layers:
		return
	head = readNumber(f, "B")
	bits = head >> 1
	Check(not head & 1 and bits in (0, 1, 2, 3, 4, 5, 6, 8, 16), "不支持该方块存储格式")
	per = 32 // bits if bits else 4096
	n = (4095 // per) + 1
	words = struct.unpack(f"<{n}I", readBytes(f, 4 * n)) if bits else [0]
	count = readNumber(f, "I") if bits else 1
	Check(1 <= count <= 1 << bits, "调色板无效")
	palette = []
	for _ in range(count):
		Check(readNumber(f, "B") == 10, "需要小端 NBT 复合标签")
		readString(f)
		obj = ReadNBTValue(f, 10)
		palette.append(blockState(obj["name"], tuple(sorted(obj.get("states", {}).items()))))
	mask = (1 << bits) - 1
	skipAir = palette[0][0] == "air"
	for start, word in enumerate(words):
		if not word and skipAir:
			continue
		start *= per
		for i in range(start, min(4096, start + per)):
			idx = word & mask
			if idx >= count:
				raise ValueError("调色板索引越界")
			block = palette[idx]
			if block[0] != "air":
				yield i, block
			word >>= bits
			if not word and skipAir:
				break


def ReadMCWorld(path):
	"""读取本 Skill 导出的主世界方块及世界信息。"""
	sections = {}
	with zipfile.ZipFile(path) as f:
		names = f.namelist()
		Check(
			not any(n.lower().endswith((".ldb", ".sst")) for n in names),
			"不支持含 SSTable 的存档，请使用仅含日志的导出文件",
		)
		logs = sorted(n for n in names if re.fullmatch(r"db/\d+\.log", n))
		Check(
			len(logs) == 1 and f.getinfo(logs[0]).file_size < 256 * 1024**2,
			"db 下应只有一个小于 256 MiB 的数字编号日志",
		)
		title = f.read("levelname.txt").decode() if "levelname.txt" in names else ""
		pattern = r"@\[(-?\d+),(-?\d+),(-?\d+)\]~\[(-?\d+),(-?\d+),(-?\d+)\]"
		m = re.search(pattern, Path(path).stem) or re.search(pattern, title)
		bounds = None
		if m:
			a, b, c, d, e, g = map(int, m.groups())
			bounds = [list(map(min, (a, b, c), (d, e, g))), list(map(max, (a, b, c), (d, e, g)))]
		with f.open(logs[0]) as stream:
			for data in ReadRecords(stream):
				batch = BytesIO(data)
				seq, count = struct.unpack("<QI", readBytes(batch, 12))
				for i in range(count):
					op = readNumber(batch, "B")
					Check(op in (0, 1), "未知的日志操作")
					k = readVarBytes(batch)
					raw = readVarBytes(batch) if op else None
					if len(k) == 10 and k[8] == 47 and seq + i >= sections.get(k, (-1, None))[0]:
						sections[k] = seq + i, raw
				Check(not batch.read(1), "批次末尾有多余数据")
	blocks = {}
	for k, (_, raw) in sections.items():
		if not raw:
			continue
		cx, cz, sy = struct.unpack("<iixb", k)
		for i, block in decodeSubChunk(raw, sy):
			x, y, z = cx * 16 + (i >> 8), sy * 16 + (i & 15), cz * 16 + (i >> 4 & 15)
			if bounds:
				lo, hi = bounds
				if not (lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] and lo[2] <= z <= hi[2]):
					continue
			blocks[x, y, z] = block
			Check(len(blocks) <= 8000000, "选区超过 800 万个非空气方块")
	Check(blocks, "选区内没有主世界方块")
	return blocks, bounds


# 兼容旧方案脚本的导入名。
read = ReadMCWorld
