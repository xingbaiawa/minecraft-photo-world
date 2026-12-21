"""合并不同视角的同名地标，回填方案坐标。"""

import argparse
import json
import math
import sys
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from measure import NewPlaneMap
from plan_io import Check, IsNumberList, ReadJSON, WriteJSON


def PixelError(config):
	err = config.get("pixel_error", 2)
	Check(IsNumberList([err], 1) and err >= 0, "pixel_error 无效")
	return err


def measurePoints(view):
	origin = view["origin"]
	axes = view["axes"]
	span = view["span"]
	corners = view["corners"]
	Check(IsNumberList(origin, 3) and IsNumberList(span, 2) and min(span) > 0, "原点或跨度无效")
	Check(
		len(axes) == 2
		and all(a in ("+x", "-x", "+y", "-y", "+z", "-z") for a in axes)
		and axes[0][1] != axes[1][1],
		"需要两个不同的带方向坐标轴",
	)
	Check(len(corners) == 4 and all(IsNumberList(q, 2) for q in corners), "平面角点无效")
	transform = NewPlaneMap(corners, span)
	radius = PixelError(view)
	# 逐个扰动控制角，估算标点误差。
	variants = []
	stable = True
	for i in range(4):
		for dx, dy in [(radius, 0), (-radius, 0), (0, radius), (0, -radius)]:
			moved = list(corners)
			x, y = corners[i]
			moved[i] = [x + dx, y + dy]
			try:
				variants.append(NewPlaneMap(moved, span))
			except ValueError:
				stable = False
	for name, p in view["points"].items():
		Check(IsNumberList(p, 2), "图像标记点无效")
		uv = transform(p)
		xyz = list(origin)
		for a, t in zip(axes, uv):
			xyz["xyz".index(a[1])] += t if a[0] == "+" else -t
		reason = None
		sensitivity = None
		if not stable:
			reason = "unstable_corners"
		elif any(t < -1e-6 or t > extent + 1e-6 for t, extent in zip(uv, span)):
			reason = "outside"
		else:
			try:
				error = max(
					math.dist(uv, transform([p[0] + x, p[1] + y]))
					for x in (-radius, radius)
					for y in (-radius, radius)
				)
				error += max(math.dist(uv, f(p)) for f in variants)
				sensitivity = round(error, 4)
			except ValueError:
				reason = "near_horizon"
		yield (
			name,
			{
				"view": view["id"],
				"group": view.get("group", view["id"]),
				"xyz": [round(v, 5) for v in xyz],
				"sensitivity": sensitivity,
				"reason": reason,
			},
		)


def mergePoints(rows, tolerance):
	byGroup = defaultdict(list)
	for row in rows:
		if row["reason"]:
			continue
		byGroup[row["group"]].append(row)
	selected = []
	for members in byGroup.values():
		if any(math.dist(a["xyz"], b["xyz"]) > tolerance for a in members for b in members):
			for r in members:
				r["reason"] = "group_conflict"
			continue
		selected.append(min(members, key=lambda r: r["sensitivity"]))
	result = {
		"observations": rows,
		"independent": len(selected),
		"status": "unusable",
		"support": 0,
		"grid": None,
		"xyz": None,
	}
	if not selected:
		return result
	candidates = []
	for item in selected:
		close = [r for r in selected if math.dist(item["xyz"], r["xyz"]) <= tolerance]
		if all(math.dist(a["xyz"], b["xyz"]) <= tolerance for a in close for b in close):
			candidates.append(close)
	best = max(candidates, key=len, default=[])
	tied = any(len(c) == len(best) and c != best for c in candidates)
	if tied or len(best) * 2 <= len(selected):
		result["status"] = "conflict"
		return result
	for r in selected:
		if r not in best:
			r["reason"] = "outlier"
	weights = [1 / max(0.25, r["sensitivity"]) ** 2 for r in best]
	xyz = [sum(r["xyz"][k] * w for r, w in zip(best, weights)) / sum(weights) for k in range(3)]
	result.update(
		support=len(best),
		sources=[r["view"] for r in best],
		xyz=[round(v, 4) for v in xyz],
		grid=[round(v) for v in xyz],
		status="single" if len(best) == 1 else "consensus",
		spread=round(max(math.dist(r["xyz"], xyz) for r in best), 4),
	)
	return result


def MergeViews(data):
	tolerance = data.get("tolerance", 1.25)
	Check(IsNumberList([tolerance], 1) and tolerance > 0, "容差应为正数")
	groups = defaultdict(list)
	projections = {}
	ids = set()
	for view in data["planes"]:
		view = dict(view)
		ident = view["id"]
		Check(isinstance(ident, str) and ident and ident not in ids, "平面编号为空或重复")
		ids.add(ident)
		group = view.get("group", ident)
		Check(isinstance(group, str) and group, "视角组无效")
		# 同一张图裁剪或等比缩放后仍只计一个视角。
		corners = view["corners"]
		Check(len(corners) == 4 and all(IsNumberList(q, 2) for q in corners), "平面角点无效")
		scale = math.dist(corners[0], corners[1])
		Check(scale > 0, "平面角点重合")
		shape = [round((v - corners[0][j]) / scale, 6) for p in corners for j, v in enumerate(p)]
		signature = json.dumps([view["origin"], view["axes"], view["span"], shape])
		view["group"] = projections.setdefault(signature, group)
		for key, row in measurePoints(view):
			if row["sensitivity"] is not None and row["sensitivity"] > tolerance:
				row["reason"] = "low_resolution"
			groups[key].append(row)
	Check(groups, "缺少观测记录")
	return {k: mergePoints(rows, tolerance) for k, rows in groups.items()}


def ResolveAnchors(plan, results, accepted=()):
	out = deepcopy(plan)

	def resolvePart(part):
		for key in ("pos", "from", "to", "center", "origin"):
			ref = part.get(key)
			if isinstance(ref, dict) and "anchor" in ref:
				name = ref["anchor"]
				rec = results[name]
				Check(
					rec["status"] == "consensus" or (rec["status"] == "single" and name in accepted),
					f"地标 {name} 尚未确定，状态为 {rec['status']}",
				)
				d = ref.get("offset", [0, 0, 0])
				Check(IsNumberList(d, 3) and all(type(x) is int for x in d), "偏移量必须为整数")
				part[key] = [x + y for x, y in zip(rec["grid"], d)]
		for child in part.get("parts", []):
			resolvePart(child)
		if "part" in part:
			resolvePart(part["part"])

	for part in out.get("parts", []) + out.get("blocks", []):
		resolvePart(part)
	return out


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("input", type=Path)
	parser.add_argument("output", type=Path)
	parser.add_argument("--template", type=Path)
	parser.add_argument("--plan", type=Path)
	args = parser.parse_args()
	Check(bool(args.template) == bool(args.plan), "--template 和 --plan 需同时指定")
	data = ReadJSON(args.input)
	result = MergeViews(data)
	WriteJSON(args.output, result)
	if args.template:
		template = ReadJSON(args.template)
		ready = ResolveAnchors(template, result, data.get("accept_single", []))
		WriteJSON(args.plan, ready)


if __name__ == "__main__":
	main()
