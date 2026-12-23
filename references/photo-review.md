# 逐图复核与修订

## 分轮复核

简模用 --width 400 检查方位和体量，精模按接缝可辨程度放大，必要时另设近景相机。单张大图按横带并行，多个机位按视图调度。--workers 0 自动，内存紧张时可设为 1。精模和最终存档加 --audit，在本轮目录写 audit.json，执行与独立质量命令相同的尺寸、通行与严格验收。失败时按报告修复后另开目录，保留原有检查点。质量报告对应输入方案，采纳候选后对新方案重新运行。

    python3 -I -S -B scripts/photo_review.py plan.json photos.json detail --audit --width 960
    python3 -I -S -B scripts/photo_review.py plan.json photos.json final --audit --width 960 --previous detail --world "文件.mcworld"

--previous 指向本项目可信的上轮目录。只复用同编号、相同方案、渲染代码、方块表和预览参数且文件摘要一致的 PNG。改过方案会全部重绘。每轮重新配对原图、采样、核对存档和填写 visual.json。report.json 中 reused 为当前模型复用张数，coverage 按视角列出独立样本数、通过数、轮廓及不符标签。估计机位的指标仅作诊断。对照页可调透明度或切换差值，亮部可能来自滤镜、材质包、拍摄角度和曝光。

## 建立一一对应的视角

在项目的 plan.json 和模板里用 views 列出全部原图编号，包含室内、局部和俯视图。同一位置的裁剪图也保留各自的编号，材质投票和测量按 group 去重。用 photos.json 的 views 逐张登记。脚本按编号配对，输出顺序跟随方案。缺图、多图、重复编号和重复文件路径都会阻止复核。先核对清单与实际收到的图片数量。

    {"views":[{"id":"street"},{"id":"roof"}]}

以下 photos.json 示意两种投影。原图和相机路径相对于该清单。使用本地 PNG、JPEG 或 WebP，先处理照片旋转，size 为参与标注的图像宽高，单位为像素。PNG 会核对实际尺寸。JPEG、WebP 的方向和尺寸由模型核实。

    {"views":[
      {"id":"street","image":"street.png","marks":"street-marks.json",
       "note":"前门和右侧雨棚，背立面被遮挡",
       "probes":[{"label":"窗格","uv":[105,55],"expect":["glass"]},
                 {"label":"檐外","uv":[135,49],"expect":["air"],"check":true}]},
      {"id":"roof","image":"roof.png",
       "camera":{"size":[800,600],"eye":[40,120,30],"yaw":180,"down":90,
                 "ortho_width":80,"mirror_x":true},
       "note":"图上方朝北，按东西两端外缘定标"}
    ]}

- 每张图使用 camera 或 marks 其一，均可写内嵌对象或文件名。marks 采用[相机反推](sightlines.md)的原始标注，内部调用 pose.py，保留独立检查点误差。透视图用 hfov，正交图用 ortho_width 写整幅画面横向覆盖的世界宽度，含画面边距。正交眼点在中央射线上，放在所有目标之前，far 要覆盖最远处。可按正交相机角度核对立面和轴测图。
- 先选左右不对称的地标检查朝向。例如在上述正交例子中，图像向右为 +X，向下为 +Z。透视机位沿用原有坐标约定，镜头前向由 yaw 和 down 决定。若方向相反，在相机或 marks 顶层设 mirror_x 为 true，统一翻转相机横轴。标注使用原图坐标，保留原始建筑坐标。正交图的 marks 不参与透视拟合。
- 无法求出精确机位时，按地平线、两端锚点、近远物遮挡和画幅估计 camera。校准前只做视觉复核。斜裁、鱼眼或横滚明显的图可先校正图像，仍无法对齐时注明限制，按已知平面或剖面核对。未经独立验证，不能填写 calibrated 为 true。

## 看图并修改

    python3 -I -S -B scripts/photo_review.py plan.json photos.json review-01 --width 640
    python3 -I -S -B scripts/photo_review.py plan.json photos.json review-final --world "<生成的完整文件名.mcworld>"

