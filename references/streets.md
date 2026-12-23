# 路口、信号灯和街道设施

先从参考图定位道路边界、交通方向、过街路线和公交上下客侧。按灯片、悬臂连接点、路缘和站牌相对位置判定照片中的正反面。严格还原时只放图中有依据的设施，创意拓展时才按场景补充。以下均是可调的方块模型，尺寸为格数。

## 定位

按[道路](features.md)先铺地面，再做标线、立杆、雨棚和绿化。front 是正面朝向，north、south、west、east 分别为 −Z、+Z、−X、+X。站在正面看时，向右依次是 +X、−X、−Z、+Z。pos 用组内坐标，支持 site_point 和分组偏移。灯杆和站亭的 pos 是地面之上的第一格，crosswalk 的 pos 在路面层。先把脚下的支撑铺好。

下面的 parts 在一条路和两侧人行道上生成一个示例。路面为 Y=0，来车在北方朝南开，站亭位于东侧。标线前方 stop 的范围按实际车道选择。

    [
      {"from":[-12,0,-18],"to":[12,0,14],"block":"smooth_stone"},
      {"from":[-6,0,-18],"to":[6,0,14],"block":"gray_concrete"},
      {"type":"crosswalk","pos":[-6,0,1],"front":"north","width":13,"length":4,"stop":[7,12]},
      {"type":"traffic_light","pos":[7,1,5],"front":"north","layout":"horizontal",
       "arm":-4,"compact":true,"clearance":6,"active":"red"},
      {"type":"traffic_light","pos":[8,1,0],"front":"west","layout":"pedestrian",
       "compact":true,"clearance":3,"active":"green"},
      {"type":"street_lamp","pos":[-7,1,-6],"front":"east","height":8,"reach":3},
      {"type":"bus_stop","pos":[11,1,-3],"front":"west","width":9,"depth":4,"height":5}
    ]

## 信号灯

- traffic_light 的 front 朝向来车或对面行人。layout 取 vertical（默认，从上到下红黄绿）、horizontal（从左到右红黄绿，可设 reverse 为 true 对调两端）、pedestrian（上红下绿）。对照当地实物及图中左右关系，不凭画面位置假定行驶方向。辨认行人图案、转向箭头与倒计时，足够大的灯面可用 pattern 单独绘制。
- active 为 red、yellow、green、off 或 unknown。行人灯无黄灯。已知亮灯时，着色玻璃后放一个光源，其他灯片用深色玻璃。off 全部熄灭。默认 unknown 用三色或双色实体示意，不推断亮灯相位。多张图时间不同，同一灯组只取一个时刻。创作普通直行路口时检查交叉车流和过街方向是否冲突。
- arm 从杆轴量至灯箱中心，向右为正，向左为负，0 为直立式，悬臂与杆身要错开灯箱。clearance 为从杆脚到灯箱下沿的空格数。杆脚高于路面时另算实际净高。先按车道中线对齐，再检查底座、行人灯和遮光板是否侵入通道。
- 标准款灯箱四周有边框，竖式正面 3×5 格、横式 5×3 格、行人款 3×4 格。compact 为 true 时减至 1×4、3×2、1×3，另在两侧各占一格放竖直活板门。灯片和遮光板向正面伸一格，背板向后占一格。模型过大时改为更小的色块示意，不能为套用图元而放大路口。
- base、pole、beam、frame、visor 和 light 分别替换底座、杆、横臂、灯箱、遮光板和亮灯光源。默认红灯用菌光体，黄绿灯用赭黄和青翠蛙明灯。染色玻璃只近似灯片外观，周围环境没有彩色照明。模型固定在选定时刻，没有配时电路。红石灯依赖供电，要求可切换时需单独设计、验证供电和时序。

## 地面和站亭

- crosswalk 的 pos 为从来车侧看到的近端左角。width 为横跨路面的总宽度，length 是每道白条沿行车方向的长度。stripe 材质默认白色混凝土，stripe_width 与 gap 默认各一格。仅覆盖条纹，事先清掉交叉的虚线。stop 是从左起、以 0 开始计的两端列号，setback 是从近端至停止线的距离，默认 2。对向车道的停止线另绘。
- street_lamp 朝车道挑出，height 从基座到灯臂顶共占的格数，reach 是挑出长度。支持 base、pole、beam、light。先做单盏，按行道树和路口分段重复。灯光检查选在两盏中点与背阴处，灯柱不要落在出入口。
- bus_stop 的 pos 取面向站亭时背墙左下角，front 朝上车侧。width、depth、height 包含两端和顶板。pole、glass、cover、trim、light、seat、panel 控制柱、背墙、顶棚、檐带、顶灯、座面和信息板。信息板是空白底板。定制座椅需按朝向给楼梯状态。顶棚下留站立位和通道。图中有港湾时先建立路缘退让和铺装，再安放站亭。
- 护栏应在斑马线和站台入口断开。用半砖或楼梯处理坡道接缝，路面箭头由逐行条块组合。消防栓可用短墙柱加侧向接口，配电箱沿建筑后退线布置，雨水口在路缘处用与地面齐平的铜格栅表示。工业区的防撞柱靠近装卸口两侧，保留车辆转弯空间。避免所有街角机械重复同一套物件。

## 复核

以下 quality 片段对应上面的例子。路口需要同时查车道净高、过街路线、候车站位和亮灯可见性。用 [landmarks](quality.md) 核查灯片，灯源另设独立地标。行人眼点和车辆眼点都用绝对世界坐标。种树后再次复查。

    {
      "strict":true,
      "passages":[
        {"id":"walk","from":[-9,1,1],"to":[9,2,4]},
        {"id":"road","from":[-6,1,-12],"to":[6,5,12]},
        {"id":"boarding","from":[8,1,-11],"to":[9,2,-3]}],
      "lights":[{"id":"platform","pos":[9,2,-7],"minimum":9}],
      "landmarks":[
        {"id":"lens","pos":[2,7,4],"expect":["red_stained_glass"],
         "visible_from":[[3.5,2.6,-13.5],[3.5,2.6,-2.5]]},
        {"id":"source","pos":[2,7,5],"expect":["shroomlight"]},
        {"id":"walk-light","pos":[7,4,0],"expect":["lime_stained_glass"],
         "visible_from":[[-7.5,2.6,2.5]]}]
    }

## 参考资料

- [Minecraft 红石灯](https://www.minecraft.net/en-us/article/block-week-redstone-lamp)和[海晶灯](https://www.minecraft.net/en-us/article/block-week-sea-lantern)的供电与亮度说明。
- [信号灯排列与地区差异](https://en.wikipedia.org/wiki/Traffic_light)。
- 《全球街道设计指南》的[过街路线与标线](https://globaldesigningcities.org/publication/global-street-design-guide/designing-streets-people/designing-for-pedestrians/pedestrian-crossings/)及[公交站型](https://globaldesigningcities.org/publication/global-street-design-guide/designing-streets-people/designing-transit-riders/transit-stops/stop-types/)。以上示例格数用于游戏建模。
