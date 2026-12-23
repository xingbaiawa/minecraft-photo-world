"""根据控制点分段修正建筑坐标。"""

import argparse
import sys
from bisect import bisect_right
from copy import deepcopy
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_io import ReadJSON, WriteJSON


def newAxisMap(knots):
	if not knots:
		return lambda x: x
	if len(knots) < 2 or any(type(i) is not int for pair in knots for i in pair):
		raise ValueError("每个校准轴至少需要两对整数坐标")
	xs, ys = zip(*knots)
	if any(b <= a for t in (xs, ys) for a, b in zip(t, t[1:])):
		raise ValueError("两组锚点必须严格递增，带方向的方块不能直接镜像")

	def mapAxis(x):
		i = max(0, min(len(xs) - 2, bisect_right(xs, x) - 1))
		return ys[i] + round((x - xs[i]) * (ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]))

	return mapAxis


def CalibratePlan(plan, anchors):
	"""按参考标尺重新绑定方案并输出尺寸报告。"""
	out = deepcopy(plan)
	maps = [newAxisMap(anchors.get(k)) for k in "xyz"]

	def mapPos(p):
		return [fn(a) for fn, a in zip(maps, p)]

	def mapCoord(i, x):
		a = int(x // 1)
		return maps[i](a) + (x - a) * (maps[i](a + 1) - maps[i](a))

	def expandPart(part, offset=(0, 0, 0)):
		kind = part.get("type", "box")
		if kind in ("repeat", "group"):
			delta = part.get("offset", [0, 0, 0])
			if len(delta) != 3 or any(type(t) is not int for t in delta):
				raise ValueError("分组偏移量无效")
			offset = [a + b for a, b in zip(offset, delta)]
			for i in range(part.get("count", 1)):
				shift = [a + i * b for a, b in zip(offset, part.get("step", [0, 0, 0]))]
				for child in part.get("parts") or [part["part"]]:
					yield from expandPart(child, shift)
			return
		if kind not in (
			"box",
			"line",
			"hip_roof",
			"gable_roof",
			"block",
			"facade",
			"ridge_roof",
			"staircase",
			"tree",
			"custom_tree",
			"grove",
			"greenbelt",
			"plant_clearance",
		):
			raise ValueError(f"校准前需按测量尺寸重新生成 {kind}")
		mapped = dict(part)
		for k in ("from", "to", "pos"):
			if k in part:
				mapped[k] = mapPos([a + b for a, b in zip(part[k], offset)])
		if kind == "staircase":
			a, b = mapped["from"], mapped["to"]
			along = 0 if part.get("axis", "x") == "x" else 2
			if b[1] <= a[1] or b[1] - a[1] != abs(a[along] - b[along]):
				raise ValueError("校准后的楼梯水平跨度与高差不符")
		yield mapped

	for k in ("parts", "blocks"):
		out[k] = []
		for part in plan.get(k, []):
			label = part.get("label")
			if part.get("type") == "group" and (label or "evidence" in part):
				# 组偏移和阵列步长已经展开。
				group = {
					key: value
					for key, value in part.items()
					if key not in ("part", "step", "count", "offset")
				}
				out[k].append(dict(group, parts=list(expandPart(part))))
			else:
				out[k].extend(expandPart(part))
	if "spawn" in plan:
		out["spawn"] = mapPos(plan["spawn"])
	out["checkpoints"] = [mapPos(p) for p in plan.get("checkpoints", [])]
	out["cuts"] = sorted(set(map(maps[1], plan.get("cuts", []))))
	spec = out.get("quality", {})

	def mapRegion(row):
		for key in ("from", "to"):
			row[key] = mapPos(row[key])

	for row in spec.get("passages", []):
		mapRegion(row)
	for row in spec.get("routes", []):
		if "start" in row:
			row["start"] = mapPos(row["start"])
		row["goals"] = list(map(mapPos, row["goals"]))
		for box in row.get("avoid", []):
			mapRegion(box)
	for key in ("lights", "landmarks"):
		for row in spec.get(key, []):
			row["pos"] = mapPos(row["pos"])
	for cam in out.get("previews", []):
		cam["eye"] = [mapCoord(i, v) for i, v in enumerate(cam["eye"])]
		cam.pop("fit", None)
		cam.pop("calibrated", None)
	out.setdefault("calibration", []).append(anchors)
	return out


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("plan", type=Path)
	parser.add_argument("anchors", type=Path)
	parser.add_argument("output", type=Path)
	args = parser.parse_args()
	result = CalibratePlan(*(ReadJSON(f) for f in (args.plan, args.anchors)))
	WriteJSON(args.output, result, indent=None)


if __name__ == "__main__":
	main()
