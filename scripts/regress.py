"""在固定范围内比较多组存档，逐项标出退步与改进。"""

import argparse
import sys
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from compare import CompareWorlds
from plan_io import Check, ReadJSON, WriteJSON

metrics = (
	"occupancy_iou", "name_match_on_union", "raw_state_match_on_union",
	"height_within_one_on_union", "xy_iou", "zy_iou", "xz_iou",
)


def reportSections(report):
	yield "overall", report["metrics"]
	for key, row in report.get("by_grade", {}).items():
		yield "grade/" + key, row
	for key, row in report.get("regions", {}).items():
		yield "region/" + key, row
		for level, values in row.get("by_grade", {}).items():
			yield "region/" + key + "/" + level, values


def CompareReports(before, after):
	"""比较两份视觉指标并标出倒退项。"""
	Check(before["alignment"] == after["alignment"], "评测范围或对齐参数不同")
	old, new = dict(reportSections(before)), dict(reportSections(after))
	Check(old.keys() == new.keys(), "评测区域不同")
	config = before["alignment"]
	rotate = config.get("swap_xz", False) or config.get("sign", [1, 1]) != [1, 1]
	better, worse, delta = [], [], {}
	for key in old:
		row = delta[key] = {}
		for name in metrics:
			a, b = old[key][name], new[key][name]
			if a is None and b is None:
				continue
			row[name] = round(b - a, 9) if a is not None and b is not None else None
			if rotate and name == "raw_state_match_on_union":
				continue
			if a is None or b is None:
				# 空区域只在一侧出现时需区分新增错误和已清除的多余方块。
				if name == "occupancy_iou":
					(worse if a is None else better).append([key, "extra"])
			elif a != b:
				(better if b > a else worse).append([key, name])
	for key in ("reference", "model"):
		if before["outside_or_excluded"][key] != after["outside_or_excluded"][key]:
			worse.append([key, "coverage_changed"])
	status = "regression" if worse else "improved" if better else "unchanged"
	return {"status": status, "improved": better, "regressed": worse, "delta": delta}


def RunSuite(source, output):
	"""按固定场景运行批量视觉回归。"""
	data = ReadJSON(source)
	folder = Path(source).parent
	output = Path(output)
	Check(data.get("cases"), "缺少评测样本")
	output.mkdir(parents=True, exist_ok=False)
	results = {}
	for i, row in enumerate(data["cases"], 1):
		name = row["id"]
		Check(isinstance(name, str) and name and name not in results, "样本编号为空或重复")
		config = row["alignment"]
		if isinstance(config, str):
			config = ReadJSON(folder / config)
		Check("roi" in config, "批量比较需明确共同评测范围")
		base = output / f"{i:03d}"
		reports = [
			CompareWorlds(folder / row["reference"], folder / row[k], config, base / k)
			for k in ("baseline", "candidate")
		]
		results[name] = CompareReports(*reports)
	statuses = {r["status"] for r in results.values()}
	status = "regression" if "regression" in statuses else "improved" if "improved" in statuses else "unchanged"
	WriteJSON(output / "summary.json", dict(status=status, cases=results))
	return status


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("suite", type=Path)
	parser.add_argument("output", type=Path)
	args = parser.parse_args()
	status = RunSuite(args.suite, args.output)
	print(status)
	if status == "regression":
		sys.exit(1)


if __name__ == "__main__":
	main()
