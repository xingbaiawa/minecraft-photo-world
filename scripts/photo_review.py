"""将每张原图与同机位重建图配对，按全部视角复核各分区的修改。"""

import argparse
import html
import json
from hashlib import sha256
import shutil
import sys
import uuid
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from archive import ReadMCWorld
from build_task import CompilePlan
from camera_batch import RenderCameras
from build_helper import BlockBounds
from plan_io import Check, IsNumberList, ReadJSON, WriteJSON
from quality import AuditPlan, ValidateQuality
from pose import Calibrated, FitCamera, OrthoWidth
from review import PrepareViews, ReviewChanges


def viewIndex(rows):
	ids = [row["id"] if isinstance(row, dict) else row for row in rows]
	Check(
		ids and all(isinstance(k, str) and k.strip() for k in ids) and len(ids) == len(set(ids)),
		"原图需要唯一且非空的编号",
	)
	return ids


def loadCamera(row, folder):
	Check(("camera" in row) != ("marks" in row), "每张图选择 camera 或 marks 之一")
	field = "camera" if "camera" in row else "marks"
	data = row[field]
	if isinstance(data, str):
		data = ReadJSON(folder / data)
	cam = FitCamera(data) if field == "marks" else data
	Check("alignment" not in cam, "机位应在模型坐标系内")
	size = cam.get("size")
	Check(IsNumberList(size, 2) and all(type(n) is int and n > 0 for n in size), "需要原图的像素尺寸")
	Check(
		IsNumberList(cam.get("eye"), 3) and IsNumberList([cam.get("yaw"), cam.get("down")], 2)
		and abs(cam["down"]) <= 90,
		"相机位置或角度无效",
	)
	if not OrthoWidth(cam):
		fov = cam.get("hfov")
		Check(IsNumberList([fov], 1) and 1 < fov < 178, "视场角无效")
	return cam


