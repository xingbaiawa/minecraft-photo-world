# 从轮廓到构件

## 不规则轮廓与地表

    {"type":"footprint","levels":[0,1],"rings":[[[0,0],[14,0],[14,6],[9,11],[0,11]],[[3,3],[6,3],[6,6],[3,6]]],"surface":"stone_bricks"}
    {"type":"profile_wall","origin":[0,2,0],"step":[1,0],"heights":[5,6,6,6,4,3,1,0,1],"wall":"brick_block","trim":"brick_slab","openings":[[[1,0],[2,2]]]}
    {"type":"basin","center":[28,0,16],"radii":[9,7],"depth":4,"roughness":0.18,"seed":4,"bank":"gravel","rock":"tuff","water_y":-1}

footprint 按 XZ 格边给外环和内环，格心按奇偶规则填充，支持斜边、凹形和天井。levels 是含两端的绝对 Y。profile_wall 从起点逐列沿水平单位步长建造，0 高留空，trim 加在柱顶，openings 使用相对列号和高度的闭区间。basin 在已有实心地层上开挖，center 的 Y 为原地表，两轴半径 2 至 256，depth 为中心深度。roughness 取 0 至 0.35。省略 water_y 生成干坑。贴近岸线时另查水源围合、底层支撑和交通。上述图元的材质字段均可用项目别名。

先按图量取外边界和轴线，再选图元。以下构件都可以放进 group 与 repeat，坐标使用组内整数，嵌套时累加偏移。材质可用短名、带状态对象或通过 survey.py 绑定的 $别名。需要局部不规则变化时，在构件后放单独的 box、line、arch 或擦除块。按实际图像选择构件，避免强行对齐彼此不同的立面。

车辆、设备及其他复杂物件可按[原版建造资料查询](model-research.md)寻找相近尺度的搭法。先核对实际占地、分段和朝向，再使用基础图元组合。

## 六次对照

每一层都在与原图相同的裁切和宽高比下核对。先标最明显的误差和一个预留检查位置，再修改。近景和远景分别核对。

1. 对照总平面、天际线和负空间。先核对镜像、地平线、近远尺度、总宽深、楼层数、栋距和庭院宽度。整片偏差优先复查相机与尺度。
2. 对照体块。逐一核对主楼、侧翼、塔楼、错层、退台、连廊和洞口，检查转角两侧是否共用一条边。保留图中可见的非对称部分。
3. 对照立面。数开间、分层、柱网和窗洞。分别量柱宽、窗台高、窗框厚度、入口退深和转角余量。确认窗后楼板不会切过玻璃。
4. 对照屋面与细部。检查坡面方向、檐线、挑出量、脊线端点、设备和栏杆的相对高度。侧看窗框、雨棚和檐下的层次，区分阴影与凹槽。
5. 对照材质与环境。对同一材质在明暗面各抽查一处，复核实际方块名和状态。补地形、道路、挡墙、绿化与有证据的破损，保留视线和开口。
6. 对照室内与使用路线。先看图中能看到的内部，再设计被遮挡部分。用逐层切片、楼梯侧视、入口平视和[通行检查](quality.md)复核，最后重看完整外观。

## 立面图案

用 pattern 绘制墙上的箭头、字形、镶边或重复纹样。front 是墙面朝外的方向。站在墙外正对图案，取左上角为 origin，rows 逐行向下排列，每行按阅读顺序从左到右填写。每行字符数相同。下例在面向南的墙上绘制向右的箭头。

    {"type":"pattern","front":"south","origin":[12,70,5],
     "rows":["  # ","####","  # "],"legend":{"#":"white_concrete"}}

朝北、南、东、西时，列方向分别为 +X、−X、+Z、−Z。legend 将单个字符映射到方块、状态对象或项目材质别名。未定义的空格保留原墙面，擦除时显式映射到 air。完成后从实际来路复核文字、方向及前景遮挡。

## 立面和屋面

下面两个图元对应跨度 18 格、进深 10 格的两层建筑前墙与屋面。其余三面、楼板与室内另建，前墙顶为 74，檐底从 75 开始。

    {"type":"facade","from":[0,65,0],"to":[18,74,0],"front":"north",
     "bays":3,"floors":2,"doors":[1],"recess":1,"sill":1,"head":1,
     "wall":"white_concrete","frame":"stone_bricks","glass":"glass",
     "mullion":"oak_planks","trim":"polished_andesite"}

    {"type":"ridge_roof","from":[0,75,0],"to":[18,80,10],"ridge_axis":"x",
     "overhang":1,"cover":"deepslate_tiles","ridge":"polished_deepslate","gable":"white_concrete"}

