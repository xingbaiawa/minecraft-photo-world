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

## 按构件选材

运行 scripts/registry.py 查看用途列表，--role 选择用途，位置参数按英文短名片段筛选。--show 输出精确名称的 states 值域和 default 建造默认值。用途与色样是辅助信息，查不到合适形状时去掉用途条件，按短名或 --all 搜索。

    python3 -I -S -B scripts/registry.py --role 屋面 tuff
    python3 -I -S -B scripts/registry.py --role 栏杆 copper
    python3 -I -S -B scripts/registry.py --show oak_shelf
    python3 -I -S -B scripts/registry.py --all

- 先核对大面的砖缝、板宽、石材颗粒，再拆出基座、压顶、窗套和转角。相同材质优先选同系列的整块、墙、楼梯和半砖。对照近景确认拼缝、残损和局部苔藓。
- 设备区核对管径、支撑、空隙与挂点。窄吊索可查 chain，通透护栏查 bars，带孔的满格板查 grate，悬挂灯查 lantern。氧化阶段看受光处斑驳与色带。需要保持配色时选有对应形态的涂蜡铜，并将涂蜡记为设计选择。
- 按房间功能辨认架子、工作台、桶、柜体与灯具，检查开口方向和使用空间。外观推断和可见证据分开记录。复查报告中占比最高的建材，若不同轮廓被同一整块覆盖，回看局部并拆分构件。
- 默认检索排除标有 usage 的技术、教育和旧版条目。--all 和 --show 可查完整目录。特殊方块可能依赖游戏设置或版本迁移，仅在确有对应需求时使用。空气由几何方案擦除。
- 版本资料来自 [Mojang 公开清单](https://github.com/Mojang/bedrock-samples/blob/v1.21.130.3/metadata/vanilladata_modules/mojang-blocks.json) 与 [BedrockData 存档状态](https://github.com/pmmp/BedrockData/blob/e9097a1f87cea40354ad59fad43e28fc097d800f/canonical_block_states.nbt)（CC0）。[PrismarineJS minecraft-data](https://github.com/PrismarineJS/minecraft-data/tree/master/data/bedrock/1.21.130)（MIT）提供版本、初始状态与光照参考。共覆盖公开清单 1,307 个名称以及 14 个额外条目，合计 15,845 种状态组合，含空气。用途标签、预览色及部分建造默认值由本工具设置。

## 形状与系列

    python3 -I -S -B scripts/registry.py --family oak_planks --shape stairs --facing north
    python3 -I -S -B scripts/registry.py --family copper --shape slab --stage oxidized --waxed

已确定的特征可在单个表面内与 observations 同级写入 "match":{"shape":"stairs","family":"oak_planks","facing":"north"}。支持 role、shape、family、facing、stage、waxed。仅填写可确认项。形状和系列依照基岩版名称归类，other 表示未分类。铜系列可分 fresh、exposed、weathered、oxidized 四个阶段。打蜡状态难以从静态图片判断，缺少证据时保留两种候选。朝向按明确的状态映射筛选，楼梯方向为上升方向，仍需在观测中补全上下颠倒等可见状态。

报告列出至多 32 个候选和 candidate_count。feature_mismatch 记录被特征排除的观测，需检查构件是否分错或视角是否镜像。结果为空时复核筛选条件。候选不能代替各图独立观测。颜色、阴影和同源视角仍按下节判断。

## 核对受光和阴影

先找檐口、梁柱或山体等遮挡物，沿同一面追踪穿过明暗交界的纹理和接缝。比较同朝向、同材质的重复构件。方块顶面、侧面和底面受光不同，原木端面、草方块侧面等本身也有不同纹理。换视角后阴影可能仍固定在原处。

- 明暗边界跨过多格和不同材质，且砖纹连续时，把两侧观测放入同一别名。保留各自初判的 block，在 note 写明对应位置。转角遮蔽、檐下暗带和高光不单独铺色。
- 深色线条沿格缝收口，在受光处仍有独立纹理、接缝或进深时，单列别名。用侧视图核对真实凹槽、格栅和挑檐。玻璃反光、发光块、水面和透光树叶单独看结构。
- 每条相关观测填写 light。lit 表示受光清楚，shade 表示背光，shadow 表示投影，occlusion 表示墙角或缝隙遮蔽，glare 表示强反光，unknown 表示无法区分。后三类仅留作复核。背光和投影需要能区分方块的纹理、图案、透光或流动特征，最高按 medium 计票。与受光面名称相异的暗部候选不计票。旧标注省略 light 时沿用原规则。

有可靠色样时可从同图、同朝向、同一片光照下取区域中位色。rgb 按红绿蓝三通道填写 0 到 255 的整数。给暗部记录 controls，每对按受光、背光顺序取同材质的两个位置。至少两对互不重复的参照，避开待判断部位、边缘、光源和强反射。原图与未经调色的裁剪共用 group。不同曝光的图片各自校验。无法准确取色时省略色样。

    {"observations":[
      {"view":"front","at":"立柱中段","block":"white_concrete","light":"lit",
       "rgb":[220,220,216],"confidence":"high","cues":["joint","texture"],
       "note":"整格拼缝，表面细密均匀。"},
      {"view":"front","at":"同柱檐下","block":"light_gray_concrete","light":"shadow",
       "rgb":[132,132,135],"confidence":"medium","cues":["joint","color"],
       "controls":[[[200,180,160],[120,108,100]],[[160,140,128],[96,84,80]]],
       "note":"拼缝穿过檐影，邻近窗框和横梁各取一对色样。"}
    ]}

脚本按各通道的明暗比中位数估算 corrected，只和同一别名、同组受光样本比较。上例得到 [220,220,216]。light_check.status 为 match 表示色差符合光照变化，不增加票数。different 表示校正后仍明显不同，可靠观测会触发冲突，检查是否要拆分材质。样本不足、曝光截断、参照不一致或色差不明确时查看 light_review，补充其他视角或注明近似依据。校正色仅用于交叉检查，不能写入调色板或据此生成深浅混合方块。

## 局部取色与候选比较

在 survey.json 顶层用 images 按视角编号登记本地 PNG 路径，路径相对该文件。命令行按 region 的 [左,上,右,下] 像素闭区间取不透明像素的 RGB 通道中位数。同图共用一次解码。支持无交错 8 位 RGB/RGBA，每块至多 4096 像素。JPEG、WebP 或不支持的格式可填 rgb。直接调用时先执行 samples.LoadSamples(data, folder)。取样前按 sRGB 检查，脚本不转换 ICC，不根据色温猜测白平衡。

    {"images":{"front":"front.png"},"surfaces":{"panel":{
      "swatches":{"calcite":{"south":[218,218,213]},"diorite":[188,188,188]},
      "observations":[{"view":"front","face":"south","light":"lit","at":"窗间墙",
      "region":[80,30,87,37],"block":"calcite","alternatives":["diorite"],
      "confidence":"medium","cues":["texture","joint"],"note":"取同一纹理带内部，避开边框。"}]}}}

face 为表面外法线，可选 east、west、north、south、up、down。明暗校正只匹配同拍摄组、相同 face 的受光色样。swatches 可提供同条件下的 sRGB 色卡，按方块名及朝向填写。color 中 lab、chroma 表示原色样，compared_rgb 为实际参与比较的色样。候选按 CIEDE2000 色差排序，delta_l 为观测与候选的 L* 差。preview 为 true 表示只找到方块表近似色。强反光、过暗或截断样本不排名。色差仅用于复核，结合形状、纹理、朝向、交界与其他视角决定是否替换。缺少同条件色卡或光源不明时保留疑点。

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
- cues 可选 shape、joint、texture、pattern、orientation、attachment、transparency、flow、color、lighting。只有颜色或光照、低置信度 low 或缺少方块名称的观测不会自动定案。无法判断时省略 block。未收录的名称或状态会报错。high 表示可区分特征清楚，medium 表示有特征但仍需佐证。这是视觉判断等级。
- 同组只计最强证据一次。组内最强证据打平且结论不同则该组记冲突。独立组中过半且至少两组支持为 consensus，单组 high 可为 single。其余为 uncertain 或 conflict。分别检查 identity 的种类、完整状态 selected、dissent 与 conflicting_groups。单图结果仍可能出错。
- 状态有要求的方块应显式写全。例 oak_stairs@north:top、oak_stairs@east:bottom、smooth_stone_slab@top、oak_log@z、ladder@west、lantern@standing、lantern@hanging、water@source。活板门用 direction、open_bit、upside_down_bit，墙用四个 wall_connection_type_方向 和 wall_post_bit。状态取值按目标基岩版核对。只知道种类时填裸名。脚本按方块表核对显式状态。缺失朝向、半格或开合信息时只对种类投票。例如 barrel@up 仍需结合开合情况填写 {"name":"barrel","states":{"facing_direction":1,"open_bit":false}}。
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
