"""根据枝干路径和冠幅生成装饰树。"""

from collections import deque
from itertools import chain
from random import Random

from plan_io import Check
from registry import Leaves


def treePos(p):
	Check(
		isinstance(p, (tuple, list)) and len(p) == 3 and all(type(i) is int for i in p),
		"树木控制点和半径都应为三个整数",
	)
	return tuple(p)


def branchPath(a, b):
	"""按穿过方块面的先后顺序连接树枝，同时跨轴时逐轴补齐。"""
	steps = [v - u for u, v in zip(a, b)]
	crossings = sorted(((j + 0.5) / abs(d), i) for i, d in enumerate(steps) for j in range(abs(d)))
	p = list(a)
	for _, i in crossings:
		p[i] += 1 if steps[i] > 0 else -1
		yield tuple(p), "xyz"[i]


def leafCluster(center, radii, drop, seed):
	"""冠心保留实叶，边缘按种子疏化，按需添加下垂枝叶。"""
	rng = Random(f"{seed}/{center}")
	fringe = Random(f"{seed}/{center}/fringe")
	x, y, z = center
	a, b, c = radii
	for i in range(-a, a + 1):
		for k in range(-c, c + 1):
			horizontal = (i / (a + 0.45)) ** 2 + (k / (c + 0.45)) ** 2
			if horizontal > 1.1:
				continue
			bottom = None
			for j in range(-b, b + 1):
				d = horizontal + (j / (b + 0.45)) ** 2
				if d > 1.1 or d > 0.72 and rng.random() < (d - 0.72) / 0.38:
					continue
				if bottom is None:
					bottom = y + j
				yield x + i, y + j, z + k
			if drop and bottom is not None and horizontal > 0.42 and fringe.random() < 0.53:
				length = fringe.randint(max(1, drop // 3), drop)
				for j in range(1, min(length, bottom - 1) + 1):
					yield x + i, bottom - j, z + k


def BuildCustomTree(root, part, resolve, seed):
	"""只生成相对树根的形状，土壤、边界和净空在落位时统一检查。"""
	trunk, props = resolve(part.get("trunk", "oak_log@y"))
	Check(trunk.endswith("_log"), "装饰树的树干必须使用原木")
	logs = {axis: (trunk, tuple(sorted(dict(props, pillar_axis=axis).items()))) for axis in "xyz"}
	paths, crowns = part.get("branches"), part.get("crowns")
	Check(isinstance(paths, list) and 1 <= len(paths) <= 256, "缺少有效的树枝路径")
	Check(isinstance(crowns, list) and 1 <= len(crowns) <= 256, "缺少有效的树冠")
	origin = (0, 0, 0)
	skeleton = {origin: logs["y"]}
	budget = 32768
	for path in paths:
		Check(isinstance(path, list) and len(path) >= 2, "每条树枝至少需要两个点")
		start = treePos(path[0])
		Check(start in skeleton, f"树枝起点 {start} 未连接已有枝干")
		for end in map(treePos, path[1:]):
			budget -= sum(abs(i - j) for i, j in zip(start, end))
			Check(budget >= 0 and start != end and 0 <= end[1] <= 383, "树枝跨度无效")
			for pos, axis in branchPath(start, end):
				skeleton.setdefault(pos, logs[axis])
			start = end

	radius = part.get("base_radius", 0)
	Check(type(radius) is int and 0 <= radius <= 3, "树根半径应在 0 到 3 之间")
	if radius:
		# 各侧根部错开收窄，避免树干在同一层突然变细。
		leader = list(map(treePos, paths[0]))
		height = max(p[1] for p in leader)
		rng = Random(f"{seed}/base")
		spread = {
			(i, k): (i * i + k * k) ** 0.5 + rng.uniform(-0.25, 0.20)
			for i in range(-radius, radius + 1)
			for k in range(-radius, radius + 1)
			if i * i + k * k <= (radius + 0.3) ** 2
		}
		steps = chain.from_iterable(branchPath(a, b) for a, b in zip(leader, leader[1:]))
		for (x, y, z), axis in chain([(origin, "y")], steps):
			size = radius + 0.35 - (radius + 0.35) * y / max(1, 0.64 * height)
			for (i, k), distance in spread.items():
				if distance <= size:
					skeleton.setdefault((x + i, y, z + k), logs[axis])

	leaves = {}
	budget = 1000000
	for crown in crowns:
		Check(isinstance(crown, dict), "树冠缺少 at 或 radii")
		center = treePos(crown.get("at"))
		Check(center in skeleton, f"树冠中心 {center} 未落在枝干上")
		radii = treePos(crown.get("radii"))
		Check(all(1 <= a <= 48 for a in radii), "树冠半径应在 1 到 48 之间")
		drop = crown.get("drop", 0)
		Check(type(drop) is int and 0 <= drop <= 64, "下垂长度无效")
		a, b, c = radii
		budget -= (2 * a + 1) * (2 * b + 1 + drop) * (2 * c + 1)
		Check(budget >= 0, "树冠过大，请拆分")
		leaf, props = resolve(crown.get("leaves", part.get("leaves", "oak_leaves")))
		Check(leaf in Leaves, "树冠应使用树叶方块")
		value = leaf, tuple(sorted(dict(props, persistent_bit=True, update_bit=False).items()))
		for p in leafCluster(center, radii, drop, seed):
			if p not in skeleton:
				leaves[p] = value

	# 只保留与当前树干相连的叶片，忽略邻树。
	queue = deque(skeleton)
	result = dict(skeleton)
	while queue:
		x, y, z = queue.popleft()
		for p in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)):
			if p in leaves:
				result[p] = leaves.pop(p)
				queue.append(p)
	Check(len(result) > len(skeleton), "装饰树没有可见树叶")
	Check(all(p[1] >= 0 for p in result), "树冠低于种植高度")
	return {tuple(u + v for u, v in zip(root, p)): value for p, value in result.items()}