- facade 的 from 到 to 包含端柱，Y 和横向坐标递增。north 朝 −Z，south 朝 +Z，横向为 X。west 朝 −X，east 朝 +X，横向为 Z。沿整面均摊格数误差。每个开间的柱心距至少 3 格，每层至少 4 格。开间数或层高变化时分段建模。
- doors 是首层敞开入口的开间编号，从小坐标一侧的 0 开始。会清出窗间墙的整段宽度并向外多挑一格雨棚。窄门洞、门扇和门厅另建。sill、head 为窗下与窗上保留的行数，各默认 1。recess 为框架相对窗面向外凸出的格数，范围 0–2，默认 1。trim 设置收边，mullion 在净宽至少 3 格的窗中加竖梃。检查后续墙面是否封回门洞。
- ridge_roof 按墙体 XZ 外边界生成双坡屋顶。overhang 四周同时出挑 0–6 格，默认 1。from 的 Y 是最外檐，to 的 Y 是坡面最高点，ridge 再向上加一格，偶数宽屋顶用双脊格。gable 可选，填两端山墙。坡面用完整方块补齐相邻行，室内保持中空。图上有半砖、倒楼梯和特殊檐口时另行逐排铺设并核对方向。
- 需要斜向、曲面或不同节奏时，先画少量关键断面再连接。避免整段平均分布抹掉局部特征。

对少数不重复的开间，给 facade 加 panels。floor 与 bay 从 0 开始，按坐标递增编号，同一开间只配置一次。

    {"panels":[
      {"floor":0,"bay":0,"mode":"solid","wall":"stone_bricks"},
      {"floor":0,"bay":1,"mode":"entry","canopy":"oak_planks","depth":3},
      {"floor":1,"bay":0,"mode":"vent","infill":"iron_bars","sill":2},
      {"floor":1,"bay":2,"mode":"window","inset":1,"glass":"gray_stained_glass"}
    ]}

mode 覆盖默认门窗设置。solid 封闭，entry 留门洞，vent 使用 infill，window 允许替换 glass 和 mullion。inset 为开口左右各自缩进的格数，sill、head 控制上下边。wall 和 trim 可单独指定，canopy 沿朝外方向挑出 depth 格，范围 1–8。用侧视图确认外挑和门头净空。

## 根据风格挑选细节

| 可见特征 | 优先检查与制作 |
| --- | --- |
| 现代建筑或教学楼 | 幕墙分格、柱网、水平挑板、转角玻璃与楼梯间竖窗。大厅和普通房间分别量层高。 |
| 欧式砖石建筑 | 基座、窗套、券拱、腰线、女儿墙、老虎窗的层次。对称只延伸到图中支持的边界。 |
| 中式木构 | 先定台基柱网、廊宽和檐口，再按各段坡度做重檐、翘角与脊饰。屋角单独做断面。 |
| 工业、港区或防御设施 | 看跨度、大门、外露梁架、栈桥、护栏、管线与装卸高度。核对车行和人行净高。 |
| 废墟、雪景或特殊地貌 | 先恢复主体和受力位置，再沿可见断边做缺口、堆积和积雪。同一裂缝跨视角连续。 |

## 地形、道路与种植

先做大地形，再做整平、基础、道路、建筑与植被。下面的地形和道路可作为同一方案中连续的两个 parts。

    {"type":"terrain","origin":[0,59,0],"step":12,
     "heights":[[64,64,64],[65,62,64],[66,65,64]],
     "relief":1,"seed":15,"cliff":2,"water_y":63,"water":"water@source",
     "surface":"grass_block","bank":"sandstone","rock":"stone"}

    {"type":"road","points":[[4,5],[15,5],[20,9]],"y":64,"width":4,
     "surface":"gray_concrete","curb":"polished_andesite","stripe":"white_concrete",
     "shoulder":1,"grade":{"bottom":60,"top":67,"fill":"stone"}}

- terrain 的 origin 为最小 X、填充底 Y、最小 Z。heights 每行沿 +X，行序沿 +Z，值为组内表面 Y。至少 2×2 个采样点，间距 step，包含末端。双线性插值在采样点保留原高度。relief 控制格网内部确定性扰动，默认 0，分片共享边界高度。建筑基础和活动面优先使用精确高程。单片最多 25 万列，底层应低于全部扰动后的表面。
- 与四邻最大高差达到 cliff 时露出 rock，默认阈值 2 格。指定 water_y 后，低处填至水位，岸边到水面上 1 格使用 bank。用四周高程或挡墙围住水域，另核对水边坡度和游戏里的流动。
- road 的 points 是依次连接的 [x,z] 中心线，width 是车道总宽，偶数宽中心向 +X、+Z 各偏半格。shoulder 为每侧铺边宽度，默认 1。拐角取路段并集，stripe 可选，沿累计里程画虚线。斜向路按格心采样，检查转弯处的宽度和接缝。
- 默认只铺 y 所在一层。可选 grade 在道路及路缘下方从 bottom 填至 y−1，上方清至 top，包含端点。先检查挖填范围再放建筑。坡道分段设置标高并用真实楼梯接通。不要让道路覆盖后建基础。
- 水岸与断崖留出缓冲带。grove.max_slope 限制根部四邻高差。用 plant_clearance 留出门厅、观景线、路口和标志，详见[树木与绿化](vegetation.md)。

涉及路口、公交站或道路照明时，按[街道设施](streets.md)使用 traffic_light、crosswalk、street_lamp 和 bus_stop。先留车行与人行净空，铺完路面再画标线。
