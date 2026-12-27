"""浏览、编辑和预览 Minecraft 建筑方案。"""

import argparse
import json
import sys
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from materials import ParseBlock
from plan_io import Check, ReadJSON, WriteJSON
from registry import FindBlocks
from studio_server import StartStudio
from studio_task import (
	BindMaterial, EvaluatePlan, ListPlans, NewPlan, PickPlan, ProjectInfo, RenderPlan, ResolvePlan, SavePlan,
)


def addCommands(subparsers):
	"""注册项目浏览、评估和预览命令。"""
	listing = subparsers.add_parser("list", help="搜索项目方案")
	listing.add_argument("root", nargs="?", default=".")
	listing.add_argument("--search", default="")

	files = subparsers.add_parser("files", help="查看方案部件和材质")
	files.add_argument("plan")
	files.add_argument("--root", default=".")

	for command, description in (("evaluate", "编译并检查方案"), ("render", "生成单机位预览")):
		item = subparsers.add_parser(command, help=description)
		item.add_argument("plan")
		item.add_argument("--root", default=".")
		item.add_argument("--part")
		item.add_argument("--set", action="append", default=[], dest="overrides", metavar="PATH=JSON")
		if command == "evaluate":
			item.add_argument("--cell", help="查询 x,y,z 方块")
		else:
			item.add_argument("--camera", type=Path)
			item.add_argument("--out", type=Path, required=True)
			item.add_argument("--pick", help="命中坐标 u,v，范围为 0 到 1")

	blocks = subparsers.add_parser("blocks", help="筛选基岩版方块候选")
	blocks.add_argument("keyword", nargs="?", default="")
	blocks.add_argument("--shape")
	blocks.add_argument("--role")
	blocks.add_argument("--family")

	bindings = subparsers.add_parser("bindings", help="查看或设置方案材质绑定")
	bindings.add_argument("plan")
	bindings.add_argument("--root", default=".")
	bindings.add_argument("--missing", action="store_true")
	bindings.add_argument("--bind", metavar="ALIAS=BLOCK")

	pack = subparsers.add_parser("pack", help="将方案副本打包到新目录")
	pack.add_argument("plan")
	pack.add_argument("--root", default=".")
	pack.add_argument("--out", type=Path, required=True)

	new = subparsers.add_parser("new", help="创建可编译的方案起始项目")
	new.add_argument("name")
	new.add_argument("--out", type=Path, required=True)

	studio = subparsers.add_parser("studio", help="启动本地交互工作台")
	studio.add_argument("root", nargs="?", default=".")
	studio.add_argument("--host", choices=("127.0.0.1", "localhost"), default="127.0.0.1")
	studio.add_argument("--port", type=int, default=0)
	studio.add_argument("--no-browser", action="store_true")


def updateBindings(path, binding, missing):
	plan = ReadJSON(path)
	if binding:
		alias, separator, block = binding.partition("=")
		Check(separator and alias, "绑定写法为 ALIAS=BLOCK")
		parsed = BindMaterial(plan, alias, block)
		SavePlan(path, plan)
		print(json.dumps(parsed, ensure_ascii=False))
		return
	for alias, spec in plan.get("palette", {}).items():
		try:
			parsed = ParseBlock(spec)
			if not missing:
				print(alias, "=", parsed)
		except ValueError as error:
			print(alias, "未绑定：", error)


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	commands = parser.add_subparsers(dest="command", required=True)
	addCommands(commands)
	args = parser.parse_args()
	if args.command == "list":
		for path in ListPlans(args.root):
			info = ProjectInfo(path)
			if args.search.lower() in (str(path) + info["name"]).lower():
				print(path, "·", info["name"], "·", len(info["parts"]), "个部件")
		return
	if args.command == "blocks":
		for row in FindBlocks(role=args.role, shape=args.shape, family=args.family):
			if args.keyword.lower() in row["name"].lower():
				print(row["name"], row["states"])
		return
	if args.command == "studio":
		StartStudio(args.root, args.host, args.port, not args.no_browser)
		return
	if args.command == "new":
		print(NewPlan(args.name, args.out))
		return
	path = ResolvePlan(args.root, args.plan)
	if args.command == "files":
		print(json.dumps(ProjectInfo(path), ensure_ascii=False, indent=2))
	elif args.command == "bindings":
		updateBindings(path, args.bind, args.missing)
	elif args.command == "pack":
		args.out.mkdir(parents=True, exist_ok=False)
		destination = args.out / path.name
		WriteJSON(destination, ReadJSON(path))
		print(destination)
	elif args.command == "evaluate":
		cell = tuple(map(int, args.cell.split(","))) if args.cell else None
		print(json.dumps(EvaluatePlan(ReadJSON(path), args.part, args.overrides, cell), ensure_ascii=False, indent=2))
	elif args.command == "render":
		config = ReadJSON(args.camera) if args.camera else None
		plan = ReadJSON(path)
		data, config = RenderPlan(plan, config, args.part, args.overrides)
		args.out.parent.mkdir(parents=True, exist_ok=True)
		args.out.write_bytes(data)
		print(args.out)
		if args.pick:
			u, v = map(float, args.pick.split(","))
			print(json.dumps(PickPlan(plan, config, u, v, args.part, args.overrides), ensure_ascii=False))


if __name__ == "__main__":
	main()
