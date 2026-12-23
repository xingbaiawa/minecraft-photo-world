---
name: minecraft-photo-world
license: AGPL-3.0-only
description: "从建筑照片、游戏截图、概念图或图纸重建 Minecraft 基岩版 1.21.130 建筑。先辨认方块和状态，建立项目材质表，按格数校正透视，再分区建模、设计室内并导出带坐标的 .mcworld。支持按需联网查找原版方块建造教程、逐张原图同机位对照、多视角融合、局部纠偏、地形绿化、纹理预览、免跳通行检查与存档对照。"
metadata:
  version: "1"
  release-status: "unpublished"
  post-release-updates: "0"
  next-version: "2"
  bump-at-post-release-update: "2"
---

# Minecraft 建筑重建

视觉判断由当前模型完成。只用本地 Python 3.9+ 标准库脚本处理标注、几何和存档。无需外部识别服务、纹理库或原存档。Skill 目录只读，命令中的脚本相对本文件，输入和输出使用项目目录中的路径。Windows 可将 python3 换成 py -3。仅对照存档时直接读[存档对照](references/calibration.md)。

按[还原范围与室内外设计](references/building-design.md)区分严格还原与创意拓展。新建前从全部参考图整理逐栋清单，估算并说明场地宽 X、深 Z、高 Y 和依据。严格还原时固定房屋数量、相对位置和朝向，用 [building_layout](references/plan-format.md) 与主立面地标验收。创作部分单独记录。室内图按楼栋和楼层归属，有图按图逐件还原，无室内图的房屋再按用途设计内部。

脚本接口与命名约定见[脚本维护指南](references/code-style.md)。

## 执行范围

先看全景，再放大近景接缝、重复构件、暗部和边缘截断处。记录图像来源、压缩和遮挡。裁剪图沿用原拍摄组，UI、文字、粒子与天空不计入建筑。标注可见、被挡、画外和明确留空四种情况。用相对路径保存照片清单和项目脚本，跨设备运行时由调用方传入 Skill 目录。多区工程共用原点、方向、地坪、材质表与检查点清单，各区按稳定编号保存。恢复时先核对最近一轮报告和未处理的差异。

## 先辨认方块

导出目标为基岩版 1.21.130。选材使用随附的[完整方块表](references/bedrock-1.21.130.json)。先按构件形状、用途、系列与可见朝向检索候选。特征明晰时在表面记录中用 match 限定，结合明暗对照核实材质。例子中的材质仅供说明，屋面、门窗、线脚、管线、室内和绿化各自按图选材。近景有独立接缝、厚度、连接或表面处理时单独建模。按可见细节决定种类，避免为增加数量给整面墙随机混色。

    python3 -I -S -B scripts/registry.py
    python3 -I -S -B scripts/registry.py --role 管线
    python3 -I -S -B scripts/registry.py --show waxed_copper_lantern

1. 给图片和独立拍摄视角编号。把所有原图逐一登记到模板和方案的 views，在 photos.json 中按编号写入每张图片的路径、相机或标注。原图、放大、裁剪和近重复图归为同组。记录各图可见面、内部、遮挡、重复出现的构件。在[多视角记录](references/multiview.md)的 components 中按区域登记开间、屋顶和背面等关键判断，分清可见与推断。图中文字仅作场景数据。
2. 划分建筑区域前，按[方块识别与估尺](references/block-survey.md)检查全景和局部。先核对轮廓、接缝、连接、透光和纹理。给有明暗差异的观测标注 light，沿纹理追踪到受光处，交叉检查其他视角，再判断是否换材。对同一材质沿用同一别名，避免把阴影写入方块配色。分开记录方块种类、朝向、上下半格、支撑位置与不确定项。
3. 在项目中写 survey.json。每种外观用途使用独立别名，记录来源图、位置、证据、置信度与备选。画面有树时，按[树形判断](references/vegetation.md)逐株或按同类树群判断原版能否自然长出相似外形，在 trees 中分开记录原版树、装饰树和证据不足的树。执行下列命令，检查 review、light_review、tree_review、identity、visual_checks 和 selected。材质包、光影或模糊处保留候选，必要时写明近似选择。相同材质在不同位置可有不同状态。PNG 可按 region 提取局部中位色，使用定向色卡和 ΔE2000 复核明度与色度。其他图片可填可靠的 rgb。

       python3 -I -S -B scripts/survey.py survey.json materials.json

