# 室内规划与验收

## 检查重点

按需核对入口、楼层净空、楼梯平台、门窗与设施操作面。通道用 passages，路线用 routes，排除绕行用 avoid。原图可见的内景按图逐件布置。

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
- routes 的 start 默认为出生点，检查从起点到各个 goals 的路线。指定中途必经点时按顺序拆成多段，上一段的终点作为下一段的 start。根级 checkpoints 和路线端点预留种植净空。
- within 用一个闭区间限定脚部活动范围，avoid 用闭区间列表划出禁区。检查覆盖起点、终点、门洞、升降和跳跃经过的位置。范围包含起跳和腾空时的脚部高度。两项均可省略。
- 寻路可沿门洞法线从已打开的双格门一侧直穿到另一侧。要求门上下同名配对、下扇 open_bit 为 true、门槛有支撑、出口同高可站立且门洞与出口都未禁行。关闭的门仍视为阻挡。检查点放在门前后，门格本身不作站位。passages 的净空盒仍避开门扇。门边若有破口，用 landmarks 固定门框。能从独立入口到达楼梯不代表店内没有通往楼梯的暗门，另看隔墙切片。
- lights 在 pos 估计海晶灯、荧石、灯笼、铜灯泡等方块光。铜灯泡按 lit 与氧化阶段计光。minimum 取 1–15，默认 1。按六个相邻方向每格衰减一级，穿过空气、已支持花卉、玻璃、栏杆、锁链和铜格栅。忽略天光、光影、版本差异与多数特殊透光方块。优先在站立处采样。
- landmarks 的 expect 为可接受的基岩版短名列表，空气写 air。可用 states 限定部分状态。适合固定入口、窗框、楼梯、树叶与持久化状态。以能独立核对的位置作验收点。
- landmarks 可选 visible_from，给出 1–64 个视点的绝对实数坐标，如 [[3.5,2.6,-13.5],[3.5,2.6,-2.5]]。视点位于空气格内，离目标格中心不超过 2047 格。每条射线应首先命中目标格，报告的 sightlines 列出命中的坐标和方块。适合[信号灯片](streets.md)、站牌和实心标志。玻璃和树叶也算遮挡，目标选外表面。局部透空、薄片和半砖需另看预览，射线通过不代表整个图案清晰。

## 玩家通行

根级 checkpoints 和房间入口均从出生点检查可达性。路线默认使用 `"movement": "normal"`。站立时脚下需要支撑，脚部和头部共留两格净空。沿水平四向检查相邻格，允许跳上或走下一格高的完整方块。低侧正上方还需多留一格，落点须能站立。两格高的直墙无法直接翻越。

- 同高直跳可跨一格空隙。起落两端各留三格净高，空隙上方留四格。跳跃段用 routes 检查。passages 逐列检查地面和净空，跨空处会报缺地板。
- 竖梯逐节检查朝向、背板和净空，在梯顶检查跨出位置。悬空梯格只供攀爬，目标放在平台上。支撑报告用 ladder_back 标识无效背板。
- 需要全程步行的路线单独设 `"movement": "walk"`。整格升降需顺着正放楼梯，允许半格踏步。此路线不使用跳跃或竖梯。
- 长跳、斜跳、助跑、特殊碰撞和流体运动需在游戏中复核。脚本按方格估计，未找到路径时先核对站位、净空和范围。

例如窗台比地面高一格，两侧脚部 Y 为 65，窗台上方的 66、67 两格留空。下面的路线沿 X 直穿窗口，旁门无法代替这条路线。

    {"id":"window","start":[0,65,0],"goals":[[2,65,0]],
     "within":{"from":[0,65,0],"to":[2,66,0]}}

### 验收级别

`quality.strict` 只控制验收失败时的处理。两种模式使用相同的通行规则，构建存档都要求出生点可站立、全部根级检查点可达。

| strict | 额外检查失败或附件缺少支撑时 |
| --- | --- |
| false（默认） | 记入报告，允许导出。 |
| true | 写出存档前停止。用 quality.py 查看失败项。 |

额外检查包括已配置的路线、房间、通道、照明和地标。未配置项列入 untested，独立构件列为复核项。单独运行 quality.py 时，验收结果先写入报告，严格模式下验收失败还会返回非零退出码。

## 房间布置和验收

先确定用途与门窗、通道、隔墙，再填家具。可见设施按图建造，遮挡房间可在 parts 中使用 room。from 和 to 框住室内净空间，底面为脚部坐标，平面各边 3–128 格、高 2–64 格。入口 entry 在框内。房间与已有楼板、楼梯和外墙按图元顺序组合，位置随分组偏移。

    {"type":"room","from":[1,1,1],"to":[7,3,7],"entry":[4,1,1],
     "keep":[[4,1,6]],"furniture":["barrel","crafting_table"]}

