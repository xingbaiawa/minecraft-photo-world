"""根据各视角的采样点比较同一分区的局部修改。"""

import argparse
import sys
from collections import defaultdict
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from build import CheckWalkPath
from build_task import CompilePlan, NewGroupCompiler
from camera import NewRayTracer, RenderCamera
from build_helper import BlockBounds
from plan_io import Check, IsNumberList, ReadJSON, WriteJSON
from pose import Calibrated, CameraRay, PixelPos
from preview import WritePNG
from quality import CheckQuality, CheckRegion, InRegion, ResolveSpawn
from registry import BlockStates
from site_scale import CheckSiteSize
from support import CheckSupport


def outlineSamples(view):
	"""整条扫描线使用同一复核标记，两侧背景一起参与判定。"""
	samples = list(view.get("probes", []))
	Check(all("outline" not in p for p in samples), "outline 为内部字段")
	for index, row in enumerate(view.get("outlines", [])):
		axis, at = row["axis"], row["at"]
		start, end = row["span"]
		step, margin = row.get("step", 2), row.get("margin", 3)
		Check(
			axis in ("u", "v") and IsNumberList([at, start, end, step], 4) and end > start and step >= 1
			and type(margin) is int and 1 <= margin <= 64 and end - start <= 8192 * step,
			"轮廓方向、跨度、采样间距或外侧点数无效",
		)
		count = max(1, round((end - start) / step))
		Check(len(samples) + count + 2 * margin <= 16384, "单视角采样点过多")
		for i in range(-margin, count + margin):
			t = start + (end - start) * (i + 0.5) / count
			samples.append({
				"uv": [t, at] if axis == "u" else [at, t],
				"outline": index,
				"axis": axis,
				"inside": 0 <= i < count,
				"expect": row.get("expect", ["*"]),
				**{k: row[k] for k in ("states", "label") if k in row},
				"check": row.get("check", False),
				**({"depth": row["depth"]} if "depth" in row else {}),
			})
	return samples


def summarizeOutlines(rows):
	groups = defaultdict(list)
	for row in rows:
		if "outline" in row:
			groups[row["outline"]].append(row)
	results = []
	for index, samples in groups.items():
		axis = samples[0]["axis"]
		k = 0 if axis == "u" else 1
		desired = [r["uv"][k] for r in samples if r["inside"]]
		actual = [r["uv"][k] for r in samples if r["foreground"]]
		common = sum(r["inside"] and r["foreground"] for r in samples)
		step = samples[1]["uv"][k] - samples[0]["uv"][k]
		item = {
			"outline": index, "axis": axis, "samples": len(samples),
			"iou": round(common / (len(desired) + len(actual) - common), 5),
			"clipped": samples[0]["foreground"] or samples[-1]["foreground"],
		}
		if actual:
			item["edge_error_px"] = [round(actual[i] - desired[i], 3) for i in (0, -1)]
			if not item["clipped"]:
				width = actual[-1] - actual[0] + step
				item["span_ratio"] = round((desired[-1] - desired[0] + step) / width, 4)
		results.append(item)
	return results


def PrepareViews(data, folder):
	"""加载相机，展开各视角的轮廓并校验采样点。"""
	views, ids, used = [], set(), set()
	for view in data["views"]:
		name = view["id"]
		Check(name and name not in ids, "视角编号为空或重复")
		ids.add(name)
		cam = view["camera"]
		if isinstance(cam, str):
			cam = ReadJSON(folder / cam)
		Check("alignment" not in cam, "复核相机应使用模型坐标")
		samples = outlineSamples(view)
		Check(samples, "缺少采样点或轮廓")
		for item in samples:
			u, v = PixelPos(item["uv"], cam["size"])
			w, h = cam["size"]
			eye, ray = CameraRay(cam, (u, v))
			pos = tuple(round(n, 8) for n in (*eye, *ray))
			Check(pos not in used, "采样点重复")
			used.add(pos)
			Check(0 <= u < w and 0 <= v < h, "采样点在图像范围外")
			allowed = item["expect"]
			Check(
				isinstance(allowed, list) and allowed and all(isinstance(s, str) and s for s in allowed),
				"expect 应列出方块名，* 表示任意方块，air 表示未命中",
			)
			if "outline" in item:
				Check("air" not in allowed, "轮廓前景不能包含空气")
			Check(type(item.get("check", False)) is bool, "check 标志无效")
			if "states" in item:
				Check(isinstance(item["states"], dict) and item["states"] and not {"air", "*"} & set(allowed),
					"状态核查需要明确的方块名称和状态")
				for material in allowed:
					BlockStates(material, item["states"])
			if "depth" in item:
				a, b = item["depth"]
				Check(IsNumberList([a, b], 2) and 0 <= a <= b, "深度范围无效")
		views.append((name, cam, samples))
	Check(views, "至少需要一个视角")
	return views


