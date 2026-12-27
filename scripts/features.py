"""将立面、屋面、地形和道路展开为基础图元。"""

from math import ceil, floor, hypot, sin, cos, atan2

from plan_io import Check, IsNumberList
from streets import ExpandStreet, StreetFeatures

FeatureTypes = {
	"footprint", "basin", "profile_wall", "facade", "ridge_roof", "eave_roof",
	"terrain", "road", "pattern", *StreetFeatures,
}


def rangeInt(n, lo, hi):
	Check(type(n) is int and lo <= n <= hi, f"应为 {lo} 到 {hi} 之间的整数")
	return n


def gridPos(p, n=3):
	Check(IsNumberList(p, n) and all(type(v) is int for v in p), "坐标必须为整数")
	return p


def blockBox(a, b, m):
	return {"from": list(a), "to": list(b), "block": m}


def buildPattern(p):
	"""原点取从正面看到的左上角，行从上到下，列从左到右。"""
	x, y, z = gridPos(p["origin"])
	front = p["front"]
	directions = {"north": (1, 0), "south": (-1, 0), "west": (0, -1), "east": (0, 1)}
	Check(front in directions, "图案朝向无效")
	dx, dz = directions[front]
	rows, keys = p["rows"], p["legend"]
	Check(isinstance(rows, list) and 1 <= len(rows) <= 384, "图案高度无效")
	Check(isinstance(rows[0], str) and 1 <= len(rows[0]) <= 4096, "图案宽度无效")
	Check(isinstance(keys, dict) and all(isinstance(k, str) and len(k) == 1 for k in keys), "图例键应为单个字符")
	for i, row in enumerate(rows):
		Check(isinstance(row, str) and len(row) == len(rows[0]), "图案各行长度应相同")
		j = 0
		while j < len(row):
			ch = row[j]
			if ch == " " and ch not in keys:
				j += 1
				continue
			Check(ch in keys, f"图案缺少字符 {ch!r} 的材质")
			end = j
			while end + 1 < len(row) and row[end + 1] == ch:
				end += 1
			a = x + j * dx, y - i, z + j * dz
			b = x + end * dx, y - i, z + end * dz
			yield blockBox(a, b, keys[ch])
			j = end + 1


