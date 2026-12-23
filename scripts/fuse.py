"""合并不同视角的同名地标，回填方案坐标。"""

import argparse
import json
import math
import sys
from collections import defaultdict
from copy import deepcopy
from itertools import combinations
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from measure import NewPlaneMap
from pose import Calibrated, CameraRay, OrthoWidth, PixelPos, ProjectPoint, RayIntersection
from plan_io import Check, IsNumberList, ReadJSON, WriteJSON


def PixelError(config):
	"""估算图像标注的定位误差。"""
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


def locatePoint(rows, tolerance, limit):
	train = [row for row in rows if not row["check"]]
	checks = [row for row in rows if row["check"]]
	result = {"status": "uncertain", "method": "rays", "views": [r["id"] for r in rows]}
	if len(train) < 2:
		return dict(result, reason="insufficient_views")
	Check(len(rows) <= 32, "单个地标视角过多")

	def error(row, point):
		uv = ProjectPoint(row["camera"], point)
		return math.dist(uv, row["uv"]) if uv else math.inf

	def inliers(point):
		return tuple(i for i, row in enumerate(train) if error(row, point) <= limit)

	rays = [CameraRay(row["camera"], row["uv"]) for row in train]
	options = set()
	for pair in combinations(rays, 2):
		point = RayIntersection(pair)
		if point is None:
			continue
		good = inliers(point)
		if len(good) >= 2 and 2 * len(good) > len(train):
			options.add(good)
	if not options:
		return dict(result, reason="unstable_rays")
	best = max(options, key=len)
	if sum(len(group) == len(best) for group in options) > 1:
		return dict(result, status="conflict", reason="ambiguous_views")
	chosen = [rays[i] for i in best]
	point = RayIntersection(chosen)
	if point is None or inliers(point) != best:
		return dict(result, reason="unstable_fit")
	# 沿图像两轴扰动观测点，检查小视差引起的深度误差。
	sensitivity = 0
	for k, i in enumerate(best):
		row = train[i]
		u, v = row["uv"]
		for dx, dy in ((limit, 0), (-limit, 0), (0, limit), (0, -limit)):
			changed = chosen.copy()
			changed[k] = CameraRay(row["camera"], [u + dx, v + dy])
			point2 = RayIntersection(changed)
			if point2 is None:
				return dict(result, reason="unstable_rays")
			sensitivity = max(sensitivity, math.dist(point, point2))
	errors = {row["id"]: error(row, point) for row in rows}
	result.update(
		xyz=[round(v, 5) for v in point],
		sensitivity=round(sensitivity, 5),
		errors_px={k: round(v, 4) if math.isfinite(v) else None for k, v in errors.items()},
		inliers=[train[i]["id"] for i in best],
		outliers=[r["id"] for i, r in enumerate(train) if i not in best],
		checks=[r["id"] for r in checks],
	)
	if sensitivity > tolerance:
		return dict(result, reason="low_parallax")
	if any(errors[row["id"]] > limit for row in checks):
		return dict(result, status="conflict", reason="reprojection")
	return dict(result, status="consensus", grid=[round(v) for v in point])


def cameraPoints(data, tolerance):
	limit = data.get("tolerance_px", 2)
	Check(IsNumberList([limit], 1) and limit > 0, "重投影容差无效")
	records = defaultdict(list)
	ids = set()
	sources = defaultdict(set)
	eyes = defaultdict(set)
	for view in data.get("cameras", []):
		name, cam = view["id"], view["camera"]
		group = view.get("group", name)
		check = view.get("check", False)
		Check(isinstance(name, str) and name and name not in ids, "机位编号为空或重复")
		ids.add(name)
		Check(isinstance(group, str) and group and type(check) is bool, "机位分组或复核标志无效")
		Check(OrthoWidth(cam) is None, "多机位三角定位使用透视图，正交图按已知平面测量")
		Check(Calibrated(cam) and "alignment" not in cam, f"机位 {name} 未在模型坐标内验证")
		Check(
			IsNumberList(cam["eye"], 3) and IsNumberList(cam["size"], 2) and min(cam["size"]) > 0
			and IsNumberList([cam["hfov"], cam["yaw"], cam["down"]], 3) and 1 < cam["hfov"] < 178,
			"机位参数无效",
		)
		eye = tuple(round(n, 5) for n in cam["eye"])
		for key, uv in view["points"].items():
			Check(key and group not in sources[key] and eye not in eyes[key], f"地标 {key} 重复使用同一视角")
			sources[key].add(group)
			eyes[key].add(eye)
			records[key].append(dict(id=name, check=check, camera=cam, uv=PixelPos(uv, cam["size"])))
	return {key: locatePoint(rows, tolerance, limit) for key, rows in records.items()}


def MergeViews(data):
	"""合并多个已校准视角中的共同地标。"""
	tolerance = data.get("tolerance", 1.25)
	Check(IsNumberList([tolerance], 1) and tolerance > 0, "容差应为正数")
	groups = defaultdict(list)
	projections = {}
	ids = set()
	for view in data.get("planes", []):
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
	result = cameraPoints(data, tolerance)
	Check(not result.keys() & groups.keys(), "同名地标不能同时按平面和射线定位")
	result.update({k: mergePoints(rows, tolerance) for k, rows in groups.items()})
	Check(result, "缺少观测记录")
	return result


def ResolveAnchors(plan, results, accepted=()):
	"""把已确认地标转换成方案坐标。"""
	out = deepcopy(plan)

	def resolvePart(part):
		for key in ("pos", "from", "to", "center", "origin", "entry"):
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
	for row in data.get("cameras", []):
		if isinstance(row["camera"], str):
			row["camera"] = ReadJSON(args.input.parent / row["camera"])
	result = MergeViews(data)
	WriteJSON(args.output, result)
	if args.template:
		template = ReadJSON(args.template)
		ready = ResolveAnchors(template, result, data.get("accept_single", []))
		WriteJSON(args.plan, ready)


if __name__ == "__main__":
	main()
