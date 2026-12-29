"""汇总各视角的材质、尺寸和树形记录，绑定建筑模板。"""

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from statistics import median

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from color import RankColors
from evidence import CollectEvidence, CompareEvidence, EvidenceSummary
from features import FeatureTypes
from fuse import PixelError
from lighting import ReviewLighting
from materials import ParseBlock
from measure import NewPlaneMap
from plan_io import Check, IsNumberList, ReadJSON, WriteJSON
from registry import BlockRegistry, FindBlocks, IsHalfSlab
from site_scale import LayoutSite
from samples import LoadSamples

visibleStates = {
	"weirdo_direction", "upside_down_bit", "pillar_axis", "facing_direction", "direction",
	"minecraft:cardinal_direction", "minecraft:facing_direction", "minecraft:block_face",
	"open_bit", "door_hinge_bit", "upper_block_bit", "head_piece_bit", "hanging",
	"liquid_depth", "lit", "torch_facing_direction", "rail_direction", "ground_sign_direction",
}
materialCues = {
	"shape",
	"joint",
	"texture",
	"pattern",
	"orientation",
	"attachment",
	"transparency",
	"flow",
	"color",
	"lighting",
}
blockCatalog = json.loads(
	(Path(__file__).resolve().parents[1] / "references" / "blocks.json").read_text(encoding="utf-8")
)
confidenceRank = {"low": 0, "medium": 1, "high": 2}


def hasText(value):
	return isinstance(value, str) and bool(value.strip())


def parseCandidate(spec):
	"""拆出方块名和显式状态，缺失的朝向或半格信息单独标记。"""
	out = ParseBlock(spec, explicit=True)
	name = out["name"]
	Check(name != "air", "空洞应在几何方案中标明")
	states = out.get("states", {})
	if name == "ladder" and "facing_direction" in states:
		Check(states["facing_direction"] in range(2, 6), "梯子需朝向水平面")
	# 轴向、连接与开合会影响外观，建造默认值不能作为观测证据。
	fields = BlockRegistry[name].get("states", {})
	needed = visibleStates.intersection(fields)
	if IsHalfSlab(name):
		needed.add("minecraft:vertical_half")
	if name in ("smooth_quartz", "quartz_block"):
		needed.discard("pillar_axis")
	if "wall_post_bit" in fields:
		needed.update(fields)
	if not needed.issubset(states):
		return out, "missing_state"
	return ParseBlock(out), None


def selectMaterial(votes):
	"""每组视角只取最高置信度的判断。单组观测需要高置信度。"""
	choices = {}
	clashes = []
	for group, entries in votes.items():
		rank = max(r for r, _ in entries)
		best = {key for r, key in entries if r == rank}
		if len(best) == 1:
			choices[group] = (best.pop(), rank)
		else:
			clashes.append(group)
	counts = Counter(key for key, _ in choices.values())
	status = "conflict" if clashes or choices else "uncertain"
	selected, support = None, []
	if counts:
		key, n = counts.most_common(1)[0]
		if n * 2 > len(choices):
			support = [g for g, (k, _) in choices.items() if k == key]
			if n > 1 or choices[support[0]][1] == confidenceRank["high"]:
				status = "consensus" if n > 1 else "single"
				selected = key
			elif not clashes:
				status = "uncertain"
	return {
		"status": status,
		"selected": selected,
		"independent": len(choices),
		"supporting_groups": support,
		"conflicting_groups": clashes,
		"dissent": [g for g in choices if g not in support],
	}


def materialHints(item):
	names = set()
	for row in item["observations"]:
		for spec in [row.get("block"), *row.get("alternatives", [])]:
			if spec is not None:
				names.add(parseCandidate(spec)[0]["name"])
	return [
		{"family": entry["family"], "inspect": entry["inspect"], "compare": entry["compare"]}
		for entry in blockCatalog
		if any(n in entry.get("names", []) or n.endswith(tuple(entry.get("suffix", []))) for n in names)
	]


