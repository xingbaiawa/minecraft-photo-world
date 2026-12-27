"""根据场地边界和标尺计算水平比例。"""

from math import floor, hypot
from statistics import median

from plan_io import Check, IsNumberList


def isIntList(p, n):
	return IsNumberList(p, n) and all(type(x) is int for x in p)


def isRect(box):
	return (
		isinstance(box, (list, tuple))
		and len(box) == 2
		and all(IsNumberList(p, 2) for p in box)
		and all(a < b for a, b in zip(*box))
	)


def fitSiteScale(references, scales, diagonal):
	"""设计参考、实测格距和独立校验段分别统计。"""
	rows = []
	priority = ("target", "grid", "design")
	Check(isinstance(references, list) and all(isinstance(r, dict) for r in references), "场地标尺应为数组")
	for ref in references:
		kind, key, span = ref.get("kind"), ref.get("reference"), ref.get("span")
		check = ref.get("check", False)
		Check(
			isinstance(key, str) and key.strip() and kind in (*priority, "minimum"),
			"缺少标尺名称或比例类型",
		)
		Check(type(check) is bool and not (check and kind == "minimum"), "场地校验标志无效")
		Check(IsNumberList([span], 1) and 0 < span <= diagonal, f"标尺 {key} 的原始跨度无效")
		if kind == "grid":
			axis = ref.get("axis")
			run = scales.get(ref.get("face"), {}).get(axis)
			Check(
				axis in ("x", "z")
				and run
				and run["span"]
				and run["verification"] != "failed"
				and "blocks" not in ref,
				f"标尺 {key} 缺少可用的实测水平格距",
			)
			blocks = run["span"]
		else:
			blocks = ref.get("blocks")
			if kind in ("design", "minimum"):
				Check(
					isinstance(ref.get("note"), str) and ref["note"].strip(), f"标尺 {key} 缺少尺寸推断依据"
				)
		Check(IsNumberList([blocks], 1) and blocks > 0, f"标尺 {key} 的目标长度无效")
		rows.append(dict(ref, blocks=blocks, scale=blocks / span, check=check))

	basis = next((k for k in priority if any(r["kind"] == k and not r["check"] for r in rows)), None)
	Check(basis, "场地比例需要指定尺寸、格距或设计标尺")
	# 每个实物只选一条长基线，其余记录留作复核。
	chosen = {}
	for row in rows:
		key = row["reference"]
		if row["kind"] != basis or row["check"]:
			continue
		if key not in chosen or row["span"] > chosen[key]["span"]:
			chosen[key] = row
	base = median(row["scale"] for row in chosen.values())
	lower = max((r["scale"] for r in rows if r["kind"] == "minimum"), default=0)
	raised = basis == "design" and lower > base
	scale = lower if raised else base
	review = []
	conflict = False
	for row in rows:
		kind, key = row["kind"], row["reference"]
		predicted = row["span"] * scale
		delta = predicted - row["blocks"]
		tolerance = {"target": 0.5, "grid": 0.75, "design": max(1, 0.12 * row["blocks"]), "minimum": 0}[
			kind
		]
		ok = delta >= -1e-8 if kind == "minimum" else abs(delta) <= tolerance
		if kind == basis and not row["check"] and abs(row["span"] * base - row["blocks"]) > tolerance:
			conflict = True
			ok = False
		row.update(
			projected=round(predicted, 3),
			error=round(delta, 3),
			fitted=chosen.get(key) is row,
			consistent=ok,
		)
		if not ok:
			review.append(key)
	return {
		"status": "conflict" if conflict else "ready",
		"basis": basis,
		"scale": scale,
		"raised_to_minimum": raised,
		"references": rows,
		"review": sorted(set(review)),
	}


