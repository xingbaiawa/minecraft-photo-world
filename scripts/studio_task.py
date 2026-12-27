"""管理项目方案，编译部件并按机位预览。"""

import copy
import json
from collections import Counter
from math import atan, degrees, sqrt
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from build_helper import BlockBounds, BlockPos
from build_task import CompilePlan, WalkParts
from camera import NewRayTracer, RenderCamera
from camera_scene import NewBlockVolume
from materials import ParseBlock
from plan_io import Check, ReadJSON, WriteJSON


def ListPlans(root):
	"""查找含可建造部件的当前方案文件。"""
	root = Path(root).resolve()
	if root.is_file():
		return [root] if isPlan(root) else []
	return sorted(path for path in root.rglob("*.json") if root in path.resolve().parents and isPlan(path))


def IsPlanData(data):
	"""区分方案、方块表与检查报告。"""
	if not isinstance(data, dict) or not ("parts" in data or "blocks" in data):
		return False
	for key in ("parts", "blocks"):
		rows = data.get(key, [])
		if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
			return False
	return True


def isPlan(path):
	try:
		return path.is_file() and path.suffix.lower() == ".json" and IsPlanData(ReadJSON(path))
	except (OSError, UnicodeError, ValueError):
		return False


def ResolvePlan(root, name):
	"""将项目目录或相对路径解析为方案文件。"""
	root = Path(root).resolve()
	path = Path(name)
	path = path.resolve() if path.is_absolute() else (root / path).resolve()
	Check(path == root or root in path.parents, "方案路径必须位于项目目录内")
	if path.is_dir():
		files = ListPlans(path)
		preferred = [p for p in files if p.name.lower() in ("plan.json", "scene.json")]
		files = preferred or files
		Check(len(files) == 1, f"目录中应有且仅有一个方案文件，当前找到 {len(files)} 个")
		path = files[0]
	Check(isPlan(path), f"不是有效方案文件：{path}")
	return path


def ListParts(plan):
	parts = plan.get("parts", []) + plan.get("blocks", [])
	return [{"path": path, "type": p.get("type", "box"), "name": name} for p, path, name in WalkParts(parts)]


def applyOverrides(plan, values):
	"""把临时键值覆盖应用到方案副本。"""
	result = copy.deepcopy(plan)
	for expression in values:
		Check("=" in expression, f"覆盖项应为 path=JSON：{expression}")
		path, raw = expression.split("=", 1)
		try:
			value = json.loads(raw)
		except json.JSONDecodeError:
			value = raw
		keys = [int(key) if key.isdigit() else key for key in path.split(".")]
		Check(keys and all(str(key) for key in keys), "覆盖路径为空")
		parent = result
		for key in keys[:-1]:
			Check(isinstance(parent, (dict, list)), f"覆盖路径不存在：{path}")
			try:
				parent = parent[key]
			except (KeyError, IndexError, TypeError):
				raise ValueError(f"覆盖路径不存在：{path}")
		last = keys[-1]
		Check(isinstance(parent, (dict, list)), f"覆盖路径不存在：{path}")
		try:
			if isinstance(parent, dict):
				Check(last in parent, f"覆盖路径不存在：{path}")
				parent[last] = value
			else:
				parent[last] = value
		except (KeyError, IndexError, TypeError):
			raise ValueError(f"覆盖路径不存在：{path}")
	return result


def compileScene(plan, part, overrides, track=True):
	prepared = applyOverrides(plan, overrides) if overrides else plan
	Check(IsPlanData(prepared), "方案缺少有效的部件列表")
	if part:
		rows = ListParts(prepared)
		matches = [row["path"] for row in rows if row["path"] == part]
		if not matches:
			matches = [row["path"] for row in rows if row["name"] == part]
		Check(len(matches) == 1, f"部件不存在或重名，请指定唯一路径：{part}")
		part = matches[0]
		prepared = prepared.copy()
		for key in ("building_layout", "group_targets", "district"):
			prepared.pop(key, None)
	sourceMap = {} if track else None
	blocks = CompilePlan(prepared, sourceMap=sourceMap, selection=part)
	bounds = BlockBounds(blocks)
	return blocks, bounds, sourceMap, prepared, part


