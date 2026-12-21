"""根据各视角的采样点比较同一分区的局部修改。"""

import argparse
import sys
from copy import deepcopy
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from build import CheckWalkPath
from build_task import CompilePlan
from camera import NewRayTracer, RenderCamera
from plan_io import Check, IsNumberList, ReadJSON, WriteJSON
from pose import PixelPos
from preview import WritePNG
from quality import CheckQuality, CheckRegion, InRegion
from site_scale import CheckSiteSize
from support import CheckSupport


def prepareViews(data, folder):
	views, ids, used = [], set(), set()
	for view in data["views"]:
		name = view["id"]
		Check(name and name not in ids, "视角编号为空或重复")
		ids.add(name)
		cam = view["camera"]
		if isinstance(cam, str):
			cam = ReadJSON(folder / cam)
		Check("alignment" not in cam, "复核相机应使用模型坐标")
		Check(view["probes"], "缺少采样点")
		key = tuple(cam["eye"] + [cam["down"], cam["yaw"], cam["hfov"]])
		for item in view["probes"]:
			u, v = PixelPos(item["uv"], cam["size"])
			w, h = cam["size"]
			pos = key + (round(u / w, 6), round(v / w, 6), round(w / h, 6))
			Check(pos not in used, "采样点重复")
			used.add(pos)
			Check(0 <= u < w and 0 <= v < h, "采样点在图像范围外")
			allowed = item["expect"]
			Check(
				isinstance(allowed, list) and allowed and all(isinstance(s, str) and s for s in allowed),
				"expect 应列出方块名，* 表示任意方块，air 表示未命中",
			)
			Check(type(item.get("check", False)) is bool, "check 标志无效")
			if "depth" in item:
				a, b = item["depth"]
				Check(IsNumberList([a, b], 2) and 0 <= a <= b, "深度范围无效")
		views.append((name, cam, view["probes"]))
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
			rows.append(
				{
					"uv": item["uv"],
					"expect": allowed,
					"actual": material,
					"hit": pos,
					"passed": good,
					"depth": round(depth, 3) if hit else None,
					"check": holdout,
				}
			)
		scores[name] = {"tests": rows, "misses": sum(not r["passed"] for r in rows)}
	return scores


def missCount(scores):
	return sum(v["misses"] for v in scores.values())


def isImproved(before, after):
	return missCount(after) < missCount(before) and all(
		after[k]["misses"] <= v["misses"] for k, v in before.items()
	)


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


def comparePlans(plan, views, search=None):
	base = CompilePlan(plan)
	start = CheckWalkPath(base, plan)
	baseline = scoreViews(base, views, False)
	checks = scoreViews(base, views, True)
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
	if any(
		cam.get("fit", {}).get("status") != "passed" and ("fit" in cam or cam.get("calibrated") is not True)
		for _, cam, _ in views
	):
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
	del base
	for shift, parts in planOptions(search):
		candidate = deepcopy(plan)
		group = candidate["parts"][index]
		if parts is None:
			group["offset"] = [x + d for x, d in zip(origin, shift)]
			trial = {"shift": shift}
		else:
			group.pop("part", None)
			group["parts"] = deepcopy(parts)
			trial = {"variant": shift}
		report["trials"].append(trial)
		try:
			groups = {}
			blocks = CompilePlan(candidate, groupReport=groups)
			Check(all(row["passed"] for row in groups.values()), "分区尺寸不符")
			if "site_target" in candidate:
				bounds = [tuple(fn(p[i] for p in blocks) for i in range(3)) for fn in (min, max)]
				Check(CheckSiteSize(bounds, candidate["site_target"])["passed"], "场地尺寸不符")
			Check(protectedBlocks(blocks, boxes) == frozen, "保护区域内的方块发生变化")
			result = scoreViews(blocks, views, False)
			trial["misses"] = missCount(result)
			if not isImproved(baseline, result) or missCount(result) > lowest:
				continue
			if CheckWalkPath(blocks, candidate) != start:
				trial["rejected"] = "spawn_changed"
				continue
			support = CheckSupport(blocks)
			if any(support[k] > health[k] for k in ("components", "missing_supports", "detached_blocks")):
				trial["rejected"] = "support_regression"
				continue
			current = CheckQuality(blocks, candidate, start, support)
			Check(
				not (set(current["no_jump"]["missed"]) - set(prev["no_jump"]["missed"]))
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
	if not winner or tied:
		report["status"] = "ambiguous" if tied else "no_improvement"
		return report, plan
	candidate, shift, result, support, current = winner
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
			for a in range(-5, 6):
				for b in range(-5, 6):
					d = max(abs(a), abs(b)) if item["check"] else abs(a) + abs(b)
					if d in (4, 5) and 0 <= x + a < width and 0 <= y + b < height:
						k = (y + b) * (width * 3 + 1) + 1 + 3 * (x + a)
						pixels[k : k + 3] = color
		WritePNG(dest / f"view-{i + 1:02d}.png", width, height, pixels)


def ReviewPlan(plan, data, folder, output, width):
	views = prepareViews(data, folder)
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
