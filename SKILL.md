---
name: minecraft-photo-world
license: AGPL-3.0-only
description: 按照片、图纸重建或自由设计 Minecraft 建筑，生成和检查基岩版 1.21.130 的 .mcworld。
---

# Minecraft 建造

每张地图独立目录，输入、方案和产物均放在项目内。按需[查文档](references/workflow.md)。

- **自由创作**按用途、场地和尺寸设计。按需联网查资料，记录来源与采用理由。只做用户要求的专项验收，跳过图像流程和额外存档回读。
- **按图重建**查看全部原图，按视角去重，标明栋数、方位、遮挡与估尺依据。开工前一次确认未定的还原方式和宽 X × 深 Z × 高 Y（注明单栋或全场）。不上传原图。
  - 严格还原保留布局、轮廓、留白及可见内外细节。创意拓展单列新增部分。缺少证据处注明推断。
  - 登记视角和材质，统一坐标。逐图对齐机位、查看叠加图、修正差异。回读最终存档核对方案。
- **[玩家通行](references/quality.md)** 按预期路线设置检查点。允许跳跃和攀梯，指定通路用 routes 限定范围。
- **修订**沿用已确认范围与坐标，只确认冲突项。精确尺寸设置 `exact_size`。

Python 3.9+ 标准库。以下路径相对技能目录，实际输入输出用项目路径。

```sh
python3 -I -S -B scripts/build.py plan.json output
# 按图复核，world 为上一步输出的实际存档路径
python3 -I -S -B scripts/photo_review.py plan.json photos.json review --audit --world "$world"
```

交付文件、实测尺寸和已完成的检查。按图任务附视角覆盖与剩余差异。区分脚本检查和游戏实测。
