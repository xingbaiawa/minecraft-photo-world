"""编译建筑方案，生成带坐标范围的 mcworld 存档。"""

import argparse
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from bedrock import WriteMCWorld
from build_helper import BlockPos
from build_task import CompilePlan
from inspect_world import VerifyWorld
from plan_io import Check, ReadJSON, WriteJSON
from preview import RenderViews
from quality import CheckQuality, FindUnreachable, ResolveSpawn, ValidateQuality
from registry import GameVersion, NetworkVersion
from site_scale import CheckSiteSize


def CheckWalkPath(blocks, plan):
	"""验证入口到全部检查点均可通行。"""
	start = ResolveSpawn(blocks, plan)
	missed = FindUnreachable(blocks, start, map(BlockPos, plan.get("checkpoints", [])), False)
	Check(not missed, f"无法到达房间检查点 {missed}")
	return start


def BuildWorld(source, folder, force=False, checkSize=False, workers=0):
	"""BuildWorld 校验方案后生成世界、预览图和构建报告。"""
	Check(type(workers) is int and 0 <= workers <= 8, "预览进程数应在 0 到 8 之间")
	plan = ReadJSON(source)
	planting = []
	groups = {}
	blocks = CompilePlan(plan, planting, groups)
	bounds = [tuple(fn(p[i] for p in blocks) for i in range(3)) for fn in (min, max)]
	size = None
	if "site_target" in plan:
		size = CheckSiteSize(bounds, plan["site_target"], plan.get("exact_size", False))
	checks = [("site", size)] if size else []
	checks.extend(groups.items())
	errors = [
		f"{key} 实际尺寸 {r['actual']}，目标尺寸 {r['target']}" for key, r in checks if not r["passed"]
	]
	Check(not errors, "建筑尺寸与方案不符，检查缺失分区和离散方块。" + " / ".join(errors))
	if checkSize:
		print("范围", bounds, "尺寸 XYZ", [b - a + 1 for a, b in zip(*bounds)], "方块数", len(blocks))
		for key, result in checks:
			print(key, result)
		return
	spawn = ResolveSpawn(blocks, plan)
	quality = CheckQuality(blocks, plan, spawn)
	# 免跳可达的目标自然也允许跳跃，只补查剩余目标。
	missed = quality["no_jump"]["missed"]
	if missed:
		missed = FindUnreachable(blocks, spawn, missed, False)
		Check(not missed, f"无法到达房间检查点 {missed}")
	ValidateQuality(plan, quality)
	name = re.sub(r'[\x00-\x1f<>:"/\\|?*@~]', "_", plan["name"]).strip(" .")[:54]
	Check(name, "世界名称为空")
	title = name + "@" + "~".join("[" + ",".join(map(str, p)) + "]" for p in bounds)
	folder = Path(folder)
	folder.mkdir(parents=True, exist_ok=True)
	out = folder / (title + ".mcworld")
	report = {
		"name": title,
		"game_version": GameVersion,
		"network_version": NetworkVersion,
		"bounds": bounds,
		"spawn": spawn,
		"blocks": len(blocks),
		"quality": quality,
		"materials": Counter(b[0] for b in blocks.values()),
		"preview_count": len(plan.get("previews", [])),
		"assumption_count": len(plan.get("inference_notes") or []),
		"view_count": len(plan.get("views") or []),
		"calibration_count": len(plan.get("calibration") or []),
		"checkpoints": plan.get("checkpoints", []),
		"block_types": quality["block_types"],
		"state_count": len(set(blocks.values())),
		"unlisted_blocks": quality["unlisted_blocks"],
	}
	if planting:
		report["vegetation"] = planting
	if size:
		report["site_size"] = size
	if groups:
		report["group_sizes"] = groups
	# 先在同一文件系统内写出并回读，全部通过后再放入输出目录。
	with tempfile.TemporaryDirectory(dir=folder) as d:
		temp = Path(d) / out.name
		WriteMCWorld(temp, title, spawn, blocks)
		_, records = VerifyWorld(temp, blocks)
		quality["archive"] = {"verified_batches": records, "decoded": len(blocks) <= 1000000}
		RenderViews(Path(d), name, blocks, bounds, plan)
		if plan.get("previews"):
			from camera_batch import RenderCameras

			RenderCameras(Path(d), name, blocks, bounds, plan, workers)
		WriteJSON(Path(d) / (name + ".report.json"), report)
		files = list(Path(d).iterdir())
		for f in files:
			Check(
				force or not (folder / f.name).exists(), f"文件 {f.name} 已存在，请换用空目录或指定 --force"
			)
		for f in files:
			f.replace(folder / f.name)
	print(
		out,
		"基岩版",
		GameVersion,
		len(blocks),
		"个方块校验通过，验收状态",
		quality["status"],
		"免跳未达点",
		len(quality["no_jump"]["missed"]),
	)
	return out


# 兼容已有方案脚本的函数名及关键字参数。
def compile_plan(plan, vegetation_report=None, group_report=None):
	"""保留旧入口并转调规范化的编译接口。"""
	return CompilePlan(plan, vegetation_report, group_report)


walk = CheckWalkPath


def build(source, folder, force=False, check_size=False):
	"""保留旧构建接口及 check_size 关键字。"""
	return BuildWorld(source, folder, force, check_size)


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("plan")
	parser.add_argument("folder", nargs="?")
	parser.add_argument("--check-size", action="store_true", help="只检查方案占地，不写出存档")
	parser.add_argument("--workers", type=int, default=0, help="预览进程数，0 自动，1 串行，最多 8")
	parser.add_argument("--force", action="store_true")
	args = parser.parse_args()
	if args.check_size == bool(args.folder):
		parser.error("指定输出目录或 --check-size，二者选一")
	BuildWorld(args.plan, args.folder, args.force, args.check_size, args.workers)


if __name__ == "__main__":
	main()