def matchSurface(item):
	match = item.get("match")
	if match is None:
		return None
	keys = {"role", "shape", "family", "facing", "stage", "waxed"}
	Check(isinstance(match, dict) and match and set(match) <= keys, "材质筛选字段无效")
	Check(all(hasText(value) for key, value in match.items() if key != "waxed"), "材质特征无效")
	return {row["name"]: row["states"] for row in FindBlocks(**match)}


def fitsSurface(block, matches):
	if block["name"] not in matches:
		return False
	states = block.get("states", {})
	return all(states.get(k) == v for k, v in matches[block["name"]].items())


def identifyBlock(item, groups):
	matches = matchSurface(item)
	rows = []
	blocks = []
	names = defaultdict(list)
	states = defaultdict(list)
	Check(item.get("observations"), "每种表面材质都需要观测记录")
	for obs in item["observations"]:
		view, cues, confidence = obs["view"], obs["cues"], obs["confidence"]
		Check(hasText(view) and hasText(obs["at"]) and hasText(obs["note"]), "缺少视角、位置或观测依据")
		Check(
			isinstance(cues, list) and cues and set(cues) <= materialCues and confidence in confidenceRank,
			"材质特征或置信度无效",
		)
		group = groups.get(view, view)
		block, reason = parseCandidate(obs["block"]) if obs.get("block") is not None else (None, "unknown")
		for alt in obs.get("alternatives", []):
			parseCandidate(alt)
		if block and matches is not None and not fitsSurface(block, matches):
			reason = "feature_mismatch"
		elif block and not set(cues) - {"color", "lighting"}:
			reason = "color_only"
		elif block and confidence == "low":
			reason = "weak"
		blocks.append(block)
		rows.append(dict(obs, group=group, excluded=reason))

	review, conflict = ReviewLighting(rows, blocks)
	for row, block in zip(rows, blocks):
		group, reason = row["group"], row["excluded"]
		rank = confidenceRank[row.get("vote_confidence", row["confidence"])]
		if reason in (None, "missing_state"):
			names[group].append((rank, block["name"]))
		if not reason:
			states[group].append((rank, json.dumps(block, sort_keys=True)))

	identity = selectMaterial(names)
	result = selectMaterial(states)
	result.update(identity=identity, observations=rows)
	if conflict:
		identity.update(status="conflict", selected=None)
	selected = json.loads(result["selected"]) if result["selected"] else None
	if identity["status"] == "conflict" or (selected and identity["selected"] != selected["name"]):
		result["status"] = "conflict"
		selected = None
	if "assume" in item and selected is None:
		fallback = item["assume"]
		Check(hasText(fallback["reason"]), "缺少近似材质的选择依据")
		selected, problem = parseCandidate(fallback["block"])
		Check(problem != "missing_state", "近似材质应明确方块状态")
		Check(matches is None or fitsSurface(selected, matches), "近似材质与构件特征不符")
		result["assumption"] = fallback["reason"]
	if matches is not None:
		result["candidates"] = [{"name": n, "states": matches[n]} for n in sorted(matches)[:32]]
		result["candidate_count"] = len(matches)
		result["feature_review"] = not matches or any(r["excluded"] == "feature_mismatch" for r in rows)
	if review or (
		result["status"] in ("uncertain", "conflict")
		and any(row.get("light") not in (None, "lit") for row in rows)
	):
		result["light_review"] = True
	result["selected"] = selected
	for row in rows:
		if "rgb" in row:
			RankColors(row, item, BlockRegistry)
	return result