每轮输出新目录。--width 指预览长边的像素上限，保留原图宽高比，--workers 为 0–8。--world 同时核对回读的最终方块和状态。页面包含原图副本，适合在项目内留存。脚本不上传图片。

1. 在简模、细化和导出后分别运行，实际打开每一对原图与重建预览。可查看 index.html，或按 report.json 的 views 读取 image 和 before。大图按区域放大，不能用首张全景代表其他视角。先核对消失方向、地平线、前后遮挡和尺度。整幅图相同方向偏移时先调整机位并重绘。
2. 按图检查外轮廓、层数与高差、门窗和透空、结构附着、方块材质与朝向、室内、植被和细部。核对阴影、材质包、反光、雾和屏幕遮挡。相同构件的不同角度一起判断，不能根据一张图把另一张图里被遮挡的结构删掉。相似的构件逐个核对开口和变体。对差异记录图号、像素范围、分组、证据和处理结果。没有可确认差异也要记录。
3. 由当前模型根据原图识别差异并修改模板、测量或材质记录。先改可确认的轮廓和连接，再改开口、材料、朝向、装饰。重新绑定并编译。每轮重绘所有视角，保持已校准的机位和预留点固定。检查新旧图与原图，出现其他区域退步时缩小修改范围或回退。不可见部分保留有依据的推断。不因缺少数值验算而略过人工可确认的修正。
4. 可量测的差异按[采样与纠偏](sightlines.md)填写 probes、outlines。支持用 label 标出构件，states 检查已知状态子集，例如 {"label":"窗台","uv":[44,50],"expect":["smooth_stone_slab"],"states":{"minecraft:vertical_half":"bottom"}}。使用 states 时逐项写明确切的方块名。检查 report.json 的 issues 和命中坐标。对照页的红圈表示标注不符的位置，每图显示前 80 处，可关闭标记后放大原图。空洞要结合后墙材质或深度。材质相同的前后两层优先用深度范围区分。
5. 可在 photos.json 顶层加入 searches 数组，每项沿用单组 search 的 label、offsets、variants、rounds 和 protect。分组按顺序处理。联合保护所有已标定区域。每项均在所有视角比较，候选还需保持支撑、尺寸和通行。最终组合只验算一次，任一机位的错误数增加、原本正确的独立点失效或轮廓交并比下降，均不接受。无改善或并列的组保持原样。只有最终组合通过才输出 candidate.json 和各图候选预览。示例为两个分组各自尝试一个平移量。

       {"searches":[{"label":"entrance","offsets":[[1,0,0]]},
                    {"label":"eaves","offsets":[[0,-1,0]]}]}

6. 自动筛选需要全部机位经过验证，每张图有筛选点和独立复核点。uncalibrated 与 unmeasured 分别列出缺校准和未标注的图片。遇到这些情况，先按第 3 步处理，并对无法确认的部分保留原方案。若状态为 accepted，仍要实际查看全部 candidate 图并将确认的改动同步回模板。visual_review 初始为 pending，脚本只能量化已标注的采样，无法替代模型看图。不要反复用同一套预留点调参。
7. 看完每张图，在当轮输出目录的 visual.json 里保留 round 和原有顺序，逐项填写 status 和 finding。可见部分经核对且没有遗留偏差写 confirmed，有可定位的差异写 revise，机位或遮挡导致无法确认写 uncertain。finding 写明图中位置、对应构件、核对依据、改动或疑点。存在候选时应对比修改前后。完成后运行下列命令。

       python3 -I -S -B scripts/photo_review.py --record review-01

   命令检查是否缺图、漏填、沿用旧轮记录或仍有采样不符却填了 confirmed。原始报告保持不变，查看 summary.json 和 reviewed.html。每次改动后在新目录重新生成整套对照与记录。对有可靠证据的剩余差异继续修订，直到没有可以确认的改善。最终交付说明原图数、配对数、已校准数、实改内容和剩余偏差。区分存档一致性与视觉还原程度。