def scoreViews(blocks, views, holdout):
	scores = {}
	for name, cam, probes in views:
		trace = NewRayTracer(blocks, cam)
		rows = []
		for item in probes:
			if item.get("check", False) != holdout:
				continue
			hit = trace(*item["uv"])
			material, depth, pos = hit[:3] if hit else ("air", None, None)
			allowed = item["expect"]
			good = material in allowed or ("*" in allowed and hit is not None)
			if "depth" in item:
				a, b = item["depth"]
				good = good and depth is not None and a <= depth <= b
			extra = {}
			if "label" in item:
				extra["label"] = item["label"]
			if "depth" in item:
				extra["expected_depth"] = item["depth"]
			if "states" in item:
				props = dict(blocks.get(pos)[1]) if hit else {}
				extra.update(expected_states=item["states"], actual_states=props)
				good = good and all(
					k in props and type(props[k]) is type(v) and props[k] == v for k, v in item["states"].items()
				)
			rows.append(
				{
					**extra,
					"uv": item["uv"],
					"expect": allowed,
					"actual": material,
					"hit": pos,
					"passed": good,
					"depth": round(depth, 3) if hit else None,
					"check": holdout,
				}
			)
			if "outline" in item:
				rows[-1].update(
					outline=item["outline"], axis=item["axis"], inside=item["inside"],
					foreground=good, passed=good == item["inside"],
				)
		scores[name] = {
			"tests": rows,
			"misses": sum(not r["passed"] for r in rows),
			"outlines": summarizeOutlines(rows),
		}
	return scores


def missCount(scores):
	return sum(v["misses"] for v in scores.values())


def isImproved(before, after):
	if missCount(after) >= missCount(before):
		return False
	for key, old in before.items():
		new = after[key]
		if new["misses"] > old["misses"]:
			return False
		if any(a["iou"] > b["iou"] for a, b in zip(old["outlines"], new["outlines"])):
			return False
		for a, b in zip(old["tests"], new["tests"]):
			if "outline" not in a and a["passed"] and not b["passed"]:
				return False
	return True


def planOptions(search):
	offsets = search.get("offsets", [])
	variants = search.get("variants", [])
	Check(1 <= len(offsets) + len(variants) <= 32, "需要 1 到 32 个局部修改方案")
	seen = set()
	for shift in offsets:
		Check(IsNumberList(shift, 3) and all(type(n) is int for n in shift), "平移量必须为整数")
		if any(shift) and tuple(shift) not in seen:
			seen.add(tuple(shift))
			yield shift, None
	for row in variants:
		key = row.get("id")
		parts = row.get("parts")
		Check(
			isinstance(key, str)
			and key
			and key not in seen
			and isinstance(parts, list)
			and parts
			and all(isinstance(p, dict) for p in parts),
			"备选方案需要唯一编号和有效的 parts",
		)
		seen.add(key)
		yield key, parts


def protectedBlocks(blocks, boxes):
	if not boxes:
		return {}
	return {p: m for p, m in blocks.items() if any(InRegion(p, b) for b in boxes)}