def measureRun(view, run, surfaces, project):
	"""在校正后的平面上数间隔，单独计算跨度。"""
	axis = run["axis"]
	axes = [a[1] for a in view["axes"]]
	Check(axis in axes, "测量段应沿平面坐标轴布置")
	i = axes.index(axis)
	count = run["count"]
	Check(type(count) is int and count > 0 and hasText(run["note"]), "缺少间隔数或计数依据")
	surface = run["surface"]
	Check(surface in surfaces, f"未知表面材质 {surface}")
	obs = [r for r in surfaces[surface]["observations"] if r["view"] == view["view"]]
	Check(obs, "该视角没有对应材质的观测记录")
	unit = run["unit"]
	Check(unit in ("grid", "slab_height"), "计量单位应为 grid 或 slab_height")
	a, b = run["from"], run["to"]
	Check(IsNumberList(a, 2) and IsNumberList(b, 2), "测量段两端应为像素坐标对")
	if unit == "slab_height":

		def isSlab(row):
			if row.get("block") is None or row["confidence"] == "low" or "shape" not in row["cues"]:
				return False
			name = parseCandidate(row["block"])[0]["name"]
			return IsHalfSlab(name)

		if axis != "y" or not any(map(isSlab, obs)):
			return {"reason": "unverified_slab_height"}
	if not any(set(r["cues"]) & {"joint", "shape", "pattern"} for r in obs):
		return {"reason": "no_grid_evidence"}
	length = count * (0.5 if unit == "slab_height" else 1)
	radius = PixelError(view)
	if math.dist(a, b) < max(4, 8 * radius):
		return {"reason": "too_short"}
	try:
		u, v = project(a), project(b)
		if min(u + v) < -1e-6 or max(u + v) > 1.000001:
			return {"reason": "outside"}
		delta = abs(u[i] - v[i])
		if delta < 1e-8 or abs(u[1 - i] - v[1 - i]) > 0.025:
			return {"reason": "off_axis"}
		span = length / delta

		# 两端点按误差范围移动，控制角每次只改一个。
		def error(p, value):
			return max(
				abs(project([p[0] + dx, p[1] + dy])[i] - value)
				for dx in (-radius, radius)
				for dy in (-radius, radius)
			)

		drift = error(a, u[i]) + error(b, v[i])
		if drift >= delta:
			return {"reason": "unstable"}
		cornerError = 0
		for j, (x, y) in enumerate(view["corners"]):
			for dx, dy in ((radius, 0), (-radius, 0), (0, radius), (0, -radius)):
				moved = list(view["corners"])
				moved[j] = [x + dx, y + dy]
				f = NewPlaneMap(moved, [1, 1])
				cornerError = max(cornerError, abs(length / abs(f(a)[i] - f(b)[i]) - span))
		sensitivity = length / (delta - drift) - span + cornerError
	except (ValueError, ZeroDivisionError):
		return {"reason": "unstable"}
	reason = "low_resolution" if sensitivity > max(0.75, 0.06 * span) else None
	return {"estimate": round(span, 4), "sensitivity": round(sensitivity, 4), "reason": reason}


def resolveSpan(rows):
	# 整边计数只定比例，留出独立计数的区段做校验。
	byGroup = defaultdict(list)
	checkRuns = []
	for row in rows:
		if row.get("check", False):
			checkRuns.append(row)
		elif not row.get("reason"):
			byGroup[row["group"]].append(row)
	result = {
		"status": "unusable",
		"span": None,
		"independent": len(byGroup),
		"runs": rows,
		"verification": "unchecked",
		"checked": 0,
	}
	if not byGroup:
		return result
	values = []
	fitted = []
	for group in byGroup.values():
		estimates = [r["estimate"] for r in group]
		if max(estimates) - min(estimates) > 0.75:
			result["status"] = "conflict"
			return result
		fitted.extend(group)
		values.append(min(group, key=lambda r: r["sensitivity"])["estimate"])
	if max(values) - min(values) > 0.75:
		result["status"] = "conflict"
		return result
	span = median(values)
	result.update(status="single" if len(values) == 1 else "consensus", span=span)
	failed = False
	for checkRun in checkRuns:
		if checkRun.get("reason"):
			continue
		if checkRun.get("full_span"):
			checkRun["reason"] = "full_span_not_independent"
			continue
		if not checkRun.get("reference"):
			checkRun["reason"] = "missing_reference"
			continue
		for row in fitted:
			if not row.get("reference") or checkRun["reference"] == row["reference"]:
				checkRun["reason"] = "missing_or_reused_reference"
				break
			if row["group"] == checkRun["group"]:
				if checkRun["plane"] != row["plane"]:
					checkRun["reason"] = "same_source_crop"
					break
				if (
					min(checkRun["interval"][1], row["interval"][1])
					> max(checkRun["interval"][0], row["interval"][0]) + 1e-6
				):
					checkRun["reason"] = "overlapping_count"
					break
		if checkRun.get("reason"):
			continue
		checkRun["span_error"] = round(abs(checkRun["estimate"] - span), 4)
		result["checked"] += 1
		failed |= checkRun["span_error"] > 0.75
	if result["checked"]:
		result["verification"] = "failed" if failed else "passed"
	return result


