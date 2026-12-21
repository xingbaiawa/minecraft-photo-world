# plan.json

文件为 UTF-8 JSON。所有位置均为绝对整数 [x,y,z]，Y 向上，主世界 -64 至 319。脚本按最终非空气方块算边界，包括突出屋檐与台阶。无需加入无关地面。输出为创造模式、无预建周边地形的独立世界。

[总范围估算](site-scale.md)可在绑定时把模板里的 zone、site_point 转成整数坐标。site_target 为全场 [X 宽度,Z 进深]，group_targets 按顶层 group 的唯一 label 给出重点分区的同类尺寸。使用 build.py plan.json --check-size 可只编译并核对占地，不写存档。已有方案省略这些字段时仍可构建。

- name 为不带后缀和坐标的名称。views 使用图像编号，inference_notes 记录结构假设。两项可省略，构建报告仅统计条目数。spawn 是脚部坐标，脚下有方块，脚和头为空。checkpoints 为同样的坐标数组。cuts 为水平剖切的 Y 数组，建议地板以上 1 至 2 格。
- palette 将别名映射为基岩版 1.21.130 短名或带 name、states 的对象。例 {"梁":"stripped_pale_oak_log@x","吊灯":"waxed_weathered_copper_lantern@hanging","格栅":"waxed_oxidized_copper_grate","灯泡":{"name":"copper_bulb","states":{"lit":true}}}。可加 minecraft: 前缀。方块名、状态名、值域和类型按[随附方块表](bedrock-1.21.130.json)验证。布尔值写 true 或 false。colors 可按实际短名指定六位 RGB 字符串，无井号。预览色为近似值。
- parts 数组从前往后覆盖，然后应用 blocks 数组。普通图元用 block 引用别名或方块名。air 擦除。pos 为单点。默认 box 使用 from、to（包含两端），hollow 为 true 时只画外壳，内部已有方块不会被擦除。单格厚度的盒子是实心平面。line 沿端点插值。
- [树木和绿化带](vegetation.md)的 tree、custom_tree、grove、greenbelt 在其他方块完成后种植。用 plant_clearance 指定禁种范围。它只影响植被图元，不放置方块。
- type 为 repeat 或 group 时用 parts（或单个 part）、count 和 step，每次平移一个 step，允许嵌套。group 和 repeat 支持整数 offset，例如 {"type":"group","offset":[0,2,0],"parts":[{"pos":[6,64,9],"block":"stone"}]} 在 [6,66,9] 放置方块。各层偏移和每次重复的 step 累加。分区调整时同步修改独立的出生点和检查点，跨区楼梯与连廊单独核对。例如 {"type":"repeat","count":5,"step":[3,0,0],"part":{"from":[1,66,0],"to":[2,68,0],"block":"glass"}}。
- cylinder、tower、cone、dome 用底部 center、radius、height，可选 hollow。gable_roof 和 hip_roof 用 from、to 给定屋檐到最高点的包围盒，默认薄壳，可设 solid。双坡屋顶 ridge_axis 为 x 或 z，山墙另补。
- [建筑与环境图元](features.md)支持 pattern 朝向图案、facade 立面、ridge_roof 屋顶、terrain 高程地形和 road 折线路面。地形在先，挖填和结构在后。
- 楼梯使用 staircase，特殊形状可用 repeat。按[室内与验收](quality.md)设置 quality。常规检查允许跳一级，免跳检查验证正放楼梯方向、平台和净空。可指定通道、禁入区、照明和关键方块状态。
- 正投影与等轴测 PNG 保留纯色示意，玻璃按实色显示。front 从 -Z 看，left 从 -X 看，top 朝下，图上方是 -Z。报告记录几何、材料统计和检查点。脚本只写普通方块和状态，无方块实体、物品、命令、红石功能或生物。检查器仅适用于本工具刚导出的原名文件。
- previews 是可选的[相机配置](calibration.md)数组。例 [{"eye":[17.5,76,-26],"yaw":-33,"down":7,"hfov":82,"size":[384,216],"far":58}]。使用模型坐标，不带 alignment。构建时依次输出 .view-01.png 等透视预览。textured 默认为 true。