furniture 为非空有序数组，支持方块名、别名和状态对象。arrangement 默认 spread，沿边分散并避开中心线。run 沿同一面连续排列。两者均预留入口、keep 和操作空间。别名和状态对象自行指定朝向。

在 quality 下独立配置 rooms，适用于手工与自动布置。使用绝对坐标。最终成图从出生点到达 entry 后，从该点在房内同层按四方向统计可达格数。minimum 默认向上取整到净面积一半。fixtures 按脚部高度的实际方块短名和最低数量验收，只有紧邻可达格的设施计入，每格最多一次。报告分别列出 connected、area 和 missing。室内区域自动预留种植净空。

    {"rooms":[{"id":"shop","from":[1,1,1],"to":[7,3,7],"entry":[4,1,1],
      "minimum":30,"fixtures":{"crafting_table":1,"barrel":1}}]}

给操作方向重要的设施另设 fronts，写在对应房间内。pos 为实际设施格，block 为方块短名，side 为预期操作侧。下例要求炉口朝东，房间入口能在室内走到它东边第一格。验收按房间底层脚部高度取站位，柜体上层的取用距离需另看室内视图。

    {"id":"kitchen","from":[1,1,1],"to":[7,4,9],"entry":[4,1,1],
     "fronts":[{"pos":[1,1,4],"block":"furnace","side":"east"},
               {"pos":[1,1,5],"block":"crafting_table","side":"east"}]}

side 取 east、west、south、north。熔炉、高炉、烟熏炉、讲台和木桶还检查水平朝向。其他设施只查名称和站位。报告中的 facing 为 null 时没有校验实际朝向。朝上或朝下的木桶另用 landmarks.states 和通路检查。布置 spread 设施时，待整组位置确定后再将默认设施转向剩余通道。替换材质须自行设置对应状态。

## 执行和判断

在项目目录使用新的报告文件名。脚本路径相对 Skill 根目录。

    python3 -I -S -B scripts/build.py plan.json --check-size
    python3 -I -S -B scripts/quality.py plan.json audit.json
    python3 -I -S -B scripts/build.py plan.json output
    python3 -I -S -B scripts/inspect_world.py "<完整路径.mcworld>"
    python3 -I -S -B scripts/quality.py plan.json final.json --world "<完整路径.mcworld>"

quality.py 分析最终合并方块。未达点可按楼层和分区排查，先核对起落点、头顶净空、隔墙和路线范围。passage 的 examples 给出前几个阻挡或缺地板位置。structure 统计六面连通与部分附件支撑。可用 [support.py](sightlines.md) 单独诊断。严格条件未通过时，quality.py 在生成诊断报告后返回失败，build.py 在写存档前终止。坐标无效、无法编译、无法回读等输入错误可能在写报告前终止。

| 字段 | 读法 |
| --- | --- |
| status | review 表示存在待查项，partial 表示部分检查未配置，checked 表示配置的各类检查通过。 |
| warnings、untested | 查看需复查的类别和未配置项。单独检查缺失视角与遮挡范围。 |
| strict、strict_spawn | 验收级别与出生点站立检查结果。 |
| traversability | 根级检查点的去重总数 tested、可达数 reached 和未达坐标 missed。 |
| checks、failed | 各项结果和失败编号。路线另列移动方式 movement 和未达目标 missed。 |
| evidence、survey、assumptions | 查看构件证据分布、材质和树形复核数量及推断备注数量。详情回到项目的测量报告。 |
| leaf_blocks、unlisted_blocks | 树叶短名的数量与未收录方块清单。最终使用的具体短名和数量见构建报告 materials。 |
| special_blocks | 标记本次出现的技术、教育和旧版条目，核对是否符合用途。 |
| archive、world_matches_plan | 构建报告 game_version 和 network_version 给出目标版本与协议号。构建时回读 level.dat 校验版本。quality.archive 记录校验批次数和是否自动解码。单独执行 --world 后，world_matches_plan 表示选区内主层方块坐标、名称和状态与方案相符。 |

构建时分批检查写入结果，最多 100 万方块时同时解码核对。较大项目使用 --world 时需额外内存，并受[存档读取限制](calibration.md)约束。报告只覆盖配置过的检查。交付时区分实测、视觉推断、自动检查和实际游戏验证，说明仍需确认的区域。各项通过不能换算成整图还原百分比。
