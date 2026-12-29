# Scripts

| 领域 | 入口 |
| --- | --- |
| 方案与世界 | `build.py`, `bedrock.py`, `archive.py`, `inspect_world.py` |
| 材质与方块 | `registry.py`, `materials.py`, `color.py`, `texture.py` |
| 尺度与相机 | `survey.py`, `measure.py`, `calibrate.py`, `pose.py`, `camera.py` |
| 复核 | `quality.py`, `traversability.py`, `photo_review.py`, `compare.py`, `regress.py` |
| 工作台 | `studio.py`, `studio_task.py`, `studio_server.py`, `studio.html` |

## 工作台

```text
python3 -I -S -B scripts/studio.py list .
python3 -I -S -B scripts/studio.py new demo --out demo
python3 -I -S -B scripts/studio.py files demo/plan.json
python3 -I -S -B scripts/studio.py evaluate demo/plan.json --cell 0,64,0
python3 -I -S -B scripts/studio.py render demo/plan.json --out out/preview.png --pick 0.5,0.5
python3 -I -S -B scripts/studio.py studio demo
```

`evaluate` 和 `render` 支持 `--part`、`--set path=JSON`。仅覆盖已有字段，本次运行后失效。`studio` 的保存按钮才会写回方案。拾取结果包含方块、坐标和来源部件。

`blocks` 查询方块。`bindings` 查看或写入材质绑定。`pack` 只复制方案 JSON。
