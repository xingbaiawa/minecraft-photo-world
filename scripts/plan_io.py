"""命令行输入和方案文件读写。"""

import json
import math
from pathlib import Path


def Check(ok, msg):
	"""不满足约束时抛出可读的方案错误。"""
	if not ok:
		raise ValueError(msg)


def IsNumberList(data, size):
	"""检查有限数值序列及其长度。"""
	return (
		isinstance(data, (list, tuple))
		and len(data) == size
		and all(type(v) in (float, int) and math.isfinite(v) for v in data)
	)


def ReadJSON(path):
	"""以 UTF-8 读取项目 JSON。"""
	return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def WriteJSON(path, data, *, indent=2, allowNaN=True):
	# 方案和测量报告按轮次保留，避免覆盖已有文件。
	"""以 UTF-8 新建 JSON，避免覆盖轮次记录。"""
	with Path(path).open("x", encoding="utf8") as f:
		json.dump(data, f, ensure_ascii=False, indent=indent, allow_nan=allowNaN)