def resolveTreeForm(item, groups):
	"""树形和树种分别判断，遮挡处保留为待定。"""
	votes = defaultdict(list)
	rows = []
	Check(item.get("observations"), "缺少树木观测记录")
	for obs in item["observations"]:
		view, form = obs.get("view"), obs.get("form")
		confidence = obs.get("confidence")
		Check(
			hasText(view) and hasText(obs.get("at")) and hasText(obs.get("note")),
			"缺少视角、树木位置或可见结构说明",
		)
		Check(
			form in ("vanilla", "decorative", "uncertain") and confidence in confidenceRank,
			"树形或置信度无效",
		)
		group = groups.get(view, view)
		rows.append(dict(obs, group=group))
		if form != "uncertain" and confidenceRank[confidence]:
			votes[group].append((confidenceRank[confidence], form))
	result = selectMaterial(votes)
	result["observations"] = rows
	if result["dissent"] or result["conflicting_groups"]:
		result.update(status="conflict", selected=None)
	if not result["selected"] and "assume" in item:
		guess = item["assume"]
		Check(
			guess.get("form") in ("vanilla", "decorative") and hasText(guess.get("reason")),
			"缺少临时树形或选择依据",
		)
		result.update(selected=guess["form"], assumption=guess["reason"])
	return result


def SurveyViews(data):
	"""汇总材质、光照、格距和构件观察。"""
	groups = data.get("groups", {})
	Check(all(hasText(k) and hasText(v) for k, v in groups.items()), "视角分组无效")
	Check(data.get("surfaces"), "没有表面材质")
	surfaces = {}
	for name, item in data["surfaces"].items():
		Check(re.fullmatch(r"[\w.-]+", name), f"表面材质编号 {name} 无效")
		surfaces[name] = identifyBlock(item, groups)
		surfaces[name]["visual_checks"] = materialHints(item)
	runs = {}
	ids = set()
	for view in data.get("planes", []):
		face, ident, source = view["face"], view["id"], view["view"]
		Check(
			hasText(face) and hasText(source) and hasText(ident) and ident not in ids, "平面编号或视角无效"
		)
		ids.add(ident)
		axes = view["axes"]
		Check(
			len(axes) == 2
			and all(a in ("+x", "-x", "+y", "-y", "+z", "-z") for a in axes)
			and axes[0][1] != axes[1][1],
			"需要两个不同的带方向坐标轴",
		)
		axes = {a[1] for a in axes}
		if face not in runs:
			runs[face] = {axis: [] for axis in sorted(axes)}
		Check(axes == runs[face].keys(), "同一立面应使用相同世界坐标轴")
		corners = view["corners"]
		Check(len(corners) == 4 and all(IsNumberList(p, 2) for p in corners), "平面角点无效")
		project = NewPlaneMap(corners, [1, 1])
		for run in view.get("runs", []):
			Check(type(run.get("check", False)) is bool, "check 应为布尔值")
			if "reference" in run:
				Check(hasText(run["reference"]), "缺少实物标尺名称")
			measured = measureRun(view, run, surfaces, project)
			if measured["reason"] is None:
				i = [a[1] for a in view["axes"]].index(run["axis"])
				values = sorted(project(run[k])[i] for k in ("from", "to"))
				measured["interval"] = (
					values if view["axes"][i][0] == "+" else [1 - values[1], 1 - values[0]]
				)
				measured["full_span"] = measured["interval"][1] - measured["interval"][0] >= 0.995
			row = {**run, **measured, "plane": ident, "view": source, "group": groups.get(source, source)}
			runs[face][run["axis"]].append(row)
	scales = {k: {axis: resolveSpan(rows) for axis, rows in axes.items()} for k, axes in runs.items()}
	review = [
		k
		for k, v in surfaces.items()
		if v["status"] in ("uncertain", "conflict")
		or v.get("feature_review")
		or v.get("light_review")
		or any(d["dissent"] or d["conflicting_groups"] for d in (v, v["identity"]))
	]
	result = {"surfaces": surfaces, "review": review, "scales": scales}
	if any("light" in row for v in surfaces.values() for row in v["observations"]):
		result["light_review"] = [k for k, v in surfaces.items() if v.get("light_review")]
	if "components" in data:
		result["components"] = CollectEvidence(data["components"], groups)
	if "site" in data:
		result["site"] = LayoutSite(data["site"], scales)
	if data.get("trees"):
		trees = {name: resolveTreeForm(item, groups) for name, item in data["trees"].items()}
		result.update(
			trees=trees,
			tree_review=[name for name, row in trees.items() if row["status"] in ("uncertain", "conflict")],
		)
	return result


