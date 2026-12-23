"""基岩版主世界存档写入。"""

import json
import time
import zipfile
from collections import defaultdict
from functools import lru_cache
from struct import pack

from registry import BlockStates, BlockVersion, ClientVersion, GameVersion, NetworkVersion


class NBTLong(int):
	"""区分 NBT 长整型并按 64 位写入。"""

	pass


def EncodeString(s):
	"""编码带长度前缀的 UTF-8 字符串。"""
	b = s.encode("utf8")
	return pack("<H", len(b)) + b


def encodeTag(v):
	if isinstance(v, bool):
		return 1, pack("<B", v)
	if isinstance(v, NBTLong):
		return 4, pack("<q", v)
	if isinstance(v, int):
		return 3, pack("<i", v)
	if isinstance(v, str):
		return 8, EncodeString(v)
	if isinstance(v, list):
		return 9, pack("<Bi", 3, len(v)) + pack(f"<{len(v)}i", *v)
	if isinstance(v, dict):
		buf = bytearray()
		for k, val in v.items():
			kind, data = encodeTag(val)
			buf.extend(bytes([kind]) + EncodeString(k) + data)
		return 10, bytes(buf) + b"\0"
	raise TypeError(v)


def encodeNBT(data):
	return b"\x0a\0\0" + encodeTag(data)[1]


def encodeLevelData(title, spawn):
	flat = {
		"biome_id": 1,
		"block_layers": [{"block_name": "minecraft:air", "count": 1}],
		"encoding_version": 6,
		"structure_options": None,
		"world_version": "version.post_1_18",
	}
	data = encodeNBT(
		{
			"LevelName": title,
			"StorageVersion": 9,
			"WorldVersion": 1,
			"Generator": 2,
			"FlatWorldLayers": json.dumps(flat),
			"RandomSeed": NBTLong(1),
			"GameType": 1,
			"Difficulty": 0,
			"commandsEnabled": True,
			"showcoordinates": True,
			"hasBeenLoadedInCreative": True,
			"spawnradius": 0,
			"spawnMobs": False,
			"SpawnX": spawn[0],
			"SpawnY": spawn[1],
			"SpawnZ": spawn[2],
			"Time": NBTLong(5000),
			"LastPlayed": NBTLong(time.time()),
			"baseGameVersion": "*",
			"NetworkVersion": NetworkVersion,
			"InventoryVersion": GameVersion,
			"lastOpenedWithVersion": ClientVersion,
			"MinimumCompatibleClientVersion": ClientVersion,
			"NetherScale": 8,
			"dofiretick": False,
			"domobspawning": False,
			"dodaylightcycle": False,
			"doweathercycle": False,
		}
	)
	return pack("<II", 10, len(data)) + data


def crcEntry(n):
	for _ in range(8):
		n = (n >> 1) ^ (0x82F63B78 if n & 1 else 0)
	return n


crcTable = tuple(map(crcEntry, range(256)))


def RecordChecksum(data):
	"""计算 LevelDB 记录校验值。"""
	c = 0xFFFFFFFF
	for b in data:
		c = (c >> 8) ^ crcTable[(c ^ b) & 255]
	c ^= 0xFFFFFFFF
	return (((c >> 15) | (c << 17)) + 0xA282EAD8) & 0xFFFFFFFF


def encodeRecords(items):
	"""日志记录跨越 32 KiB 页时分片，页尾不足一个头部的部分补零。"""
	left = 32768
	for data in items:
		start = True
		while data:
			if left < 7:
				yield bytes(left)
				left = 32768
			part, data = data[: left - 7], data[left - 7 :]
			typ = (2 if start else 3) if data else (1 if start else 4)
			yield pack("<IHB", RecordChecksum(bytes([typ]) + part), len(part), typ) + part
			left -= 7 + len(part)
			start = False


def encodeVarBytes(b):
	n = len(b)
	head = bytearray()
	while n >= 128:
		head.append(128 | (n & 127))
		n >>= 7
	head.append(n)
	return bytes(head) + b


def EncodeManifest():
	"""生成 Bedrock 存档所需的最小数据库清单。"""
	return b"".join(
		encodeRecords(
			[b"\x01" + encodeVarBytes(b"leveldb.BytewiseComparator") + b"\x02\x01\x03\x02\x04\x00"]
		)
	)


@lru_cache(None)
def encodePaletteEntry(block):
	name, states = block
	props = BlockStates(name, dict(states))
	return encodeNBT({"name": "minecraft:" + name, "states": props, "version": BlockVersion})


airBlock = ("air", ())


def encodeSubChunk(sy, cells):
	palette = {airBlock: 0}
	for block in cells.values():
		palette.setdefault(block, len(palette))
	bits = next(b for b in (1, 2, 3, 4, 5, 6, 8, 16) if len(palette) <= 1 << b)
	per = 32 // bits
	words = [0] * ((4096 + per - 1) // per)
	# 空气的索引固定为零，空格不参与装箱。
	for i, block in cells.items():
		words[i // per] |= palette[block] << (bits * (i % per))
	return (
		pack("<BBbB", 9, 1, sy, bits * 2)
		+ pack(f"<{len(words)}I", *words)
		+ pack("<I", len(palette))
		+ b"".join(map(encodePaletteEntry, palette))
	)


def encodeChunks(blocks):
	# 各层仅保留原坐标的引用，装箱时再计算层内编号。
	groups = defaultdict(lambda: defaultdict(list))
	for pos in blocks:
		x, y, z = pos
		groups[x // 16, z // 16][y // 16].append(pos)
	for coord in sorted(groups):
		layers = groups.pop(coord)
		key = pack("<ii", *coord)
		yield key + b",", bytes([41])
		yield key + b"6", pack("<i", 2)
		heights = [0] * 256
		for sy in sorted(layers):
			cells = {}
			for pos in layers.pop(sy):
				x, y, z = pos
				cells[((x & 15) << 8) | ((z & 15) << 4) | (y & 15)] = blocks[pos]
			yield key + b"/" + pack("<b", sy), encodeSubChunk(sy, cells)
			for i in cells:
				j = (i >> 8) + (i & 240)
				heights[j] = max(heights[j], sy * 16 + (i & 15) + 65)
		yield key + b"+", pack("<256h", *heights) + pack("<Bi", 0, 1) * 24


def EncodeBatches(blocks):
	"""按写入顺序编码方块记录批次。"""
	for seq, (key, val) in enumerate(encodeChunks(blocks), 1):
		yield pack("<QIB", seq, 1, 1) + encodeVarBytes(key) + encodeVarBytes(val)


def WriteMCWorld(path, title, spawn, blocks):
	"""方块以世界坐标为键，值为短名和按键排序的状态。只写主世界。"""
	if not blocks:
		raise ValueError("至少需要一个非空气方块")
	if any(len(pos) != 3 for pos in blocks):
		raise ValueError("方块坐标格式应为 [x, y, z]")
	with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as f:
		f.writestr("level.dat", encodeLevelData(title, spawn))
		f.writestr("levelname.txt", title.encode())
		f.writestr("db/CURRENT", b"MANIFEST-000000\n")
		f.writestr("db/MANIFEST-000000", EncodeManifest())
		with f.open("db/000001.log", "w") as out:
			for part in encodeRecords(EncodeBatches(blocks)):
				out.write(part)