def buildFacade(p):
	"""两端柱计入总跨度，逐根柱按总宽取整，避免开间误差累加。"""
	a, b = gridPos(p["from"]), gridPos(p["to"])
	normal = p["front"]
	Check(normal in ("north", "south", "west", "east"), "立面朝向无效")
	along = 0 if normal in ("north", "south") else 2
	sign = 1 if normal in ("south", "east") else -1
	width = b[along] - a[along]
	height = b[1] - a[1] + 1
	Check(
		a[2 - along] == b[2 - along] and 3 <= width <= 4096 and 4 <= height <= 384,
		"立面的水平坐标和高度应递增，且同处一个竖直平面",
	)
	count = rangeInt(p["bays"], 1, width // 3)
	floors = rangeInt(p["floors"], 1, height // 4)
	reveal = rangeInt(p.get("recess", 1), 0, 2)
	doors = p.get("doors", [])
	Check(
		isinstance(doors, list) and all(type(i) is int and 0 <= i < count for i in doors),
		"首层门洞所在开间无效",
	)

	panels = {}
	for row in p.get("panels", []):
		f = rangeInt(row["floor"], 0, floors - 1)
		k = rangeInt(row["bay"], 0, count - 1)
		Check((f, k) not in panels, "开间重复配置")
		Check(
			set(row) <= {
				"floor", "bay", "wall", "glass", "trim", "mullion", "sill", "head", "inset",
				"mode", "canopy", "depth", "infill",
			},
			"存在未知的开间字段",
		)
		panels[f, k] = row

	def wallPos(i, j, d):
		pos = list(a)
		pos[along] += i
		pos[1] += j
		pos[2 - along] += d * sign
		return pos

	def bayEdge(i):
		return (2 * i * width + count) // (2 * count)

	for f in range(floors):
		base = f * height // floors
		top = (f + 1) * height // floors - 1
		yield blockBox(wallPos(0, base, 0), wallPos(width, top, 0), p["wall"])
		for k in range(count + 1):
			x = bayEdge(k)
			yield blockBox(wallPos(x, base, 0), wallPos(x, top, reveal), p["frame"])
			if k == count:
				continue
			left, right = x + 1, bayEdge(k + 1) - 1
			row = panels.get((f, k), {})
			mode = row.get("mode", "entry" if f == 0 and k in doors else "window")
			Check(mode in ("window", "entry", "solid", "vent"), "开间类型无效")
			trim = row.get("trim", p.get("trim", p["frame"]))
			if "wall" in row:
				yield blockBox(wallPos(left, base, 0), wallPos(right, top, 0), row["wall"])
			entry = mode == "entry"
			if entry:
				yield blockBox(wallPos(left, base, 0), wallPos(right, top - 1, reveal), "air")
			elif mode != "solid":
				inset = rangeInt(row.get("inset", 0), 0, (right - left) // 2)
				u, v = left + inset, right - inset
				sill = base + rangeInt(row.get("sill", p.get("sill", 1)), 1, top - base - 2)
				lintel = top - rangeInt(row.get("head", p.get("head", 1)), 1, top - sill)
				panel = row.get("glass", p.get("glass")) if mode == "window" else row.get("infill")
				Check(panel, "缺少开窗或通风口材质")
				yield blockBox(wallPos(u, sill, 0), wallPos(v, lintel, 0), panel)
				if reveal:
					yield blockBox(wallPos(u, sill - 1, 1), wallPos(v, sill - 1, reveal), trim)
				mullion = row.get("mullion", p.get("mullion"))
				if mode == "window" and mullion and v - u >= 2:
					mid = (u + v) // 2
					yield blockBox(wallPos(mid, sill, 0), wallPos(mid, lintel, 0), mullion)
			if reveal:
				yield blockBox(wallPos(left, top, 1), wallPos(right, top, reveal + int(entry)), trim)
			if "canopy" in row:
				depth = rangeInt(row.get("depth", reveal + 2), 1, 8)
				yield blockBox(wallPos(left, top, 1), wallPos(right, top, depth), row["canopy"])


def buildRidgeRoof(p):
	a, b = gridPos(p["from"]), gridPos(p["to"])
	e = rangeInt(p.get("overhang", 1), 0, 6)
	axis = p.get("ridge_axis", "x")
	Check(axis in ("x", "z") and a[0] < b[0] and a[2] < b[2] and a[1] <= b[1], "屋面范围无效")
	lo = [a[0] - e, a[1], a[2] - e]
	hi = [b[0] + e, b[1], b[2] + e]
	across = 2 if axis == "x" else 0
	mid = (lo[across] + hi[across]) // 2
	Check(0 < mid - lo[across] and hi[across] - lo[across] <= 4096, "山墙宽度无效")
	yield dict(blockBox(lo, hi, p["cover"]), type="gable_roof", ridge_axis=axis, backed=True)
	left, right = lo[:], hi[:]
	left[1] = right[1] = b[1] + 1
	left[across] = mid
	right[across] = lo[across] + hi[across] - mid
	yield blockBox(left, right, p["ridge"])
	if e > 1:
		# 出檐较宽时补齐坡面与长墙之间的空隙。
		h = a[1] + round((e - 1) * (b[1] - a[1]) / (mid - lo[across]))
		if h > a[1]:
			for i in (a[across], b[across]):
				start, end = list(a), list(b)
				start[across] = end[across] = i
				end[1] = h - 1
				yield blockBox(start, end, p["cover"])
	if "gable" in p:
		for i in range(a[across], b[across] + 1):
			d = min(i - lo[across], hi[across] - i)
			h = a[1] + round(max(0, d - 1) * (b[1] - a[1]) / (mid - lo[across]))
			if h > a[1]:
				for end in (a[2 - across], b[2 - across]):
					u = [i, a[1], end] if across == 0 else [end, a[1], i]
					yield blockBox(u, [u[0], h - 1, u[2]], p["gable"])


def buildEaveRoof(p):
	"""按檐至脊的逐排升高量铺四坡屋面，角部按到两条檐边的较大距离起翘。"""
	x, y, z = gridPos(p["from"])
	a, b, c = gridPos(p["to"])
	width, depth = a - x + 1, c - z + 1
	Check(3 <= min(width, depth) and max(width, depth) <= 512 and 0 <= b - y <= 383, "四坡屋面尺寸无效")
	last = (min(width, depth) - 1) // 2
	profile = p["profile"]
	lift = p.get("lift", [])
	Check(isinstance(profile, list) and len(profile) == last + 1, "每排应有一个檐脊高度")
	Check(isinstance(lift, list) and len(lift) <= last, "起翘范围不能延伸到正脊")
	for heights in (profile, lift):
		for value in heights:
			rangeInt(value, 0, b - y)
	Check(profile[0] == 0 and profile[-1] == b - y, "断面首尾应与檐脊高度一致")
	Check(all(0 <= j - i <= 1 for i, j in zip(profile, profile[1:])), "相邻屋面应持平或升高一格")
	Check(all(0 <= i - j <= 1 for i, j in zip(lift, lift[1:] + [0])), "角部向内应持平或降低一格")
	Check(all(profile[i] + n <= b - y for i, n in enumerate(lift)), "起翘高于正脊")
	cover = p["cover"]
	ridge = p.get("ridge", cover)

	def section(u, v):
		i, j = min(u - x, a - u), min(v - z, c - v)
		row, corner = min(i, j), max(i, j)
		top = y + profile[row] + (lift[corner] if corner < len(lift) else 0)
		return top, ridge if i == j or row == last else cover, row == 0

	# 合并同一排的连续格，避免为每格创建一次写入器。
	for v in range(z, c + 1):
		start = x
		current = section(x, v)
		for u in range(x + 1, a + 2):
			nextSection = section(u, v) if u <= a else None
			if nextSection == current:
				continue
			top, material, edge = current
			yield blockBox((start, max(y, top - 1), v), (u - 1, top, v), material)
			if edge and "trim" in p:
				yield blockBox((start, top + 1, v), (u - 1, top + 1, v), p["trim"])
			start, current = u, nextSection


def gradeTerraces(p, heights, w, d):
	"""先固定台面，再对交叠的缓坡做加权过渡。水下原地形保持不变。"""
	x, y, z = p["origin"]
	water = p.get("water_y")
	pads = p.get("terraces", [])
	Check(isinstance(pads, list), "台地应为数组")
	flat, slopes = {}, {}
	work = 0
	for index, pad in enumerate(pads):
		Check(isinstance(pad, dict) and {"from", "to", "y"} <= pad.keys(), f"台地 {index} 缺少范围或标高")
		u, v = gridPos(pad["from"], 2)
		a, b = gridPos(pad["to"], 2)
		level = rangeInt(pad["y"], y, 319)
		radius = rangeInt(pad.get("blend", 4), 0, 64)
		limit = rangeInt(pad.get("limit", 383), 0, 383)
		Check(u <= a and v <= b, f"台地 {index} 的两角应递增")
		Check(water is None or level > water, f"台地 {index} 低于或等于水面")
		left, right = max(0, u - x - radius), min(w, a - x + radius)
		near, far = max(0, v - z - radius), min(d, b - z + radius)
		if left > right or near > far:
			continue
		work += (right - left + 1) * (far - near + 1)
		Check(work <= 4000000, "台地覆盖过多，请拆分地形")
		for i in range(left, right + 1):
			dx = max(u - x - i, x + i - a, 0)
			for j in range(near, far + 1):
				dz = max(v - z - j, z + j - b, 0)
				key = i, j
				h = heights[key]
				if not (dx or dz):
					if water is not None and h < water:
						raise ValueError(f"台地 {index} 侵入水体 {(x + i, z + j)}")
					if abs(level - h) > limit:
						raise ValueError(f"台地 {index} 在 {(x + i, z + j)} 挖填超过 {limit} 格")
					spec = level, pad.get("surface", p["surface"])
					if key in flat and flat[key] != spec:
						raise ValueError(f"台地 {index} 在 {(x + i, z + j)} 重叠冲突")
					flat[key] = spec
					continue
				if not radius or key in flat or (water is not None and h < water):
					continue
				t = hypot(dx, dz) / (radius + 1)
				if t >= 1:
					continue
				# 越靠近某座台地越接近其标高，边缘平滑回到原高程。
				weight = round(65536 * (1 - t) ** 2 * (1 + 2 * t))
				if weight:
					total, count, peak, bound = slopes.get(key, (0, 0, 0, 383))
					slopes[key] = total + level * weight, count + weight, max(peak, weight), min(bound, limit)
	for key, (total, count, peak, limit) in slopes.items():
		if key not in flat:
			h = heights[key]
			change = floor((total / count - h) * peak / 65536 + 0.5)
			if abs(change) > limit:
				raise ValueError(f"台地缓坡在 {(x + key[0], z + key[1])} 挖填超过 {limit} 格")
			heights[key] += change
	for key, (level, _) in flat.items():
		heights[key] = level
	return flat


def buildTerrain(p):
	"""高程采用双线性插值，起伏在网格边界处衰减到零。"""
	x, y, z = gridPos(p["origin"])
	step = rangeInt(p["step"], 1, 256)
	grid = p["heights"]
	Check(
		isinstance(grid, list)
		and len(grid) >= 2
		and isinstance(grid[0], list)
		and len(grid[0]) >= 2
		and all(
			isinstance(row, list) and len(row) == len(grid[0]) and all(type(h) is int for h in row)
			for row in grid
		),
		"高程网格无效",
	)
	w, d = (len(grid[0]) - 1) * step, (len(grid) - 1) * step
	Check((w + 1) * (d + 1) <= 250000, "地形过大，请沿公共网格边界分片")
	seed = rangeInt(p.get("seed", 0), -2147483648, 2147483647)
	amount = rangeInt(p.get("relief", 0), 0, 16)
	level = p.get("water_y")
	if level is not None:
		rangeInt(level, y, 319)

	def heightAt(i, j):
		a, b = min(i // step, len(grid[0]) - 2), min(j // step, len(grid) - 2)
		u, v = i / step - a, j / step - b

		def blend(row):
			return row[a] * (1 - u) + row[a + 1] * u

		h = (1 - v) * blend(grid[b]) + v * blend(grid[b + 1])
		# 网格边界不叠加起伏，保证分片接缝处等高。
		if amount:
			scale = max(2, step // 3)
			col, k = i // scale, j // scale
			r, s = (i % scale) / scale, (j % scale) / scale

			def value(m, n):
				t = (m * 73856093 ^ n * 19349663 ^ seed * 83492791) & 0xFFFFFFFF
				return (((t ^ (t >> 15)) * 2246822519) & 65535) / 32767.5 - 1

			def noise(n):
				return value(col, n) * (1 - r) + value(col + 1, n) * r

			h += 16 * u * (1 - u) * v * (1 - v) * amount * (noise(k) * (1 - s) + noise(k + 1) * s)
		return floor(h + 0.5)

	def fillColumn(i, j, low, high, block):
		return blockBox((x + i, low, z + j), (x + i, high, z + j), block)

	heights = {(i, j): heightAt(i, j) for i in range(w + 1) for j in range(d + 1)}
	flat = gradeTerraces(p, heights, w, d)
	threshold = rangeInt(p.get("cliff", 2), 1, 64)
	for (i, j), h in heights.items():
		Check(y <= h <= 319, "地形超出高度范围")
		slope = max(abs(h - heights.get((i + u, j + v), h)) for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1)))
		shore = level is not None and h <= level + 1
		cap = p["rock"] if slope >= threshold else p.get("bank", "sandstone") if shore else p["surface"]
		if (i, j) in flat:
			cap = flat[i, j][1]

		if h > y:
			yield fillColumn(i, j, y, h - 1, p["rock"])
		yield fillColumn(i, j, h, h, cap)
		if level is not None and h < level:
			yield fillColumn(i, j, h + 1, level, p.get("water", "water@source"))


def buildRoad(p):
	"""交叠路段按最短距离选取路面或路缘，偶数宽的中线偏移半格。"""
	points = [gridPos(q, 2) for q in p["points"]]
	Check(2 <= len(points) <= 512, "道路折线应有 2 到 512 个点")
	width = rangeInt(p["width"], 1, 64)
	shoulder = rangeInt(p.get("shoulder", 1), 0, 10)
	y = rangeInt(p["y"], -64, 319)
	# 挖填只作用于指定标高范围内已生成的地形。
	bed = p.get("grade")
	if bed is not None:
		Check(isinstance(bed, dict) and "fill" in bed, "路基缺少填充材质 fill")
		bottom = rangeInt(bed["bottom"], -64, y)
		top = rangeInt(bed["top"], y, 319)
	radius = width / 2 + shoulder
	inset = 0.5 if width % 2 == 0 else 0
	distances = {}
	offset = 0
	for (x, z), (X, Z) in zip(points, points[1:]):
		dx, dz = X - x, Z - z
		length = hypot(dx, dz)
		Check(0 < length <= 4096, "路段长度无效")
		n = max(abs(dx), abs(dz))
		# 沿长轴逐列取样，拐角处保留离中线最近的记录。
		pad = int(radius + 1)
		Check((n + 1) * (2 * pad + 1) <= 1000000, "道路过长，请分段生成")
		alongX = abs(dx) >= abs(dz)
		for k in range(-pad, n + pad + 1):
			u = x + dx * k / n
			v = z + dz * k / n
			for l in range(-2 * pad, 2 * pad + 1):
				i, j = (round(u), round(v) + l) if alongX else (round(u) + l, round(v))
				a, b = i - x - inset, j - z - inset
				t = max(0, min(1, (a * dx + b * dz) / (length * length)))
				dist = hypot(a - dx * t, b - dz * t)
				if dist < radius and ((i, j) not in distances or distances[i, j][0] > dist):
					distances[i, j] = dist, offset + length * t
			Check(len(distances) <= 500000, "路网过大，请分区生成")
		offset += length
	for (x, z), (distance, chainage) in distances.items():
		m = p["surface"] if distance < width / 2 else p.get("curb", "polished_andesite")
		if "stripe" in p and distance < width / 2 and distance <= 0.51 and int(chainage + 1e-7) % 9 < 4:
			m = p["stripe"]
		if bed is not None:
			if bottom < y:
				yield blockBox([x, bottom, z], [x, y - 1, z], bed["fill"])
			if y < top:
				yield blockBox([x, y + 1, z], [x, top, z], "air")
		yield {"pos": [x, y, z], "block": m}


def buildFootprint(p):
	"""格边坐标，按格心扫描凹多边形。内环按奇偶规则留空。"""
	low, high = p["levels"]
	rangeInt(low, -64, 319)
	rangeInt(high, low, 319)
	edges = []
	for ring in p["rings"]:
		Check(3 <= len(ring) <= 1024, "平面轮廓应有 3 至 1024 个顶点")
		for a, b in zip(ring, ring[1:] + ring[:1]):
			x, z = gridPos(a, 2)
			u, v = gridPos(b, 2)
			if z != v:
				edges.append((x, z, u, v))
	Check(2 <= len(edges) <= 2048, "平面轮廓无效")
	start = min(min(z, v) for _, z, _, v in edges)
	stop = max(max(z, v) for _, z, _, v in edges)
	Check((stop - start) * len(edges) <= 4000000, "轮廓过大，请分区建造")
	for z in range(start, stop):
		cuts = sorted(
			ceil(a + (z + 0.5 - b) * (c - a) / (d - b) - 0.5)
			for a, b, c, d in edges if min(b, d) <= z < max(b, d)
		)
		for x, end in zip(cuts[::2], cuts[1::2]):
			if x < end:
				yield blockBox((x, low, z), (end - 1, high, z), p["surface"])


def buildBasin(p):
	"""按椭圆剖面切出凹地，中心和岸线的高程分别确定。"""
	x, y, z = gridPos(p["center"])
	rx, rz = gridPos(p["radii"], 2)
	Check(2 <= min(rx, rz) and max(rx, rz) <= 256, "凹地半径无效")
	depth = rangeInt(p["depth"], 1, 128)
	rangeInt(y, -64 + depth, 319)
	rough = p.get("roughness", 0)
	Check(IsNumberList([rough], 1) and 0 <= rough <= 0.35, "岸线起伏应为 0 至 0.35")
	phase = rangeInt(p.get("seed", 0), -2147483648, 2147483647) % 360
	water = p.get("water_y")
	if water is not None:
		rangeInt(water, y - depth + 1, y)
	for a in range(-rx, rx + 1):
		for b in range(-rz, rz + 1):
			angle = atan2(b / rz, a / rx)
			r = hypot(a / rx, b / rz)
			r *= 1 + rough * (0.5 + 0.3 * sin(5 * angle + phase) + 0.2 * cos(9 * angle - phase))
			if r > 1:
				continue
			bed = y - round(depth * (1 - r * r))
			i, j = a + x, b + z
			key = "bank" if r >= 0.8 else "rock"
			yield {"pos": [i, bed, j], "block": p[key]}
			if bed < y:
				yield blockBox((i, bed + 1, j), (i, y, j), "air")
			if water is not None and bed < water:
				yield blockBox((i, bed + 1, j), (i, water, j), p.get("water", "water@source"))


def buildProfileWall(p):
	"""逐列标注残高，孔洞按局部列和相对标高留空。"""
	x, y, z = gridPos(p["origin"])
	dx, dz = gridPos(p["step"], 2)
	Check(abs(dx) + abs(dz) == 1, "墙段方向应为一个水平单位向量")
	heights = p["heights"]
	Check(1 <= len(heights) <= 8192, "墙段长度无效")
	for k, size in enumerate(heights):
		if not rangeInt(size, 0, 384):
			continue
		i, j = x + k * dx, z + k * dz
		yield blockBox((i, y, j), (i, y + size - 1, j), p["wall"])
		if "trim" in p:
			yield {"pos": [i, y + size, j], "block": p["trim"]}
	for a, b in p.get("openings", []):
		u, v = gridPos(a, 2)
		w, h = gridPos(b, 2)
		Check(0 <= u <= w < len(heights) and 0 <= v <= h < min(heights[u:w+1]), "洞口超出墙体")
		yield blockBox((x + u * dx, y + v, z + u * dz), (x + w * dx, y + h, z + w * dz), "air")


def ExpandFeature(part):
	"""将场景构件展开为基础方块图元。"""
	if part["type"] in StreetFeatures:
		return ExpandStreet(part)
	return {
		"footprint": buildFootprint,
		"basin": buildBasin,
		"profile_wall": buildProfileWall,
		"facade": buildFacade,
		"pattern": buildPattern,
		"ridge_roof": buildRidgeRoof,
		"eave_roof": buildEaveRoof,
		"terrain": buildTerrain,
		"road": buildRoad,
	}[part["type"]](part)