## 细部与材质

从图片建模时先按[方块识别与估尺](block-survey.md)生成项目材质表，在模板引用 $别名，经过绑定后再构建。已有纯数值方案仍可直接构建。楼梯等建造默认值只适用于方案阶段。

- ladder@north、ladder@south、ladder@west、ladder@east 对应 facing_direction 的 2、3、4、5，方向指梯面朝向，背面需要支撑。普通、灵魂及各氧化阶段的铜灯笼用 @hanging 或 @standing，核对顶部附着和底面支撑。water@source 和 lava@source 表示源头，流动液面用显式状态。预览和路线检查不模拟流体更新。

- 短名可带状态。例 smooth_stone_slab@bottom、polished_andesite_slab@top、normal_stone_stairs@east、oak_stairs@north:top、quartz_pillar@x、bone_block@y。楼梯方向指高的一侧，east / west / south / north 依次对应 +X / -X / +Z / -Z。默认楼梯为 east，半砖为 bottom，柱轴为 y。带 pillar_axis 的原木、柱和锁链可写 @x、@y、@z。货架等带 minecraft:cardinal_direction 的方块可写 @north、@south、@west、@east。带 facing_direction 的木桶等也可用 @up 和 @down。使用 scripts/registry.py --show 名称 检查可选值。
- 编译时对未指定字段补建造默认值，显式 states 优先。所有含 persistent_bit 的树叶默认持久。墙臂和柱、门的上下两格、床头与床尾按实际邻接关系分别指定。方块表列出存储状态，不能保证任意组合放入世界后保持稳定。箱子内容、告示牌文字、旗帜图案等依赖方块实体，当前只写方块层。
- 以 mix 代替 block，按固定种子和绝对坐标混合。例 {"from":[0,64,0],"to":[24,72,0],"mix":{"white_concrete":7,"white_wool":2,"smooth_quartz":1},"seed":8}。权重为正整数。有光影、滤镜或材质包时，按叶簇、玻璃、金属接缝等结构特征复核材质，避免把树冠做成木板等实心材料。oak_leaves、cherry_leaves 默认使用持久树叶。优先保持主色、线脚和大色带，避免全场随机噪点。重力方块下方需有支撑，易融材料受光照和方块更新影响。
- 同一层级的装饰用半砖收边、楼梯过渡、栏杆和细柱表达尺寸。检查游戏版本和朝向。台阶与装饰的碰撞近似按整格估算，另行核对可通行宽度。
## 入口与垂直交通

- arch 在 from 到 to 之间填充带半椭圆顶的拱形区域。axis 选 x 或 z 作为宽度方向，另一水平轴为厚度。rise 是顶部弧线的高度，默认宽度取半向下取整。先设置外拱，再用较小的 air 拱开洞。例 {"type":"arch","axis":"x","from":[-3,65,0],"to":[3,71,1],"rise":3,"block":"air"}。
- staircase 的 from 和 to 指首级与末级的对角方块，axis 为上升的水平轴。每前进一格上升一格，另一水平轴决定梯宽。楼梯方块自动匹配上升方向。例 {"type":"staircase","from":[0,65,5],"to":[1,69,1],"axis":"z","cut":true,"block":"oak_stairs"}。cut 默认关闭，开启时清除每级上方三格，在楼板完成后、扶手和灯具之前执行。可选 under 材质在每级下方的空位补一格托底。检查顶层净空、起止平台和两端动线。
- 空心穹顶和锥体逐层向内补齐到下一圈，保留内部空腔。轴向校准后需重新计算半径和高度；楼梯也需按新的楼层间距重新布置。
