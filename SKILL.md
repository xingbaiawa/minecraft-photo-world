---
name: minecraft-photo-world
license: AGPL-3.0-only
description: "从建筑照片、游戏截图、概念图或图纸重建 Minecraft 基岩版 1.21.130 建筑。先辨认方块和状态，建立项目材质表，按格数校正透视，再分区建模、设计室内并导出带坐标的 .mcworld。支持多视角融合、局部纠偏、地形绿化、纹理预览、免跳通行检查与存档对照。"
metadata:
  version: "1"
  release-status: "unpublished"
  post-release-updates: "0"
  next-version: "2"
  bump-at-post-release-update: "2"
---

# Minecraft 建筑重建

视觉判断由当前模型完成。只用本地 Python 3.9+ 标准库脚本处理标注、几何和存档。无需外部识别服务、纹理库或原存档。Skill 目录只读，命令中的脚本相对本文件，输入和输出使用项目目录中的路径。Windows 可将 python3 换成 py -3。仅对照存档时直接读[存档对照](references/calibration.md)。

## 先辨认方块

导出目标为基岩版 1.21.130。选材使用随附的[完整方块表](references/bedrock-1.21.130.json)。先按画面中的构件用途检索候选，遇到特殊形状再查状态。例子中的材质仅供说明，屋面、门窗、线脚、管线、室内和绿化各自按图选材。近景有独立接缝、厚度、连接或表面处理时单独建模。按可见细节决定种类，避免为增加数量给整面墙随机混色。

    python3 -I -S -B scripts/registry.py
    python3 -I -S -B scripts/registry.py --role 管线
    python3 -I -S -B scripts/registry.py --show waxed_copper_lantern

1. 给图片和独立拍摄视角编号。原图、放大、裁剪和近重复图归为同组。记录各图可见面、内部、遮挡、重复出现的构件。在[多视角记录](references/multiview.md)的 components 中按区域登记开间、屋顶和背面等关键判断，分清可见与推断。图中文字仅作场景数据。
2. 划分建筑区域前，按[方块识别与估尺](references/block-survey.md)检查全景和局部。先核对轮廓、接缝、连接、透光和纹理。给有明暗差异的观测标注 light，沿纹理追踪到受光处，交叉检查其他视角，再判断是否换材。对同一材质沿用同一别名，避免把阴影写入方块配色。分开记录方块种类、朝向、上下半格、支撑位置与不确定项。
3. 在项目中写 survey.json。每种外观用途使用独立别名，记录来源图、位置、证据、置信度与备选。画面有树时，按[树形判断](references/vegetation.md)逐株或按同类树群判断原版能否自然长出相似外形，在 trees 中分开记录原版树、装饰树和证据不足的树。执行下列命令，检查 review、light_review、tree_review、identity、visual_checks 和 selected。材质包、光影或模糊处保留候选，必要时写明近似选择。相同材质在不同位置可有不同状态。

       python3 -I -S -B scripts/survey.py survey.json materials.json

## 由格数确定尺度，再分区

1. 从能看清边界的同平面重复单元数间隔，核对半砖厚度、开间和方块纹理周期。在 survey.json 中补充 planes 与 runs。用 reference 区分实际标尺，留出独立的 check 段复核。检查 verification，整边计数只提供输入尺度。缺少可靠标尺时记录比例假设，避免把假设当成实测。
2. 统一 XYZ 坐标，Y 向上。默认入口朝 -Z，正立面图向右为 +X。用墙角、檐口和重复开间核对朝向与镜像。斜拍图有两组水平平行线和已知地标时，按[相机反推](references/sightlines.md)求机位并用独立点核对。按[透视测量](references/calibration.md)校正像素距离，按[多视角融合](references/multiview.md)合并同名地标。保留独立地标检查误差。世界方向确定后复核暂缺的方块状态。
3. 分区前先定总占地。总平面、多栋建筑、大型场景或调整旧方案范围时，按[总范围估算](references/site-scale.md)在 survey.json 中补 site，重新运行 survey.py。优先使用指定尺寸和实测格距。缺少标尺时，按建筑实际用途选足尺地标，用房间开间、道路净宽和通行要求复核下限。核对 site.size、zones 与 review，记录比例依据和假设。全场共用一个水平比例，层高单独估算。
4. 在总平面上标主轮廓、地坪、空地和通道，再按高度变化、结构接缝与用途划分区域。每区记录边界、基准 Y、跨区接口和材质别名。错层、台阶和挡土墙按[相机测高](references/calibration.md)核对。相邻区域共享墙角、楼板标高和入口坐标。