def comparePlans(plan, views, search=None, *, trainingOnly=False):
	base = CompilePlan(plan)
	start = CheckWalkPath(base, plan)
	baseline = scoreViews(base, views, False)
	checks = {} if trainingOnly else scoreViews(base, views, True)
	health = CheckSupport(base)
	report = {
		"before": baseline,
		"checks": checks,
		"structure": health,
		"status": "diagnostic",
		"trials": [],
	}
	if not search:
		return report, plan
	if any(not Calibrated(cam) for _, cam, _ in views):
		report["status"] = "camera_needs_check"
		return report, plan
	if not all(v["tests"] for v in (*baseline.values(), *checks.values())):
		report["status"] = "missing_probes"
		return report, plan
	groups = [
		i
		for i, g in enumerate(plan["parts"])
		if g.get("type") == "group" and g.get("label") and g["label"] == search["label"]
	]
	Check(len(groups) == 1, "顶层分组名称缺失或重复")
	index = groups[0]
	origin = plan["parts"][index].get("offset", [0, 0, 0])
	boxes = [CheckRegion(r) for r in search.get("protect", [])]
	frozen = protectedBlocks(base, boxes)
	prev = CheckQuality(base, plan, start, health)
	report["quality_before"] = prev
	winner, lowest, tied = None, missCount(baseline), False
	rounds = search.get("rounds", 1)
	Check(type(rounds) is int and 1 <= rounds <= 4, "纠偏轮数应在 1 到 4 之间")
	Check(rounds == 1 or not search.get("variants"), "多轮纠偏仅支持平移")
	cache = len(base) <= 750000 and index > 0
	del base
	compileGroup = NewGroupCompiler(plan, index) if cache else None
	options = list(planOptions(search))
	center = [0, 0, 0]
	reference = baseline
	for step in range(rounds):
		previous = lowest
		tied = False
		for shift, parts in options:
			candidate = dict(plan, parts=plan["parts"].copy())
			group = candidate["parts"][index] = plan["parts"][index].copy()
			if parts is None:
				shift = [a + b for a, b in zip(center, shift)]
				group["offset"] = [x + d for x, d in zip(origin, shift)]
				trial = {"shift": shift}
			else:
				group.pop("part", None)
				group["parts"] = parts
				trial = {"variant": shift}
			trial["round"] = step + 1
			report["trials"].append(trial)
			try:
				groups = {}
				if compileGroup:
					blocks = compileGroup(group, groups)
				else:
					blocks = CompilePlan(candidate, groupReport=groups)
				Check(all(row["passed"] for row in groups.values()), "分区尺寸不符")
				if "site_target" in candidate:
					bounds = BlockBounds(blocks)
					Check(CheckSiteSize(bounds, candidate["site_target"], candidate.get("exact_size", False))["passed"], "场地尺寸不符")
				Check(protectedBlocks(blocks, boxes) == frozen, "保护区域内的方块发生变化")
				result = scoreViews(blocks, views, False)
				trial["misses"] = missCount(result)
				if not isImproved(reference, result) or missCount(result) > lowest:
					continue
				if ResolveSpawn(blocks, candidate) != start:
					trial["rejected"] = "spawn_changed"
					continue
				support = CheckSupport(blocks)
				if any(support[k] > health[k] for k in ("components", "missing_supports", "detached_blocks")):
					trial["rejected"] = "support_regression"
					continue
				current = CheckQuality(blocks, candidate, start, support)
				Check(
					not (set(current["traversability"]["missed"]) - set(prev["traversability"]["missed"]))
					and not (set(current["failed"]) - set(prev["failed"]))
					and (current["strict_spawn"] or not prev["strict_spawn"]),
					"修改后出现新的验收问题",
				)
				if missCount(result) == lowest:
					tied = True
				else:
					lowest, tied = missCount(result), False
					winner = candidate, shift, result, support, current
			except (ValueError, KeyError, TypeError) as exc:
				trial["rejected"] = str(exc)
			finally:
				blocks = None
		if tied or lowest == previous or lowest == 0:
			break
		center, reference = winner[1:3]
	del compileGroup
	if not winner or tied:
		report["status"] = "ambiguous" if tied else "no_improvement"
		return report, plan
	candidate, shift, result, support, current = winner
	if trainingOnly:
		report.update(status="selected", proposed=shift, after=result)
		return report, candidate
	# 只对筛选出的唯一方案做一次独立复核。
	after = scoreViews(CompilePlan(candidate), views, True)
	report.update(
		proposed=shift, after=result, checks_after=after, structure_after=support, quality_after=current
	)
	if not isImproved(checks, after):
		report["status"] = "not_confirmed"
		return report, plan
	report["status"] = "accepted"
	return report, candidate


