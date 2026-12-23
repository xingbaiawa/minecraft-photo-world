"""在单次构建内调度多机位预览。"""

import os
import sys
from pathlib import Path

from camera import RenderCamera
from camera_scene import NewBlockVolume, BlockVolume
from plan_io import Check
from preview import WritePNG


def initCameraWorker(scene, colors):
	global workerScene, workerColors
	workerScene, workerColors = scene, colors


def renderView(job):
	config, path = job
	RenderCamera(workerScene, config, path, workerColors)


def packStrips(strips, width):
	stride = width * 3 + 1
	pixels = bytearray()
	for rows in strips:
		Check(len(rows) % stride == 0, "相机分带高度或 PNG 行长度无效")
		for offset in range(0, len(rows), stride):
			pixels.append(0)
			pixels.extend(rows[offset + 1:offset + stride])
	return pixels


def renderStrip(job):
	config, rows = job
	return RenderCamera(workerScene, config, None, workerColors, rows)


def cameraWorkers(scene, jobs, limit):
	if limit == 1 or not jobs or not isinstance(scene, BlockVolume):
		return 1
	# 交互式调用没有可供子进程重新导入的入口。
	main = getattr(sys.modules.get("__main__"), "__file__", None)
	if not main or not Path(main).is_file() or getattr(sys, "frozen", False):
		return 1
	pixels = sum(map(sampleCount, jobs))
	if pixels < 240000 and not limit:
		return 1
	cpus = getattr(os, "process_cpu_count", os.cpu_count)() or 1
	budget = max(1, (96 << 20) // max(1, memoryview(scene.cells).nbytes))
	work = max(1, (pixels + 179999) // 180000) if len(jobs) == 1 else len(jobs)
	return min(work, cpus, limit or 4, budget)


def RenderCameras(folder, name, blocks, bounds, plan, workers=0):
	"""RenderCameras 按原序编号，先分派采样量较大的视图。"""
	jobs = []
	for i, config in enumerate(plan.get("previews", []), 1):
		Check("alignment" not in config, "预览相机应使用模型坐标")
		jobs.append((config, folder / (name + f".view-{i:02d}.png")))
	if not jobs:
		return
	colors = plan.get("colors")
	scene = NewBlockVolume(blocks, bounds)
	count = cameraWorkers(scene, jobs, workers)
	if count > 1:
		try:
			from concurrent.futures import ProcessPoolExecutor
			from concurrent.futures.process import BrokenProcessPool
		except ImportError:
			count = 1
	if count > 1:
		try:
			with ProcessPoolExecutor(
				max_workers=count, initializer=initCameraWorker, initargs=(scene, colors)
			) as pool:
				if len(jobs) == 1:
					config, path = jobs[0]
					w, h = config.get("size", [800, 450])
					step = max(1, (h + 3 * count - 1) // (3 * count))
					strips = [(config, (y, min(h, y + step))) for y in range(0, h, step)]
					WritePNG(path, w, h, packStrips(pool.map(renderStrip, strips), w))
					return
				for _ in pool.map(renderView, sorted(jobs, key=sampleCount, reverse=True)):
					pass
			return
		except (BrokenProcessPool, OSError):
			# 受限环境无法派生进程时由主进程重绘。
			pass
	for config, path in jobs:
		RenderCamera(scene, config, path, colors)


def sampleCount(job):
	config, _ = job
	width, height = config.get("size", [800, 450])
	return width * height * config.get("samples", 1) ** 2