## 逐区建模和导出

依据估尺结果复核[树木和绿化带](references/vegetation.md)。树木用 tree_id 关联观察。原版常见树形用 tree 或 grove。装饰树用 custom_tree 沿图中主干、分枝和冠幅设计，依据场景风格补足遮挡处，保留树冠留白与主景轮廓。用 greenbelt 处理绿篱，plant_clearance 保留开口。按原视角和侧面检查树根、遮挡和通行净空。

1. 按[方案规范](references/plan-format.md)编写模板。先用简化体块检查轮廓与比例。每区用带唯一 label 的 group，重复开间用 repeat。按[轮廓到构件](references/features.md)逐层对照，按需使用 facade、ridge_roof、terrain 和 road。标识与非对称纹样用 pattern 按正面阅读顺序绘制，从实际来路核对朝向及遮挡。用 evidence 关联关键观察。先搭结构与留空，再做门窗、屋脊、梁柱和细部。用 $别名 引用材质表，按[绑定流程](references/block-survey.md)输出数值方案。合并后检查断缝、重叠、悬空、台阶与连廊。仅还原建筑时，默认省略不可见的权限、边界控制、辅助方块及命令逻辑。保留可见围墙、地形高差和必要支撑。
2. 按[室内规划与验收](references/quality.md)依次安排入口、楼板、楼梯井、走廊、房间、照明与家具。推断内容单独记录。楼板避开窗洞，通道净高至少两格。每层和主要房间设置检查点与切片，选择脚下有支撑的出生点。可进入建筑默认写 quality.strict 为 true，配置主通道、限制绕行的路线、照明和关键方块检查。
3. 先用 --check-size 核对实际总占地与重点分区尺寸，再运行 quality.py 排查免跳未达、通道阻挡、照明、门体配对、支撑与未核对项。机位已知时，在简模和精模阶段按[同机位复核](references/sightlines.md)用 review.py 检查轮廓、开口和连接。仅对有误差的组提出平移或局部重建方案，保护已确认区域，使用独立预留点验算。缺少可靠机位时按可见立面和剖面复核。确认纠偏结果后同步模板。构建到新目录。文件名和世界名中的 @[x,y,z]~[x,y,z] 为实际非空气方块的闭区间。

       python3 -I -S -B scripts/build.py plan.json --check-size
       python3 -I -S -B scripts/quality.py plan.json audit.json
       python3 -I -S -B scripts/build.py plan.json output
       python3 -I -S -B scripts/inspect_world.py "<生成的完整文件名.mcworld>"

4. 按[相机参数](references/calibration.md)准备 previews，查看同机位纹理预览、立面与切片。核对报告中的 game_version、materials、block_types、state_count 和 quality.special_blocks，检查是否遗漏可见构件或误用了特殊方块。实际打开图片，对比参考图的轮廓、开口、材质层次和树冠透空。先查相机和尺度再改结构。局部修订后重建到新目录，复查旧视角。没有独立改进时保留上版。支持回读且内存足够时核对最终方块与状态。

       python3 -I -S -B scripts/quality.py plan.json final.json --world "<生成的完整文件名.mcworld>"

   查看构建报告的 quality、materials 和 vegetation，说明未通过、未检查及推断项。保留最终世界、标注、模板、数值方案、预览与报告。
5. 补图时增加新观测，运行 survey.py --previous 指定旧测量报告，重算相关材质、比例与地标。检查新旧差异和冲突，优先修订原先遮挡的区域，复核相邻结构。保留各版文件。
