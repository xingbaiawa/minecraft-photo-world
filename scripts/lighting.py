"""复核背光面和投影中的材质记录。"""

from collections import defaultdict
from statistics import median

from color import ColorDistance, LabColor
from plan_io import Check

shadeTypes = ("shade", "shadow")
lightTypes = (*shadeTypes, "lit", "occlusion", "glare", "unknown")


def checkRGB(rgb):
	Check(
		isinstance(rgb, list) and len(rgb) == 3 and all(type(v) is int and 0 <= v <= 255 for v in rgb),
		"色样应为三个 0 到 255 之间的整数",
	)


def usableSample(rgb):
	# 暗部噪声和高光截断会放大通道比值的误差。
	return min(rgb) >= 16 and max(rgb) < 250


def compareShade(row, refs):
	"""用同图相邻材质的明暗对估计各通道衰减，只校验原有候选。"""
	pairs = row["controls"]
	Check(row.get("light") in shadeTypes and "rgb" in row, "明暗对需要阴影区色样")
	Check(isinstance(pairs, list) and pairs, "缺少明暗对")
	ratios = []
	seen = set()
	for pair in pairs:
		Check(isinstance(pair, list) and len(pair) == 2, "明暗对应按受光、背光顺序填写")
		lit, dark = pair
		checkRGB(lit)
		checkRGB(dark)
		key = tuple(lit + dark)
		if key in seen or not usableSample(lit) or not usableSample(dark):
			continue
		seen.add(key)
		ratios.append([b / a for a, b in zip(lit, dark)])

	if len(ratios) < 2 or not usableSample(row["rgb"]):
		return {"status": "insufficient"}
	gain = [median(channel) for channel in zip(*ratios)]
	if min(gain) < 0.25 or max(gain) > 1.05 or median(gain) > 0.95:
		return {"status": "unstable"}
	if any(abs(value / base - 1) > 0.12 for ratio in ratios for value, base in zip(ratio, gain)):
		return {"status": "unstable"}

	color = [round(v / g) for v, g in zip(row["rgb"], gain)]
	if not usableSample(color):
		return {"status": "clipped"}
	if not refs:
		return {"status": "no_reference", "corrected": color}
	errors = [max(abs(a - b) for a, b in zip(color, rgb)) for rgb in refs]
	# 多处受光样本结论不一致时保留疑点。
	status = "match" if max(errors) <= 12 else "different" if min(errors) >= 28 else "uncertain"
	distances = [ColorDistance(LabColor(color), LabColor(rgb)) for rgb in refs]
	return {
		"status": status, "corrected": color, "error": [min(errors), max(errors)],
		"delta_e00": [round(min(distances), 3), round(max(distances), 3)],
		"gain": [round(g, 4) for g in gain],
	}


def ReviewLighting(rows, blocks):
	"""ReviewLighting 标记受光干扰和需拆分的表面，保留原始观测。"""
	refs = defaultdict(list)
	names = set()
	for row, block in zip(rows, blocks):
		row.pop("vote_confidence", None)
		row.pop("light_check", None)
		if "face" in row:
			Check(row["face"] in ("up", "down", "east", "west", "south", "north"), "色样所在表面方向无效")
		if "light" in row:
			Check(row["light"] in lightTypes, "受光类型无效")
		if "rgb" in row:
			checkRGB(row["rgb"])
		if row.get("light") == "lit" and row["excluded"] in (None, "missing_state"):
			names.add(block["name"])
			if "rgb" in row and usableSample(row["rgb"]):
				refs[row["group"], row.get("face")].append(row["rgb"])

	review = conflict = False
	for row, block in zip(rows, blocks):
		light = row.get("light")
		status = None
		if "controls" in row:
			row["light_check"] = compareShade(row, refs[row["group"], row.get("face")])
			status = row["light_check"]["status"]
			review |= status != "match"
		if light is None or light == "lit" or row["excluded"] not in (None, "missing_state"):
			continue
		if light not in shadeTypes:
			row["excluded"] = light
			continue
		if status == "different":
			conflict = True
			row["excluded"] = "light_conflict"
		elif names and block["name"] not in names:
			row["excluded"] = "shadow_match" if status == "match" else "shadow_conflict"
			review |= status != "match"
		elif status and status != "match":
			row["excluded"] = "light_uncertain"
		elif not set(row["cues"]) & {"texture", "pattern", "transparency", "flow"}:
			row["excluded"] = "shadow"
		else:
			row["vote_confidence"] = "medium"
	return review, conflict