def ReviewChanges(plan, views, searches, blocks=None):
	"""逐组筛选修改。整轮只在最终方案上验证预留点，失败时返回输入方案。"""
	Check(isinstance(searches, list) and len(searches) <= 32, "每轮最多复核 32 组修改")
	if blocks is None:
		blocks = CompilePlan(plan)
	before = scoreViews(blocks, views, False)
	checks = scoreViews(blocks, views, True)
	del blocks
	report = {"status": "diagnostic", "before": before, "checks": checks, "steps": []}
	if not searches:
		return report, plan
	if any(not Calibrated(cam) for _, cam, _ in views):
		report["status"] = "camera_needs_check"
		return report, plan
	if not all(r["tests"] for r in (*before.values(), *checks.values())):
		report["status"] = "missing_probes"
		return report, plan
	protect = [box for search in searches for box in search.get("protect", [])]
	chosen = plan
	for search in searches:
		trial, chosen = comparePlans(chosen, views, dict(search, protect=protect), trainingOnly=True)
		step = {k: trial[k] for k in ("status", "trials", "proposed") if k in trial}
		report["steps"].append(dict(step, label=search["label"]))
	if chosen is plan:
		report["status"] = "no_improvement"
		return report, plan

	blocks = CompilePlan(chosen)
	result = scoreViews(blocks, views, False)
	after = scoreViews(blocks, views, True)
	report.update(after=result, checks_after=after)
	if not isImproved(before, result) or not isImproved(checks, after):
		report["status"] = "not_confirmed"
		return report, plan
	report["status"] = "accepted"
	return report, chosen


def drawProbes(blocks, views, dest, plan, scores, checks, width):
	for i, (name, cam, _) in enumerate(views):
		w, h = cam["size"]
		height = max(1, round(width * h / w))
		config = dict(cam, size=[width, height], samples=1, textured=False)
		pixels = RenderCamera(blocks, config, None, plan.get("colors"))
		for item in scores[name]["tests"] + checks[name]["tests"]:
			u, v = item["uv"]
			x, y = int(u * width / w), int(v * height / h)
			color = bytes.fromhex("24d599" if item["passed"] else "ff4253")
			if "outline" in item:
				k = y * (width * 3 + 1) + 1 + 3 * x
				pixels[k : k + 3] = color
				continue
			for a in range(-5, 6):
				for b in range(-5, 6):
					d = max(abs(a), abs(b)) if item["check"] else abs(a) + abs(b)
					if d in (4, 5) and 0 <= x + a < width and 0 <= y + b < height:
						k = (y + b) * (width * 3 + 1) + 1 + 3 * (x + a)
						pixels[k : k + 3] = color
		WritePNG(dest / f"view-{i + 1:02d}.png", width, height, pixels)


def ReviewPlan(plan, data, folder, output, width):
	"""筛选局部候选并保留未通过改进验证的方案。"""
	views = PrepareViews(data, folder)
	Check("search" not in data or "searches" not in data, "不能同时使用 search 和 searches")
	if "searches" in data:
		report, chosen = ReviewChanges(plan, views, data["searches"])
	else:
		report, chosen = comparePlans(plan, views, data.get("search"))
	output.mkdir(parents=True, exist_ok=False)

	def saveReport(filename, obj):
		WriteJSON(output / filename, obj)

	saveReport("report.json", report)
	if width:
		drawProbes(CompilePlan(plan), views, output, plan, report["before"], report["checks"], width)
	if report["status"] == "accepted":
		saveReport("candidate.json", chosen)
		if width:
			(output / "candidate").mkdir()
			drawProbes(
				CompilePlan(chosen),
				views,
				output / "candidate",
				chosen,
				report["after"],
				report["checks_after"],
				width,
			)
	return report


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("plan", type=Path)
	parser.add_argument("probes", type=Path)
	parser.add_argument("output", type=Path)
	parser.add_argument("--width", type=int, default=640)
	args = parser.parse_args()
	Check(0 <= args.width <= 2400, "预览宽度应在 0 到 2400 之间，0 表示跳过绘图")
	data = ReadJSON(args.probes)
	plan = ReadJSON(args.plan)
	print(ReviewPlan(plan, data, args.probes.parent, args.output, args.width)["status"])


if __name__ == "__main__":
	main()
