"""按同一平面上的四个角点换算方块坐标。"""

import argparse
import math
import sys
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_io import ReadJSON, WriteJSON


def solveMatrix(rows):
	for col in range(8):
		pivot = max(range(col, 8), key=lambda j: abs(rows[j][col]))
		rows[col], rows[pivot] = rows[pivot], rows[col]
		d = rows[col][col]
		if abs(d) < 1e-10:
			raise ValueError("平面退化，请选择四个不同且不共线的角点")
		rows[col] = [v / d for v in rows[col]]
		for j in range(8):
			if j != col:
				f = rows[j][col]
				rows[j] = [x - f * y for x, y in zip(rows[j], rows[col])]
	return [row[-1] for row in rows]


def NewPlaneMap(corners, span):
	"""创建图像平面到局部坐标的透视映射。"""
	if len(corners) != 4 or len(span) != 2 or min(span) <= 0:
		raise ValueError("需要四个角点和两个正跨度")
	w, h = span
	turns = []
	for i, (x, y) in enumerate(corners):
		a, b = corners[i - 1]
		c, d = corners[(i + 1) % 4]
		turns.append((x - a) * (d - y) - (c - x) * (y - b))
	if min(turns) <= 0 <= max(turns):
		raise ValueError("角点应沿凸四边形边界依次排列")
	x0, y0 = corners[0]
	rows = []
	for (x, y), (u, v) in zip(corners, [(0, 0), (w, 0), (w, h), (0, h)]):
		x -= x0
		y -= y0
		rows.extend([[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]])
	a, b, c, d, e, f, g, h0 = solveMatrix(rows)

	def project(p):
		x, y = p[0] - x0, p[1] - y0
		den = g * x + h0 * y + 1
		if den <= 1e-8:
			raise ValueError("标记点位于平面消失线或其后方")
		return ((a * x + b * y + c) / den, (d * x + e * y + f) / den)

	return project


def MeasurePlane(config):
	"""校正测量平面并汇总重复格距。"""
	project = NewPlaneMap(config["corners"], config["span"])
	w, h = config["span"]
	radius = config.get("pixel_error", 2)
	if radius < 0:
		raise ValueError("pixel_error 不能为负数")
	result = {}
	for name, p in config["points"].items():
		u, v = project(p)
		estimates = [project((p[0] + x, p[1] + y)) for x in (-radius, radius) for y in (-radius, radius)]
		record = {
			"uv": [round(u, 3), round(v, 3)],
			"grid": [round(u), round(v)],
			"outside": not (-1e-6 <= u <= w + 1e-6 and -1e-6 <= v <= h + 1e-6),
			"sensitivity": round(max(math.dist((u, v), q) for q in estimates), 3),
		}
		if name in config.get("check", {}):
			record["holdout_error"] = round(math.dist((u, v), config["check"][name]), 3)
		result[name] = record
	return result


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("input", type=Path)
	parser.add_argument("output", type=Path)
	args = parser.parse_args()
	measured = MeasurePlane(ReadJSON(args.input))
	WriteJSON(args.output, measured)


if __name__ == "__main__":
	main()