def BuildPlanes(data, report):
	"""将校正的平面和格距转换为融合标注。"""
	planes = []
	for view in data.get("planes", []):
		if not view.get("points"):
			continue
		face = view["face"]
		span = [report["scales"][face][a[1]]["span"] for a in view["axes"]]
		Check(None not in span, f"立面 {face} 的比例未确定")
		Check(
			all(report["scales"][face][a[1]]["verification"] != "failed" for a in view["axes"]),
			f"立面 {face} 未通过独立尺度校验",
		)
		Check(IsNumberList(view.get("origin"), 3), "地标平面缺少世界坐标原点")
		planeData = {k: view[k] for k in ("id", "axes", "origin", "corners", "points")}
		planes.append(
			dict(
				planeData,
				pixel_error=PixelError(view),
				span=span,
				group=data.get("groups", {}).get(view["view"], view["view"]),
			)
		)
	Check(planes, "没有带地标的平面")
	return {"planes": planes}


def bindSite(plan, site):
	Check(site["status"] == "ready", "场地标尺存在冲突，无法绑定")

	def checkTarget(target, size):
		Check(
			isinstance(target, list) and len(target) in (2, 3) and [target[0], target[-1]] == size,
			"场地或分区尺寸已变化，请从原模板重新绑定",
		)

	checkTarget(plan.setdefault("site_target", site["size"]), site["size"])
	for label, size in site["group_targets"].items():
		checkTarget(plan.setdefault("group_targets", {}).setdefault(label, size), size)
	if site["basis"] == "design":
		for row in site["references"]:
			if row["fitted"] or (
				row["kind"] == "minimum" and site["raised_to_minimum"] and row["scale"] == site["scale"]
			):
				plan.setdefault("inference_notes", []).append(row["note"])


def bindCheckpoints(plan, resolveMarker):
	if "spawn" in plan:
		plan["spawn"] = resolveMarker(plan["spawn"])
	if "checkpoints" in plan:
		plan["checkpoints"] = list(map(resolveMarker, plan["checkpoints"]))

	for row in plan.get("quality", {}).get("routes", []):
		if "start" in row:
			row["start"] = resolveMarker(row["start"])
		row["goals"] = list(map(resolveMarker, row["goals"]))
		boxes = list(row.get("avoid", []))
		if "within" in row:
			boxes.append(row["within"])
		for box in boxes:
			for key in ("from", "to"):
				box[key] = resolveMarker(box[key])
	for row in plan.get("quality", {}).get("rooms", []):
		row["entry"] = resolveMarker(row["entry"])
		for front in row.get("fronts", []):
			front["pos"] = resolveMarker(front["pos"])
	for name in ("lights", "landmarks"):
		for row in plan.get("quality", {}).get(name, []):
			row["pos"] = resolveMarker(row["pos"])


