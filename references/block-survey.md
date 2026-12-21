# 方块识别与估尺

## 看图顺序

当前模型逐图观察，必要时局部放大并回看上下文。脚本只处理模型写下的标注。先把同一部位的近景、侧面和远景放在一起，区分材质身份和放置方式。

| 对象 | 优先核对的证据 |
| --- | --- |
| 完整方块、半砖与楼梯 | 检查侧面厚度、露出的上下面、台阶高边和凹槽。记录上半、下半、正放、倒放与朝向。两块半砖叠放可能只露出一条缝。 |
| 栅栏、墙、铁栏杆 | 比较立柱截面、横杆数量、连接点、端头与拐角。逐格检查墙臂和墙柱。 |
| 玻璃与玻璃板 | 从窗台进深、转角薄边、框线和透光范围判断整格或薄片。检查是否实际为空洞。 |
| 树叶与木材 | 叶簇有孔隙、不规则轮廓与遮挡。原木端面年轮、树皮方向可定轴。另按[树形判断](vegetation.md)检查枝杈与冠层，记录原版树和装饰树。 |
| 水与熔岩 | 对照液面高度、流向、边缘和发光。区分源头、流动面与光影反射。 |
| 梯子、灯笼、活板门 | 检查贴附面、横档、提环、底座、铰链和开启角。未知朝向留空，待坐标确定再补。 |

先按外观用途命名，如窗芯、窗框、檐底。不同朝向或形态可拆成不同别名。不要仅凭颜色把相隔很远的表面合并。材质包会改变砖纹、颜色和透明效果，检查阴影外的同类方块。现实建筑、概念图没有原生方块 ID，按结构和质感挑选近似材料并注明推断。

[方块知识库](blocks.json)按类提供辨认线索和易混项。survey.py 按候选名称把对应提示写进 visual_checks。结合标注逐一复查。预览色不参与投票。

## 项目标注

第一轮写 surfaces，第二轮给可计数平面补 planes。下例可直接作为 survey.json，示范单张正面图的矩形墙体。像素从左上角起算，所有点使用同一张图的像素系。原图和裁剪共用 group，groups 的键为视图编号，值为拍摄组编号。未列出的视图以自身编号为组。

    {
      "groups":{"front":"v1","crop":"v1"},
      "surfaces":{
        "masonry":{"observations":[
          {"view":"front","at":"窗下横带","block":"stone_bricks",
           "cues":["joint","texture"],"confidence":"high",
           "note":"长短错缝，外侧拼接线能连续跟踪。","alternatives":["brick_block"]},
          {"view":"crop","at":"窗框左下角","block":"stone_bricks",
           "cues":["texture"],"confidence":"medium","note":"放大后可见灰色砖纹。"}
        ]},
        "sill":{"observations":[
          {"view":"front","at":"窗台侧边","block":"smooth_stone_slab",
           "cues":["shape","joint"],"confidence":"medium","note":"厚度约半格，未看清上下位置。"}
        ],"assume":{"block":"smooth_stone_slab@bottom","reason":"暂按贴地的下半砖建模。"}}
      },
      "planes":[{
        "id":"front-wall","view":"front","face":"wall",
        "axes":["+x","-y"],"corners":[[0,0],[400,0],[400,240],[0,240]],"pixel_error":1,
        "runs":[
          {"surface":"masonry","axis":"x","from":[40,80],"to":[360,80],
           "unit":"grid","count":16,"note":"两端均取完整格边界，横跨十六格。"},
          {"surface":"masonry","axis":"y","from":[80,20],"to":[80,220],
           "unit":"grid","count":10,"note":"竖向十格，避开门洞。"}
        ],
        "origin":[0,76,0],"points":{"edge":[0,240],"end":[400,240],"middle":[200,120]}
      }]
    }

- observations 每项记录 view、局部位置 at、具体证据 note、线索 cues、confidence 和候选 block。block 可为短名、含 name 和 states 的对象或 null。alternatives 只列备选，不增加票数。别名由文字、数字、下划线、点或短横线组成。
- cues 可选 shape、joint、texture、pattern、orientation、attachment、transparency、flow、color、lighting。只有颜色或光照、低置信度 low、未知或未收录的方块不会自动定案。high 表示可区分特征清楚，medium 表示有特征但仍需佐证。这是视觉判断等级。
- 同组只计最强证据一次。组内最强证据打平且结论不同则该组记冲突。独立组中过半且至少两组支持为 consensus，单组 high 可为 single。其余为 uncertain 或 conflict。分别检查 identity 的种类、完整状态 selected、dissent 与 conflicting_groups。单图结果仍可能出错。
- 状态有要求的方块应显式写全。例 oak_stairs@north:top、oak_stairs@east:bottom、smooth_stone_slab@top、oak_log@z、ladder@west、lantern@standing、lantern@hanging、water@source。活板门用 direction、open_bit、upside_down_bit，墙用四个 wall_connection_type_方向 和 wall_post_bit。状态取值按目标基岩版核对。只知道种类时填裸名。脚本检查常见状态，无法代替完整的游戏注册表。
- 在 review 中逐项复看对应视图。若无更强证据，按用途补 assume.block 与 assume.reason，确有需要才近似。状态需完整。近似保留疑点，新的可靠判断优先于旧近似。补图时保留原始记录，修正错误标注并再次运行。