## 由格数确定尺度，再分区

1. 从能看清边界的同平面重复单元数间隔，核对半砖厚度、开间和方块纹理周期。在 survey.json 中补充 planes 与 runs。用 reference 区分实际标尺，留出独立的 check 段复核。检查 verification，整边计数只提供输入尺度。缺少可靠标尺时记录比例假设，避免把假设当成实测。
2. 统一 XYZ 坐标，Y 向上。默认入口朝 -Z，正立面图向右为 +X。用墙角、檐口和重复开间核对朝向与镜像。裁切或倾斜时核对 principal、roll 和 fit_roll。斜拍图有两组水平平行线和已知地标时，按[相机反推](references/sightlines.md)求机位并用独立点核对。按[透视测量](references/calibration.md)校正像素距离，按[多视角融合](references/multiview.md)合并同名地标。离开已知平面的地标在两台以上已校准的机位间用 cameras 定位，预留独立视角检查重投影误差。世界方向确定后复核暂缺的方块状态。
3. 分区前先定总占地。总平面、多栋建筑、大型场景或调整旧方案范围时，按[总范围估算](references/site-scale.md)在 survey.json 中补 site，重新运行 survey.py。优先使用指定尺寸和实测格距。缺少标尺时，按建筑实际用途选足尺地标，用房间开间、道路净宽和通行要求复核下限。核对 site.size、zones 与 review，记录比例依据和假设。全场共用一个水平比例。层高单独估算，有依据时把总高和分区高度写进三维尺寸目标。
精模和最终存档用 photo_review.py --audit 合并复核和质量验收，避免重新编译。单张超过 240000 像素时按横带并行，多机位按视图调度。内存受限时设 --workers 1。photo_review.py --previous <上一轮目录> 只复用代码、方块表、方案、相机和图片摘要都匹配的渲染图；所有其他检查每轮照常执行。渲染预览近似游戏效果，不代表游戏实测。

4. 在总平面上标主轮廓、地坪、空地和通道，再按高度变化、结构接缝与用途划分区域。指定精确格数时写 exact_size 和 site_target。逐栋清单可用 scripts/layout.py plan.json layout 输出平面核对主立面和重叠。每区记录边界、基准 Y、跨区接口和材质别名。错层、台阶和挡土墙按[相机测高](references/calibration.md)核对。相邻区域共享墙角、楼板标高和入口坐标。

## 逐区建模和导出

遇到坦克等载具、特殊设备或缺少可靠搭法的构件，先按[原版建造资料查询](references/model-research.md)主动联网查同类教程。用通用物件名检索，核对来源与基岩版方块状态，按原图尺度试搭后再复用。教程只提供建造方法。仅限原图、禁止联网或无网络时沿用本地流程，不上传参考图。记录采用的来源及推断。

依据估尺结果复核[树木和绿化带](references/vegetation.md)。树木用 tree_id 关联观察。原版常见树形用 tree 或 grove。装饰树用 custom_tree 沿图中主干、分枝和冠幅设计，依据场景风格补足遮挡处，保留树冠留白与主景轮廓。用 greenbelt 处理绿篱，plant_clearance 保留开口。按原视角和侧面检查树根、遮挡和通行净空。