def EvaluatePlan(plan, part=None, overrides=(), cell=None):
	"""统计实际占用范围、材料及来源。"""
	blocks, bounds, sourceMap, prepared, selection = compileScene(plan, part, overrides)
	rows = ListParts(prepared)
	if selection:
		rows = [r for r in rows if r["path"] == selection or r["path"].startswith(selection + "/")]
	result = {
		"name": prepared.get("name", "未命名方案"),
		"bounds": bounds,
		"size": [b - a + 1 for a, b in zip(*bounds)],
		"block_count": len(blocks),
		"materials": dict(Counter(block[0] for block in blocks.values())),
		"parts": rows,
		"source_parts": len(set(sourceMap.values())),
	}
	if cell is not None:
		key = BlockPos(cell)
		block = blocks.get(key)
		result["cell"] = {
			"position": key, "block": block[0] if block else "air",
			"states": dict(block[1]) if block else {}, "source": sourceMap.get(key),
		}
	return result


def newScene(plan, camera, part, overrides, track):
	blocks, bounds, sources, prepared, _ = compileScene(plan, part, overrides, track)
	if camera is None and prepared.get("previews"):
		camera = prepared["previews"][0]
	if camera is None:
		lo, hi = bounds
		x, y, z = [(a + b + 1) / 2 for a, b in zip(lo, hi)]
		d = max(3, max(b - a + 1 for a, b in zip(lo, hi)) * 1.8)
		camera = {
			"eye": [x + d, y + d * .65, z + d], "yaw": -135, "down": degrees(atan(.65 / sqrt(2))),
			"hfov": 68, "size": [960, 640], "far": min(2048, d * 3),
		}
	Check(isinstance(camera, dict), "相机应为对象")
	return NewBlockVolume(blocks, bounds), camera, sources, prepared.get("colors", {})


def RenderPlan(plan, camera=None, part=None, overrides=()):
	"""返回 PNG 数据和实际机位。"""
	volume, config, _, colors = newScene(plan, camera, part, overrides, False)
	with TemporaryDirectory(prefix="mc-photo-preview-") as folder:
		path = Path(folder) / "preview.png"
		RenderCamera(volume, config, path, colors)
		return path.read_bytes(), config


def PickPlan(plan, camera, u, v, part=None, overrides=()):
	"""从归一化画面坐标返回命中的方块与世界坐标。"""
	volume, config, sourceMap, _ = newScene(plan, camera, part, overrides, True)
	width, height = config.get("size", [800, 450])
	Check(0 <= u < 1 and 0 <= v < 1, "拾取坐标应在 0 到 1 之间")
	hit = NewRayTracer(volume, config)(u * width, v * height)
	if hit is None:
		return {"hit": False}
	name, distance, pos, light = hit
	return {
		"hit": True, "block": name, "position": pos, "source": sourceMap.get(pos),
		"distance": round(distance, 4), "light": light,
	}


def BindMaterial(plan, alias, spec):
	"""更新内存中的材质绑定。"""
	Check(alias in plan.get("palette", {}), f"方案中没有材质别名 {alias}")
	parsed = ParseBlock(spec)
	plan["palette"][alias] = parsed
	return parsed


def SavePlan(path, plan):
	"""完整写入后再替换原方案。"""
	Check(IsPlanData(plan), "无效方案")
	with NamedTemporaryFile(dir=path.parent, delete=False) as f:
		temp = Path(f.name)
	try:
		temp.write_text(json.dumps(plan, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8")
		temp.replace(path)
	finally:
		temp.unlink(missing_ok=True)


def NewPlan(name, destination):
	"""新建仅含出生点支撑块的方案。"""
	Check(isinstance(name, str) and name.strip(), "项目名称不能为空")
	destination = Path(destination)
	destination.mkdir(parents=True, exist_ok=False)
	path = destination / "plan.json"
	WriteJSON(path, {
		"name": name.strip(), "spawn": [0, 65, 0], "palette": {"base": "stone"},
		"parts": [{"id": "origin", "pos": [0, 64, 0], "block": "base"}],
	})
	return path


def ProjectInfo(path):
	"""汇总方案依赖、参数、部件及材质。"""
	plan = ReadJSON(path)
	return {
		"path": str(path),
		"name": plan.get("name", Path(path).stem),
		"views": plan.get("views", []),
		"parts": ListParts(plan),
		"palette": plan.get("palette", {}),
		"parameters": plan.get("params", {}),
		"previews": plan.get("previews", []),
	}