def LayoutSite(site, scales):
	"""拟合总图尺寸并给出场地区域坐标。"""
	Check("extent" in site and "bounds" not in site, "场地范围使用 extent 外边缘坐标")
	extent = site["extent"]
	Check(isRect(extent), "场地边界应按坐标递增排列")
	lo, hi = extent
	axes = site.get("axes", ["+x", "+z"])
	Check(
		isinstance(axes, list)
		and len(axes) == 2
		and all(a in ("+x", "-x", "+z", "-z") for a in axes)
		and axes[0][1] != axes[1][1],
		"需要两个不同的带方向水平轴",
	)
	origin = site.get("origin", [0, 0])
	Check(isIntList(origin, 2), "缺少世界坐标 X 和 Z 的最小值")
	spans = [b - a for a, b in zip(lo, hi)]
	report = fitSiteScale(site.get("references", []), scales, hypot(*spans))

	def projectXZ(point, cell=False):
		# 边界共用同一套坐标取整，标记点取所在方格。
		pos = list(origin)
		for i, axis in enumerate(axes):
			j = "xz".index(axis[1])
			d = point[i] - lo[i] if axis[0] == "+" else hi[i] - point[i]
			distance = d * report["scale"]
			pos[j] += min(report["size"][j] - 1, floor(distance)) if cell else floor(distance + 0.5)
		return pos

	def projectRect(box, name):
		Check(
			isRect(box) and all(a <= u < v <= b for a, u, v, b in zip(lo, *box, hi)),
			f"区域 {name} 无效或超出场地",
		)
		pairs = list(zip(projectXZ(box[0]), projectXZ(box[1])))
		start, end = [min(p) for p in pairs], [max(p) - 1 for p in pairs]
		size = [b - a + 1 for a, b in zip(start, end)]
		Check(min(size) > 0, f"区域 {name} 不足一格，请复核比例")
		return {"from": start, "to": end, "size": size}

	report.update(projectRect(extent, "site"))
	report["zones"] = {key: projectRect(box, key) for key, box in site.get("zones", {}).items()}
	report["group_targets"] = {}
	for label, zone in site.get("check_groups", {}).items():
		Check(label.strip() and zone in report["zones"], f"分组 {label} 对应的场地区域不存在")
		report["group_targets"][label] = report["zones"][zone]["size"]
	report["points"] = {}
	for key, point in site.get("points", {}).items():
		Check(
			IsNumberList(point, 2) and all(a <= q < b for a, q, b in zip(lo, point, hi)),
			f"标记点 {key} 超出场地范围",
		)
		report["points"][key] = projectXZ(point, cell=True)
	return report


def CheckSiteSize(bounds, target, exact=False):
	"""占地包含两端方块。近似目标允许少量收边和取整误差。"""
	Check((isIntList(target, 2) or isIntList(target, 3)) and min(target) > 0, "尺寸应为 XZ 或 XYZ")
	axes = (0, 2) if len(target) == 2 else (0, 1, 2)
	Check(type(exact) is bool, "精确尺寸开关应为布尔值")
	actual = [bounds[1][i] - bounds[0][i] + 1 for i in axes]
	delta = [a - t for a, t in zip(actual, target)]
	return {
		"actual": actual,
		"target": target,
		"delta": delta,
		"passed": all(abs(d) <= (0 if exact or t < 5 else max(1, round(0.02 * t))) for d, t in zip(delta, target)),
	}


def BuildingTargets(plan, targets):
	"""从定稿总图提取每栋房屋的范围，和常规分区共用一次落块统计。"""
	if "district" in plan:
		spec = plan["district"]
		Check(isinstance(spec, dict) and set(spec) <= {"focus"} and plan.get("building_layout"),
			"建筑群分析需要逐栋清单，district 可指定 focus")
		if "focus" in spec:
			Check(isinstance(spec["focus"], str) and spec["focus"] in plan["building_layout"], "主景建筑未登记")
	if "building_layout" not in plan:
		return targets
	layout = plan["building_layout"]
	Check(isinstance(layout, dict) and layout, "建筑清单不能为空")
	views = {v["id"] if isinstance(v, dict) else v for v in plan.get("views", [])}
	quality = plan.get("quality", {})
	marks = {p["id"]: p for p in quality.get("landmarks", [])}
	result = targets.copy()
	for name, row in layout.items():
		Check(isinstance(name, str) and name.strip() and isinstance(row, dict), "建筑需要独立编号及范围")
		box = row.get("bounds")
		Check(
			isinstance(box, list) and len(box) == 2 and all(isIntList(p, 2) for p in box)
			and all(a <= b for a, b in zip(*box)), f"{name} 平面边界无效",
		)
		Check(row.get("front") in ("north", "south", "east", "west", "unknown"), f"{name} 主立面方向无效")
		front = row["front"]
		if front != "unknown":
			mark = marks.get(row.get("front_mark"))
			Check(quality.get("strict") is True and mark and isIntList(mark.get("pos"), 3),
				f"{name} 需要严格验收和主立面地标")
			x, _, z = mark["pos"]
			(a, b), (c, d) = box
			side = {"north": z - b, "south": d - z, "west": x - a, "east": c - x}
			Check(min(side.values()) >= 0 and side[front] == min(side.values()), f"{name} 地标不在主立面一侧")
		inside = row.get("interior_views", [])
		Check(isinstance(inside, list) and all(k in views for k in inside), f"{name} 室内图编号无效")
		size = [b - a + 1 for a, b in zip(*box)]
		target = result.setdefault(name, size)
		Check((isIntList(target, 2) or isIntList(target, 3)) and [target[0], target[-1]] == size,
			f"{name} 分区尺寸与建筑清单不符")
	return result