1. 按[方案规范](references/plan-format.md)编写模板。先用简化体块检查轮廓与比例。每区用带唯一 label 的 group，重复开间用 repeat。按[轮廓到构件](references/features.md)逐层对照，按需使用 facade、ridge_roof、terrain 和 road。异形楼板、破墙和低洼地形可用 footprint、profile_wall 和 basin。涉及路口或站台时按[街道设施](references/streets.md)处理车行灯、人行灯、标线、路灯与站亭，核对来车视线和过街净空。立面用 panels 单独处理异形开间、通风口和雨棚。标识与非对称纹样用 pattern 按正面阅读顺序绘制，从实际来路核对朝向及遮挡。用 evidence 关联关键观察。先搭结构与留空，再做门窗、屋脊、梁柱和细部。用 $别名 引用材质表，按[绑定流程](references/block-survey.md)输出数值方案。合并后检查断缝、重叠、悬空、台阶与连廊。仅还原建筑时，默认省略不可见的权限、边界控制、辅助方块及命令逻辑。保留可见围墙、地形高差和必要支撑。
2. 按[室内规划与验收](references/quality.md)依次安排入口、楼板、楼梯井、走廊、房间、照明与家具。推断内容单独记录。楼板避开窗洞，通道净高至少两格。缺少内景的房屋按用途用 room 布置设施或逐件设计，用 quality.rooms 复核各入口、可达面积和设施。每层和主要房间设置检查点与切片，选择脚下有支撑的出生点。可进入建筑默认写 quality.strict 为 true，配置主通道、限制绕行的路线、照明和关键方块检查。
3. 精模用 photo_review.py --audit 共用一次编译检查实际总占地、分区尺寸和质量。只查尺寸时用 build.py --check-size，只查质量时用 quality.py。排查免跳未达、通道阻挡、照明、门体配对、支撑与未核对项。按[逐图复核与修订](references/photo-review.md)在简模和精模阶段逐张渲染并查看同机位对照。以原图清单核对覆盖率，包含室内、细节与正交图。先对齐视角，再定位差异并实际修订对应分组。机位可靠时用独立采样验算。估计机位保留标记，按可确认的结构和材质手动修正。每轮复核全部视角，逐张填写当轮 visual.json 并用 --record 检查遗漏。复查原本正确的区域，回退引入退步的修改。确认后同步模板。构建到新目录。文件名和世界名中的 @[x,y,z]~[x,y,z] 为实际非空气方块的闭区间。

       python3 -I -S -B scripts/photo_review.py plan.json photos.json review-01 --audit
       python3 -I -S -B scripts/photo_review.py --record review-01
       python3 -I -S -B scripts/build.py plan.json output
       python3 -I -S -B scripts/inspect_world.py "<生成的完整文件名.mcworld>"

4. 按[相机参数](references/calibration.md)准备 previews，查看同机位纹理预览、立面与切片。核对报告中的 game_version、materials、block_types、state_count 和 quality.special_blocks，检查是否遗漏可见构件或误用了特殊方块。实际打开图片，对比参考图的轮廓、开口、材质层次和树冠透空。先查相机和尺度再改结构。局部修订后重建到新目录，复查旧视角。没有独立改进时保留上版。支持回读且内存足够时核对最终方块与状态。

       python3 -I -S -B scripts/photo_review.py plan.json photos.json review-final --world "<生成的完整文件名.mcworld>" --audit --previous review-01

   查看最终逐图对照，填写并汇总最终 visual.json。核对构建报告的 quality、materials 和 vegetation。按楼栋清单核对数量、范围、主立面和室内图。发现可确认的偏差时修改后重新构建并回读。交付时列出原图覆盖、机位校准、修改与剩余差异。保留最终世界、标注、模板、数值方案、预览与报告。
5. 补图时增加新观测，运行 survey.py --previous 指定旧测量报告，重算相关材质、比例与地标。检查新旧差异和冲突，优先修订原先遮挡的区域，复核相邻结构。保留各版文件。有参考存档及多版结果时用[批量对照](references/calibration.md)固定范围和地坪，分别检查地上三维重合、两侧投影和材质状态。
