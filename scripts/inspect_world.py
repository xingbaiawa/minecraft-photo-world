"""校验存档范围、世界信息和日志记录。"""

import argparse
import re
import sys
import zipfile
from io import BytesIO
from pathlib import Path
from struct import unpack_from

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from archive import ReadMCWorld, ReadNBTValue, ReadRecords
from bedrock import EncodeBatches, EncodeManifest
from plan_io import Check
from registry import ClientVersion, GameVersion, NetworkVersion


def VerifyWorld(path, blocks=None):
	"""核验存档名称、范围、版本和数据库日志。"""
	path = Path(path)
	with zipfile.ZipFile(path) as f:
		title = f.read("levelname.txt").decode()
		m = re.fullmatch(r".+@\[(-?\d+),(-?\d+),(-?\d+)\]~\[(-?\d+),(-?\d+),(-?\d+)\]", title)
		Check(m and title == path.stem, "文件名与世界名称及范围不一致")
		coords = tuple(map(int, m.groups()))
		Check(
			-64 <= coords[1] <= coords[4] <= 319 and all(coords[i] <= coords[i + 3] for i in range(3)),
			"选区范围无效",
		)
		dat = f.read("level.dat")
		Check(
			len(dat) >= 11 and unpack_from("<II", dat) == (10, len(dat) - 8)
			and dat[8:11] == b"\x0a\0\0",
			"level.dat 格式无效",
		)
		stream = BytesIO(dat[11:])
		level = ReadNBTValue(stream, 10)
		Check(level.get("LevelName") == title and not stream.read(1), "世界信息无效")
		if blocks is not None:
			Check(
				level.get("NetworkVersion") == NetworkVersion
				and level.get("InventoryVersion") == GameVersion
				and level.get("lastOpenedWithVersion") == ClientVersion
				and level.get("MinimumCompatibleClientVersion") == ClientVersion
				and level.get("StorageVersion") == 9 and level.get("WorldVersion") == 1,
				f"存档版本与基岩版 {GameVersion} 不符",
			)
		Check(
			f.read("db/CURRENT") == b"MANIFEST-000000\n"
			and f.read("db/MANIFEST-000000") == EncodeManifest(),
			"存档清单无效",
		)
		if blocks:
			expected = tuple(fn(p[i] for p in blocks) for fn in (min, max) for i in range(3))
			Check(coords == expected, "选区与方块范围不符")
			records = EncodeBatches(blocks)
		count = 0
		with f.open("db/000001.log") as stream:
			for count, data in enumerate(ReadRecords(stream), 1):
				Check(unpack_from("<QIB", data) == (count, 1, 1), "日志批次无效")
				if blocks:
					Check(next(records, None) == data, "写入的方块数据不一致")
		Check(count > 0 and (not blocks or next(records, None) is None), "缺少日志记录")
		if blocks is not None and len(blocks) <= 1000000:
			decoded, _ = ReadMCWorld(path)
			Check(decoded == blocks, "回读的方块坐标或状态与方案不符")
		return title, count


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("world", type=Path)
	print(VerifyWorld(parser.parse_args().world))


if __name__ == "__main__":
	main()