def bindEvidence(part, report):
	key = part["evidence"]
	rec = report.get("components", {}).get(key)
	Check(rec and rec["status"] != "conflict", f"构件 {key} 缺失或有冲突")
	if "observed_value" in part:
		Check(part["observed_value"] == rec["value"], f"构件 {key} 的观测值已变化")
	part["observed_value"] = rec["value"]


def bindTree(part, report, plan, noted):
	kind = part.get("type")
	ident = part.get("tree_id")
	Check(hasText(ident) and ident in report.get("trees", {}), "树木或林地缺少有效的 tree_id")
	rec = report["trees"][ident]
	Check(rec["selected"], f"树木 {ident} 的观测或推断不足")
	Check(
		rec["selected"] != "decorative" or kind == "custom_tree",
		f"装饰树 {ident} 缺少枝干和树冠设计",
	)
	if ident not in noted and "assumption" in rec:
		plan.setdefault("inference_notes", []).append(f"{ident}: {rec['assumption']}")
		noted.add(ident)


def bindBlockState(block, report):
	# 材质已确认而朝向等状态待定时，由模板补齐状态。
	alias = block["name"]
	rec = report["surfaces"].get(alias[1:])
	Check(
		rec and rec["identity"]["selected"] and rec["status"] == "uncertain",
		f"材质 {alias} 需要已确认名称且状态待定",
	)
	block["name"] = rec["identity"]["selected"]
	Check(
		block.get("states") and parseCandidate(block)[1] is None, f"请补全材质 {alias} 的方块状态"
	)


def bindPartPosition(part, site, resolveMarker):
	if part.get("type") == "room":
		part["entry"] = resolveMarker(part["entry"])
		if "keep" in part:
			part["keep"] = list(map(resolveMarker, part["keep"]))
	for key in ("pos", "center", "origin"):
		if key in part:
			part[key] = resolveMarker(part[key])
	for key in ("from", "to"):
		ref = part.get(key)
		if isinstance(ref, dict) and "zone" in ref:
			Check(site and ref["zone"] in site["zones"], f"未知的场地区域 {ref['zone']}")
			Check(set(ref) == {"zone", "y"} and type(ref["y"]) is int, "区域角点应包含 zone 和整数 y")
			x, z = site["zones"][ref["zone"]][key]
			part[key] = [x, ref["y"], z]


def partMaterials(part):
	kind = part.get("type")
	if kind == "terrain":
		for pad in part.get("terraces", []):
			yield pad.get("surface")
	if kind == "road" and "grade" in part:
		yield part["grade"]["fill"]
	if kind == "pattern":
		legend = part.get("legend")
		Check(isinstance(legend, dict), "图案需要 legend 材质表")
		yield from legend.values()
	if kind == "facade":
		for row in part.get("panels", []):
			for field in ("wall", "glass", "trim", "mullion", "canopy", "infill"):
				yield row.get(field)
	if kind == "room":
		yield from part.get("furniture", [])
	if kind in FeatureTypes:
		for field in (
			"frame", "wall", "glass", "trim", "mullion", "ridge", "cover", "gable",
			"surface", "rock", "bank", "water", "curb", "stripe", "base", "pole",
			"beam", "visor", "light", "seat", "panel",
		):
			yield part.get(field)
	if kind == "custom_tree":
		for crown in part.get("crowns", []):
			Check(isinstance(crown, dict), "树冠缺少 at 或 radii")
			yield crown.get("leaves")
	for field in ("block", "under", "accent", "trunk", "leaves"):
		yield part.get(field)
	yield from part.get("mix", {})


