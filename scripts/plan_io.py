"""命令行输入和方案文件读写。"""

import json
import math
from pathlib import Path


def Check(ok, msg):
	if not ok:
		raise ValueError(msg)


def IsNumberList(data, size):
	return (
		isinstance(data, (list, tuple))
		and len(data) == size
		and all(type(v) in (float, int) and math.isfinite(v) for v in data)
	)


def ReadJSON(path):
	return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def WriteJSON(path, data, *, indent=2, allowNaN=True):
	# 方案和测量报告按轮次保留，避免覆盖已有文件。
	with Path(path).open("x", encoding="utf8") as f:
		json.dump(data, f, ensure_ascii=False, indent=indent, allow_nan=allowNaN)