def pairViews(plan, data, folder):
	ids = viewIndex(plan.get("views", []))
	rows = data["views"]
	given = viewIndex(rows)
	missing = [k for k in ids if k not in given]
	extra = [k for k in given if k not in ids]
	Check(not missing and not extra, f"原图清单不一致，缺少 {missing}，多出 {extra}")
	byID = dict(zip(given, rows))
	paired, seen = [], set()
	for key in ids:
		row = byID[key]
		path = (folder / row["image"]).resolve()
		Check(path.is_file() and path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"), f"{key} 缺少可用图片")
		Check(path not in seen, f"{key} 重复引用同一张原图")
		seen.add(path)
		cam = loadCamera(row, folder)
		with path.open("rb") as f:
			header = f.read(24)
		if header.startswith(b"\x89PNG\r\n\x1a\n"):
			size = [int.from_bytes(header[i:i + 4], "big") for i in (16, 20)]
			Check(cam["size"] == size, f"{key} 相机尺寸与原图 {size} 不符")
		paired.append(dict(row, camera=cam, path=path))
	return paired


def renderKey(plan, prefix):
	# 仅复用相同方案的像素，校验、采样、原图和人工结论每次重做。
	key = sha256(prefix.encode())
	for file in sorted(Path(__file__).parent.glob("*.py")):
		key.update(file.read_bytes())
	key.update((Path(__file__).parents[1] / "references" / "bedrock-1.21.130.json").read_bytes())
	key.update(json.dumps(plan, ensure_ascii=False, separators=(",", ":")).encode())
	return key


def renderSeries(plan, blocks, views, dest, prefix, width, workers, previous=None, bounds=None):
	bounds = bounds or BlockBounds(blocks)
	cameras, paths, stamps = [], [], []
	prior = {}
	if previous:
		for idx, row in enumerate(ReadJSON(previous / "report.json")["views"], 1):
			prior[row["id"]] = (idx, row.get("renders", {}).get(prefix, {}))
	base = renderKey(plan, prefix)
	for index, row in enumerate(views, 1):
		cam = row["camera"]
		w, h = cam["size"]
		scale = min(1, width / max(w, h))
		size = [max(1, round(n * scale)) for n in (w, h)]
		config = dict(cam, size=size, samples=1, textured=True)
		key = base.copy()
		key.update(json.dumps(config, sort_keys=True).encode())
		target = dest / f"{prefix}.view-{index:02d}.png"
		stamp = {"input": key.hexdigest(), "reused": False}
		stamps.append(stamp)
		if row["id"] in prior:
			idx, old = prior[row["id"]]
			source = previous / f"{prefix}.view-{idx:02d}.png"
			if old.get("input") == stamp["input"] and source.is_file() and source.stat().st_size <= 20000000:
				pixels = source.read_bytes()
				if sha256(pixels).hexdigest() == old.get("png"):
					target.write_bytes(pixels)
					stamp.update(reused=True, png=old["png"])
					continue
		cameras.append(config)
		paths.append((target, stamp))
	if cameras:
		RenderCameras(dest, "render", blocks, bounds, dict(plan, previews=cameras), workers)
		for i, (target, stamp) in enumerate(paths, 1):
			(dest / f"render.view-{i:02d}.png").rename(target)
			stamp["png"] = sha256(target.read_bytes()).hexdigest()
	return stamps


def issueList(scores, checks, key):
	issues = []
	for group in (scores, checks):
		for row in group.get(key, {}).get("tests", []):
			if row["passed"]:
				continue
			issue = {k: row[k] for k in ("uv", "actual", "expect", "hit", "depth", "check")}
			for field in ("label", "outline", "inside", "expected_depth", "expected_states", "actual_states"):
				if field in row:
					issue[field] = row[field]
			issues.append(issue)
	return issues


def issueMarkers(row, field):
	w, h = row["camera"]["size"]
	issues = row["issues_before"] if field == "before" and "issues_before" in row else row["issues"]
	marks = []
	for item in issues[:80]:
		u, v = item["uv"]
		marks.append(f'<i style="left:{100 * u / w:.4f}%;top:{100 * v / h:.4f}%"></i>')
	return "".join(marks)


def issueText(issue):
	label = str(issue.get("label", ""))
	expect = " / ".join(issue["expect"])
	if issue.get("inside") is False:
		expect = "前景以外"
	actual = issue["actual"]
	if "expected_states" in issue:
		expect += f' {issue["expected_states"]}'
		actual += f' {issue["actual_states"]}'
	if "expected_depth" in issue:
		expect += f' 深度 {issue["expected_depth"]}'
		actual += f' 深度 {issue["depth"]}'
	return html.escape(f'{label} 像素 {issue["uv"]}，预期 {expect}，实际 {actual}，命中 {issue["hit"]}')


def savePage(output, rows, status, reviewed=False):
	escape = html.escape
	page = ["""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>同机位复核</title><style>
body{font:16px/1.6 system-ui;margin:3%;color:#18333c;background:#f4f6f7}
section{background:white;border:1px solid #c9d6da;padding:1em;margin:1em 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(360px,100%),1fr));gap:1em}
figure{margin:0}img{width:100%;display:block}a{color:#17615e}figcaption{font-weight:600}
details{overflow-wrap:anywhere}h1,h2{margin:.3em 0}nav a{padding-right:1em}
figure a{display:block;position:relative}i{position:absolute;transform:translate(-50%,-50%);border-radius:50%;
width:11px;height:11px;border:2px solid #ea3028;box-shadow:0 0 0 1px #fff;pointer-events:none}
#marks:not(:checked)~section i{display:none}strong{color:#18544f}section{overflow-wrap:anywhere}
.stack{position:relative;isolation:isolate;max-width:1100px;margin:auto}
.stack img+img{position:absolute;inset:0;height:100%;opacity:.5}
.stack.diff img+img{mix-blend-mode:difference;opacity:1!important}
input[type=range]{width:min(42vw,320px);vertical-align:middle;accent-color:#17615e}
summary{cursor:pointer;padding:.6em 0}
</style><h1>同机位复核</h1>"""]
	message = {
		"accepted": "数值复核通过，仍需逐图确认候选。",
		"not_confirmed": "预留点未确认改善，已保留原方案。",
		"camera_needs_check": "机位需要复核，已保留原方案。",
		"missing_probes": "筛选点或独立检查点不足，已保留原方案。",
		"no_improvement": "没有唯一且改善的方案。",
		"diagnostic": "本轮仅作对照。",
	}
	page.append(f"<p>共 {len(rows)} 张原图。{message[status]}</p><nav>")
	for i, row in enumerate(rows, 1):
		page.append(f'<a href="#v{i}">{escape(row["id"])}</a>')
	page.append('</nav><input id="marks" type="checkbox" checked><label for="marks">显示不符的采样点（每图前 80 处）</label>')
	for i, row in enumerate(rows, 1):
		camera = "已校准" if row["calibrated"] else "估计机位"
		page.append(f'<section id="v{i}"><h2>{escape(row["id"])} · {camera}</h2>')
		if reviewed:
			page.append(f'<p><strong>{escape(row["review"])}</strong></p>')
		page.append('<div class="grid">')
		for field, title in (("image", "原图"), ("before", "当前模型"), ("candidate", "候选模型")):
			if field in row:
				url = escape(row[field])
				page.append(
					f'<figure><figcaption>{title}</figcaption><a href="{url}">'
					f'<img loading="lazy" src="{url}" alt="{title}">{issueMarkers(row, field)}</a></figure>'
				)
		page.append("</div>")
		for field, title in (("before", "当前模型"), ("candidate", "候选模型")):
			if field not in row:
				continue
			page.append(
				f'<details><summary>{title}与原图叠加</summary><label>模型透明度 '
				'<input type="range" min="0" max="100" value="50" '
				'oninput="this.closest(\'details\').querySelector(\'.stack img+img\').style.opacity=1-this.value/100"></label>'
				'<label><input type="checkbox" onchange="this.closest(\'details\').querySelector(\'.stack\').'
				'classList.toggle(\'diff\',this.checked)">差值</label>'
				f'<div class="stack"><img loading="lazy" src="{escape(row["image"])}" alt="原图">'
				f'<img loading="lazy" src="{escape(row[field])}" alt="{title}"></div>'
				'<small>差值包含光照和纹理变化，只辅助定位。</small></details>'
			)
		page.append(f'<p>{escape(row["note"])}</p>')
		if not row["samples"]:
			page.append("<p>尚无采样标注，需看图复核。</p>")
		else:
			n = len(row["issues"])
			change = f'修改前 {len(row["issues_before"])} 处，' if "issues_before" in row else ""
			page.append(f'<details><summary>共 {row["samples"]} 个采样点，{change}仍有 {n} 处不符</summary>')
			for issue in row["issues"][:80]:
				page.append(f"<div>{issueText(issue)}</div>")
			page.append("</details>")
		page.append("</section>")
	filename = "reviewed.html" if reviewed else "index.html"
	(output / filename).write_text("\n".join(page) + "</html>", encoding="utf-8")


def copyPhotoRows(output, views, prepared, report, model, trial):
	sampleCounts = {name: len(samples) for name, _, samples in prepared}
	rows = []
	for i, view in enumerate(views, 1):
		key = view["id"]
		path = view["path"]
		image = f"reference-{i:02d}" + path.suffix.lower()
		shutil.copyfile(path, output / image)
		row = {
			"id": key, "image": image, "before": f"model.view-{i:02d}.png",
			"camera": view["camera"], "calibrated": Calibrated(view["camera"]),
			"note": str(view.get("note", "")), "samples": sampleCounts.get(key, 0),
			"issues": issueList(report["before"], report["checks"], key),
		}
		row["renders"] = {"model": model[i - 1]}
		if trial:
			row["renders"]["candidate"] = trial[i - 1]
			row["candidate"] = f"candidate.view-{i:02d}.png"
			row["issues_before"] = row["issues"]
			row["issues"] = issueList(report["after"], report["checks_after"], key)
		rows.append(row)
	return rows


def viewCoverage(rows, results):
	coverage = {}
	for row in rows:
		key = row["id"]
		checks = results.get(key, {})
		tests = checks.get("tests", [])
		coverage[key] = {
			"independent": len(tests),
			"passed": sum(test["passed"] for test in tests),
			"outlines": checks.get("outlines", []),
			"check_rms_px": row["camera"].get("fit", {}).get("check_rms_px"),
			"issue_labels": sorted({str(issue["label"]) for issue in row["issues"] if "label" in issue}),
		}
	return coverage


def ReviewPhotos(plan, data, folder, output, width=640, workers=0, world=None, audit=False, previous=None):
	"""生成原图、原方案、候选方案和逐像素复核记录。"""
	Check(type(width) is int and 32 <= width <= 2400, "预览长边应为 32–2400 像素")
	Check(type(workers) is int and 0 <= workers <= 8, "预览进程数无效")
	Check(not output.exists(), "请使用新的复核目录")
	views = pairViews(plan, data, folder)
	searches = data.get("searches", [])
	Check("search" not in data, "逐图复核请用 searches 列出分区修改")
	measured = [row for row in views if row.get("probes") or row.get("outlines")]
	prepared = PrepareViews({"views": measured}, folder) if measured else []
	incomplete = len(measured) != len(views)
	groups = {} if audit else None
	blocks = CompilePlan(plan, groupReport=groups)
	report, candidate = ReviewChanges(plan, prepared, [] if incomplete else searches, blocks)
	if incomplete and searches:
		report["status"] = "missing_probes"
	if world:
		decoded, _ = ReadMCWorld(world)
		Check(decoded == blocks, "存档与输入方案不一致，请使用对应的方案")
		del decoded
	output.mkdir(parents=True)
	bounds = None
	if audit:
		result = AuditPlan(blocks, plan, groups, bool(world))
		WriteJSON(output / "audit.json", result)
		Check("dimensions" not in result["warnings"], "场地或分区尺寸不符")
		ValidateQuality(plan, result)
		bounds = result["bounds"]
		keys = ("status", "strict", "warnings", "traversability", "failed", "bounds", "blocks")
		report["quality"] = {k: result[k] for k in keys}
	model = renderSeries(plan, blocks, views, output, "model", width, workers, previous, bounds)
	del blocks
	accepted = report["status"] == "accepted"
	trial = None
	if accepted:
		trial = renderSeries(candidate, CompilePlan(candidate), views, output, "candidate", width, workers, previous)
		WriteJSON(output / "candidate.json", candidate)
	rows = copyPhotoRows(output, views, prepared, report, model, trial)
	coverage = viewCoverage(rows, report["checks_after" if accepted else "checks"])
	report.update(
		coverage=coverage, reused=sum(r["reused"] for r in model),
		views=rows, world_verified=bool(world), visual_review="pending", round=uuid.uuid4().hex,
		uncalibrated=[r["id"] for r in rows if not r["calibrated"]],
		unmeasured=[r["id"] for r in rows if not r["samples"]],
	)
	savePage(output, rows, report["status"])
	WriteJSON(output / "report.json", report, allowNaN=False)
	notes = [dict(id=row["id"], status="pending", finding="") for row in rows]
	WriteJSON(output / "visual.json", {"round": report["round"], "views": notes})
	return report


def RecordReview(output):
	"""核对本轮每个视角的看图记录，保留原始数值报告。"""
	report = ReadJSON(output / "report.json")
	notes = ReadJSON(output / "visual.json")
	Check(notes["round"] == report["round"], "复核记录属于其他轮次")
	rows = report["views"]
	Check(viewIndex(notes["views"]) == viewIndex(rows), "请按本轮原图顺序逐一记录")
	states = {"confirmed": "已核对", "revise": "需修改", "uncertain": "待核实"}
	summary = {k: [] for k in states}
	for row, item in zip(rows, notes["views"]):
		key, state, finding = item["id"], item["status"], item["finding"]
		Check(state in states and isinstance(finding, str) and finding.strip(), f"{key} 缺少复核结论或说明")
		Check(state != "confirmed" or not row["issues"], f"{key} 仍有不符的采样，请修订或标明疑点")
		summary[state].append(key)
		row["review"] = states[state] + " · " + finding.strip()
	summary["round"] = report["round"]
	summary["visual_review"] = "revise" if summary["revise"] else "uncertain" if summary["uncertain"] else "confirmed"
	Check(not (output / "reviewed.html").exists(), "本轮已记录")
	WriteJSON(output / "summary.json", dict(summary, views=notes["views"]))
	savePage(output, rows, report["status"], reviewed=True)
	return summary


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("plan", type=Path, nargs="?")
	parser.add_argument("photos", type=Path, nargs="?")
	parser.add_argument("output", type=Path, nargs="?")
	parser.add_argument("--record", type=Path, help="检查并汇总指定目录下的逐图记录")
	parser.add_argument("--width", type=int, default=640)
	parser.add_argument("--workers", type=int, default=0)
	parser.add_argument("--world", type=Path)
	parser.add_argument("--audit", action="store_true", help="共用本轮编译和回读，执行尺寸与通行验收")
	parser.add_argument("--previous", type=Path, help="复用上一轮输入和图像均匹配的渲染")
	args = parser.parse_args()
	if args.record:
		if args.plan or args.world or args.audit or args.previous:
			parser.error("--record 仅接收本轮复核目录")
		summary = RecordReview(args.record)
		print(summary["visual_review"], "需修改", summary["revise"], "待核实", summary["uncertain"])
		return
	if not args.output:
		parser.error("请提供方案、照片清单与输出目录")
	report = ReviewPhotos(
		ReadJSON(args.plan), ReadJSON(args.photos), args.photos.parent, args.output,
		args.width, args.workers, args.world, args.audit, args.previous,
	)
	print(report["status"], len(report["views"]), "张，待校准", report["uncalibrated"], "未采样", report["unmeasured"])


if __name__ == "__main__":
	main()