def BindTemplate(template, report):
	"""把选定材质及场地坐标绑定到建筑方案。"""
	plan = deepcopy(template)
	palette = plan.setdefault("palette", {})
	used = set()
	noted = set()
	site = report.get("site")
	plan["survey_summary"] = {
		k: len(report.get(k, [])) for k in ("surfaces", "review", "trees", "tree_review")
	}
	if "light_review" in report:
		plan["survey_summary"]["light_review"] = len(report["light_review"])
	if "components" in report:
		plan["evidence_summary"] = EvidenceSummary(report["components"])
	if site:
		bindSite(plan, site)

	def resolveMarker(ref):
		if not isinstance(ref, dict) or "site_point" not in ref:
			return ref
		name = ref["site_point"]
		Check(
			site and name in site["points"] and set(ref) == {"site_point", "y"} and type(ref["y"]) is int,
			"应指定已知的 site_point 和整数 y",
		)
		x, z = site["points"][name]
		return [x, ref["y"], z]

	def bindPart(part):
		if "evidence" in part:
			bindEvidence(part, report)
		bindPartPosition(part, site, resolveMarker)
		if part.get("type") in ("tree", "grove", "custom_tree") and (report.get("trees") or "tree_id" in part):
			bindTree(part, report, plan, noted)
		block = part.get("block")
		if isinstance(block, dict) and str(block.get("name", "")).startswith("$"):
			bindBlockState(block, report)
		for key in partMaterials(part):
			if isinstance(key, str) and key.startswith("$"):
				used.add(key)
		for child in part.get("parts", []):
			bindPart(child)
		if "part" in part:
			bindPart(part["part"])

	bindCheckpoints(plan, resolveMarker)
	for part in plan.get("parts", []) + plan.get("blocks", []):
		bindPart(part)
	for key in sorted(used):
		Check(key not in palette, f"模板已占用保留的材质别名 {key}")
		record = report["surfaces"].get(key[1:])
		Check(record and record["selected"], f"材质 {key} 尚未确定")
		palette[key] = record["selected"]
		if "assumption" in record:
			plan.setdefault("inference_notes", []).append(f"{key}: {record['assumption']}")
	return plan


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("input", type=Path)
	parser.add_argument("output", type=Path)
	parser.add_argument("--planes", type=Path)
	parser.add_argument("--previous", type=Path, help="上一版测量报告")
	parser.add_argument("--template", type=Path)
	parser.add_argument("--plan", type=Path)
	args = parser.parse_args()
	Check(bool(args.template) == bool(args.plan), "--template 和 --plan 需同时指定")
	data = ReadJSON(args.input)
	LoadSamples(data, args.input.parent)
	report = SurveyViews(data)
	if args.previous:
		old = ReadJSON(args.previous)
		report["component_changes"] = CompareEvidence(
			old.get("components", {}), report.get("components", {})
		)
	if "components" in report:
		print("构件", EvidenceSummary(report["components"]))
	WriteJSON(args.output, report)
	print(len(report["surfaces"]), "种材质，待复核", ", ".join(report["review"]) or "无")
	if report.get("light_review"):
		print("光照待复核", ", ".join(report["light_review"]))
	if "site" in report:
		site = report["site"]
		print(
			"场地尺寸 XZ",
			site["size"],
			site["basis"],
			site["status"],
			"待复核",
			", ".join(site["review"]) or "无",
		)
	if "trees" in report:
		print(len(report["trees"]), "种树形，待复核", ", ".join(report["tree_review"]) or "无")
	for face, axes in report["scales"].items():
		for axis, row in axes.items():
			if row["runs"]:
				print(face, axis, row["span"], row["status"], row["verification"])
	if args.planes:
		WriteJSON(args.planes, BuildPlanes(data, report))
	if args.template:
		template = ReadJSON(args.template)
		WriteJSON(args.plan, BindTemplate(template, report))


if __name__ == "__main__":
	main()