## 用完整间隔估尺

同一 face 对应同一物理矩形。多图各用独立 id，保持统一的角点顺序与世界轴。corners 顺序是原点、沿第一轴、对角、沿第二轴。测量段只能来自当图同一平面上的表面，优先长边。点位顺序可反向。编号一致的地标可在 points 中标出，附上 origin 供后续融合。

- grid 表示一个完整格距。数相同边缘之间的间隔，N 个相邻中心只有 N−1 个间隔。半砖横向宽度仍是一格。楼梯纹理、砖面小缝、栏杆横档、枝叶和阴影不能直接用来计数。
- slab_height 仅用于已看清半砖轮廓的竖向实体厚度，每段 0.5 格。连续格中心的距离仍按 grid。无法判断材质时，可用 block 为 null 且 joint 或 shape 清晰的独立格网。
- 脚本把四角校正到单位矩形。轴跨度等于间隔数乘每段格数再除以校正后的轴向距离。sensitivity 估计端点和单个控制角的像素误差影响，不涵盖数错格、错面或错认物体。短线、越界、明显离轴和误差过大时该段失效。
- 每组保留敏感度最低的有效段。组内或组间有效估值相差超过 0.75 格时标记冲突，回图检查端点与计数。其余取各组估值的中位数。保留亚格精度到最后。无可测矩形时可以只做材质归并，另按已知尺寸、门窗比例或推断建模。
- 两轴都可用且标注了地标时用 --planes 导出。仅有单组测量时核对其他参照，脚本按观察值传递跨度。外边界的跨度与构建坐标的闭区间不同，沿正轴铺满 20 格应从第 0 格写到第 19 格。

## 独立验算

同一轴上的测量段用 reference 标出实际数格的构件，补一条 check 为 true 的独立段。例 {"surface":"masonry","axis":"x","from":[240,80],"to":[360,80],"count":6,"unit":"grid","reference":"right","check":true,"note":"右侧单独计数六格"}。对应估尺段可用 [40,80] 到 [200,80] 的八格，reference 填 left。两段均独立数格，禁止按推测的总宽反算格数。

验算段不参与跨度拟合。报告中的 verification 只有在有效验算段推得的跨度与拟合值相差不超过 0.75 格时才为 passed。全边计数、同组重叠段、同图换裁切、缺少或复用 reference 均无法提供独立验证。只有拟合值时显示 unchecked。failed 会阻止相关平面直接传入融合。不同视角应为同一实际标尺使用相同 reference。脚本不会识别人为改名的相同证据。

## 绑定和修订

整片建筑或旧方案改尺时，先按[总范围估算](site-scale.md)填写 site。引用实测格数时让 site.references 中的 grid 对应同一物理边的 face 与 axis。复查 site.review，再按投影后的地块尺寸编写模板。

先读报告再编写模板。以下命令用新的文件名运行，按需要省略 --planes。若原有地标按[多视角融合](multiview.md)单独测量，可直接使用原有 planes.json。

    python3 -I -S -B scripts/survey.py survey.json measured.json --planes planes.json
    python3 -I -S -B scripts/fuse.py planes.json points.json

模板中 block 可写 "$masonry"，mix 可写 {"$masonry":9,"stone":1}。嵌套的 group、repeat 和 blocks 均可引用。若种类已经确定、各位置的状态仍缺失，可写 {"name":"$rung","states":{"facing_direction":2}} 逐处补全该类方块的状态。不要在模板 palette 内重复定义所用的 $别名。不会将原图路径或原始观测写入世界。

    {"name":"Wall","parts":[
      {"from":[0,64,0],"to":[19,75,0],"block":"$masonry"},
      {"from":[6,67,-1],"to":[13,67,-1],"block":"$sill"}
    ]}

    python3 -I -S -B scripts/survey.py survey.json bound-report.json --template template.json --plan plan.json

若模板还引用地标，上一步用中间文件 bound.json 作为 --plan 的输出，再运行以下命令。单图地标经核对后按融合规范在 planes.json 的 accept_single 中列明。没有地标引用时直接构建 plan.json。

    python3 -I -S -B scripts/fuse.py planes.json checked-points.json --template bound.json --plan plan.json

重新绑定始终从原始模板开始，避免旧调色板遮住新判断。未使用的未决材质不影响其他部分。若绑定失败，先读已保存的报告并复查被引用的别名。
