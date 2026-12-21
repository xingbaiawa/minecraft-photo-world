"""在单次构建内调度多机位预览。"""

import os
import sys
from pathlib import Path

from camera import RenderCamera
from camera_scene import NewBlockVolume, BlockVolume
from plan_io import Check


def initCameraWorker(scene, colors):
	global workerScene, workerColors
	workerScene, workerColors = scene, colors


def renderView(job):
	config, path = job
	RenderCamera(workerScene, config, path, workerColors)


def cameraWorkers(scene, jobs, limit):
	if limit == 1 or len(jobs) < 2 or not isinstance(scene, BlockVolume):
		return 1
	# 交互式调用没有可供子进程重新导入的入口。
	main = getattr(sys.modules.get("__main__"), "__file__", None)
	if not main or not Path(main).is_file() or getattr(sys, "frozen", False):
		return 1
	pixels = sum(map(sampleCount, jobs))
	if pixels < 180000 and not limit:
		return 1
	cpus = getattr(os, "process_cpu_count", os.cpu_count)() or 1
	return min(len(jobs), cpus, limit or 4)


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