def MeasureDistrict(owners, layout, groups):
	"""按最终归属比较旋转到正面的建筑外形，忽略材质与地坪高差。"""
	profiles = {key: ({}, {}) for key in layout}
	for (x, y, z), label in owners.items():
		if label not in profiles:
			continue
		row = layout[label]
		(a, b), (c, d) = row["bounds"]
		face = row["front"]
		if face == "east":
			u, v = z - b, c - x
		elif face == "south":
			u, v = c - x, d - z
		elif face == "west":
			u, v = d - z, x - a
		else:
			u, v = x - a, z - b
		top, front = profiles[label]
		top[u, v] = max(top.get((u, v), y), y)
		if face != "unknown":
			front[u, y] = min(front.get((u, y), v), v)
	roofs, walls = {}, {}
	for label in sorted(profiles):
		top, front = profiles.pop(label)
		high = max(top.values())
		info = groups[label]["profile"] = {"top_y": high}
		if not front:
			continue
		low = min(y for _, y in front)
		# 用完整投影比较，等高楼顶还需要检查墙面的凹凸和门窗位置。
		sky = frozenset((u, v, high - y) for (u, v), y in top.items())
		wall = frozenset((u, y - low, v) for (u, y), v in front.items())
		info["roof_group"] = roofs.setdefault(sky, label)
		info["front_group"] = walls.setdefault(wall, label)


def DistrictReport(plan, groups):
	"""汇总主景高差以及同形屋面、同形立面，供逐栋复核。"""
	rows = {k: groups[k]["profile"] for k in plan["building_layout"]}
	focus = plan["district"].get("focus")
	levels = {k: row["top_y"] for k, row in rows.items()}
	result = {"top_y": levels, "unknown_front": [k for k, row in rows.items() if "front_group" not in row]}
	if focus:
		result["focus"] = focus
		result["above_focus"] = {k: h - levels[focus] for k, h in levels.items() if h > levels[focus]}
	for field, key in (("roof_group", "same_roof"), ("front_group", "same_front")):
		byShape = {}
		for name, row in rows.items():
			if field in row:
				byShape.setdefault(row[field], []).append(name)
		result[key] = [names for names in byShape.values() if len(names) > 1]
	return result


def MeasureGroups(owners, targets, layout=None):
	"""后续图元可能覆盖前面的分区，只统计最终保留的结构方块。"""
	boxes = {}
	for pos, label in owners.items():
		if label not in boxes:
			boxes[label] = [list(pos), list(pos)]
		lo, hi = boxes[label]
		for axis in range(3):
			lo[axis] = min(lo[axis], pos[axis])
			hi[axis] = max(hi[axis], pos[axis])
	results = {}
	for label, target in targets.items():
		Check(label in boxes, f"分组 {label} 没有保留的结构方块")
		results[label] = CheckSiteSize(boxes[label], target)
		if layout and label in layout:
			actual = [[x, z] for x, _, z in boxes[label]]
			expected = layout[label]["bounds"]
			Check(actual == expected, f"{label} 实际范围 {actual}，参考范围 {expected}")
			results[label].update(bounds=actual, front=layout[label]["front"])
	return results
