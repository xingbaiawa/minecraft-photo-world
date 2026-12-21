# 室内规划与验收

## 设计顺序

1. 在原图逐个标记入口、窗台、楼板、半层、楼梯窗和能看到的内景。确定各层脚部 Y 与楼板厚度。看不到内部时，根据建筑用途设计，单独记录在 inference_notes 和[构件观察](multiview.md)中。
2. 先连通入口、门厅、走廊和每层平台。按楼层高差预留梯段长度，直梯不够时改为双跑或转角梯。每个转角留平台，梯顶预留前进或转身空间。检查首末级、梯下和楼板切口。主要入口和公共走廊能容纳时优先留两格宽、三格净高，窄门需保证至少两格净高。
3. 让房间服务于功能。教室的讲台和课桌面向同一方向并留侧道，阅读区靠窗，书架之间留通道，仓库的大门通向装卸区，设备间留检修空间。楼梯井与隔墙避开窗心。遮挡处延续相邻开间，保留真实外轮廓。
4. 每间主要房间选择门内与常用位置，每层选择入口与梯顶作为 checkpoints。为主通道设置 passages。用 routes.avoid 排除穿过其他房间或从建筑外侧绕行的捷径。分开检查大厅到房间、平台到下一层、楼层回到出口。
5. 在主要房间与转角布灯，检查灯具附着和暗处采样。最后加家具、绿化、栏杆和标志。重新编译并查看切片，检查路径、家具朝向、视线与门洞。必要时在窗外同视角复核可见内景。

门由相邻两格组成，使用同一短名，下半扇 upper_block_bit 为 false，上半扇为 true。支撑报告 examples 中 door_pair 标出缺失或上下位置错误的半扇，door_base 标出下方缺少支撑的门。expected 为需复核的坐标。检查覆盖配对和门槛，开合净空与铰链朝向还需结合现场核对。

## 方案字段

把 quality 放在 plan.json 顶层。下例包含两层建筑的入口、上层路线、照明和踏步方向。检查坐标为绝对方块坐标，各项 id 在本方案内唯一。脚部坐标为站立时脚占用的第一格。

    {
      "strict":true,
      "passages":[{"id":"entry","from":[-1,65,-6],"to":[1,67,-4]}],
      "routes":[{"id":"upper","goals":[[0,70,-2],[5,70,3]],
                 "avoid":[{"from":[-8,65,4],"to":[3,72,4]}]}],
      "lights":[{"id":"reading","pos":[0,71,-2],"minimum":10}],
      "landmarks":[{"id":"tread","pos":[6,65,-1],"expect":["oak_stairs"],
                    "states":{"weirdo_direction":2,"upside_down_bit":false}}]
    }

- passages 使用两角从小到大排列的闭区间，from 的 Y 为脚部，至少两格高。底面下每一列要有支撑，框内应保持畅通。分段检查不同标高。此范围也用作种植禁区。
- routes 的 start 默认出生点，各 goals 从同一出发点分别寻路。avoid 是不允许脚部进入的绝对区域。需要按顺序经过不同位置时分段设置 start 与 goals。根级 checkpoints 和路线端点会预留种植净空。
- lights 在 pos 估计海晶灯、荧石、灯笼、铜灯泡等方块光。铜灯泡按 lit 与氧化阶段计光。minimum 取 1–15，默认 1。按六个相邻方向每格衰减一级，穿过空气、已支持花卉、玻璃、栏杆、锁链和铜格栅。忽略天光、光影、版本差异与多数特殊透光方块。优先在站立处采样。
- landmarks 的 expect 为可接受的基岩版短名列表，空气写 air。可用 states 限定部分状态。适合固定入口、窗框、楼梯、树叶与持久化状态。以能独立核对的位置作验收点。
- strict 默认为 false，便于旧方案继续使用。新建可进入建筑默认写 true。始终要求出生点可站立，常规寻路能以一级跳跃到达检查点。启用严格模式后，还要求免跳通行、严格出生点、通过全部配置项且没有已知缺失支撑。独立构件只提示复核。
- 免跳寻路保留两格脚头空间和升降处额外净空，水平四向移动。跨一级必须沿高处正放楼梯的上升方向或反向下行。整块高差会中断路线。半砖、地毯、门、攀爬、流体和转角楼梯碰撞为简化处理。按实际游戏复核特殊路线。不要为了通过检查删除有依据的构件或跳过检查点。

## 执行和判断

在项目目录使用新的报告文件名。脚本路径相对 Skill 根目录。

    python3 -I -S -B scripts/build.py plan.json --check-size
    python3 -I -S -B scripts/quality.py plan.json audit.json
    python3 -I -S -B scripts/build.py plan.json output
    python3 -I -S -B scripts/inspect_world.py "<完整路径.mcworld>"
    python3 -I -S -B scripts/quality.py plan.json final.json --world "<完整路径.mcworld>"

quality.py 分析最终合并方块。修正未达点时先按 Y 和翼楼分组，从第一个失败的平台反查梯向、净空和隔墙。passage 的 examples 给出前几个阻挡或缺地板位置。structure 统计六面连通与部分附件支撑。可用 [support.py](sightlines.md) 单独诊断。严格条件未通过时，quality.py 在生成诊断报告后返回失败，build.py 在写存档前终止。坐标无效、无法编译、无法回读等输入错误可能在写报告前终止。

| 字段 | 读法 |
| --- | --- |
| status | review 表示存在待查项，partial 表示部分检查未配置，checked 表示配置的各类检查通过。 |
| warnings、untested | 查看需复查的类别和未配置项。单独检查缺失视角与遮挡范围。 |
| no_jump、checks、failed | 查看免跳可达数、未达坐标、各项结果和失败编号。 |
| evidence、survey、assumptions | 查看构件证据分布、材质和树形复核数量及推断备注数量。详情回到项目的测量报告。 |
| leaf_blocks、unlisted_blocks | 树叶短名的数量与未收录方块清单。最终使用的具体短名和数量见构建报告 materials。 |
| special_blocks | 标记本次出现的技术、教育和旧版条目，核对是否符合用途。 |
| archive、world_matches_plan | 构建报告 game_version 和 network_version 给出目标版本与协议号。构建时回读 level.dat 校验版本。quality.archive 记录校验批次数和是否自动解码。单独执行 --world 后，world_matches_plan 表示选区内主层方块坐标、名称和状态与方案相符。 |

构建时分批检查写入结果，最多 100 万方块时同时解码核对。较大项目使用 --world 时需额外内存，并受[存档读取限制](calibration.md)约束。报告只覆盖配置过的检查。交付时区分实测、视觉推断、自动检查和实际游戏验证，说明仍需确认的区域。各项通过不能换算成整图还原百分比。
