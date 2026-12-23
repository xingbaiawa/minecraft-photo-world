# 多视角地标

## 适用范围

对已知平面上的门窗、墙角、檐线等特征做透视校正和跨图核对。由视觉模型定位角点，脚本计算方块坐标。每个平面需要对应的矩形、跨度、世界原点和两条轴。相邻立面共用同一个物理转角。未知尺度保留为推测，不用拟合值代替独立实测。

## 输入

planes.json 示例，坐标以图片左上角为像素原点。两张图观测同一面墙。

    {
      "tolerance": 1.25,
      "planes": [
        {"id":"p1","group":"v1","origin":[-10,70,4],"axes":["+x","-y"],
         "span":[20,12],"corners":[[0,0],[400,0],[400,240],[0,240]],
         "pixel_error":1,"points":{"a":[200,120],"b":[40,60]}},
        {"id":"p2","group":"v2","origin":[-10,70,4],"axes":["+x","-y"],
         "span":[20,12],"corners":[[0,0],[400,0],[300,240],[100,240]],
         "pixel_error":1,"points":{"a":[200,160],"b":[72,96]}}
      ]
    }

- id 为唯一平面编号。group 为独立拍摄视角编号，同一张图的不同裁切、不同平面及近重复截图共用编号。省略时使用 id。相同四角布局的平移和等比缩放会被合并。同一建筑的不同立面使用各自的坐标轴。
- origin 为第一个角的方块坐标。axes 表示从角 1 到角 2、从角 1 到角 4 的世界方向。span 为两边的坐标差。corners 顺序为原点、沿第一轴、对角、沿第二轴。points 键为跨图一致的物理地标编号，遮挡处不填。偏离平面的物体需另建平面。
- pixel_error 是像素标记的不确定范围，默认 2。sensitivity 估计目标点与单个控制角扰动造成的位移，不包括原点、方向和尺度误差。tolerance 是允许的世界坐标误差，默认 1.25 格。

## 非共面地标

在同一模型坐标系下标出同一物理角点，选择有明显视差的机位。把下列 cameras 放在 planes 同级，二者可单独使用。相机可内嵌，也可引用相对输入文件的路径。仅用 fit.status 为 passed 的相机或经独立核对后标记 calibrated 的手动相机。

    {"tolerance":1.25,"tolerance_px":2,"cameras":[
      {"id":"west","camera":"west.json","points":{"tip":[448,192]}},
      {"id":"east","camera":"east.json","points":{"tip":[375,213]}},
      {"id":"gate","camera":"gate.json","check":true,"points":{"tip":[610,184]}}
    ]}

每个点至少两台独立机位参与定位。裁剪图、缩放图和同源视角使用同一 group，每个地标在同组或同一相机位置只能标一次。单点最多 32 个视角。已按平面求过的点若要比较，两种方法应另取编号。

脚本用射线对筛出重投影误差在 tolerance_px 内的严格多数，再最小化交点到这些射线的距离平方和。outliers 列出异常视角，errors_px 记录各图偏差，sensitivity 是逐一扰动单个像素坐标所致的最大位移，单位为格。超过 tolerance、视差不足、解有歧义或点落在相机后方时复查原图。check 机位只验算，偏差过大阻止绑定。checks 为空时没有独立验证。重投影误差小也可能存在共同尺度错误。

## 计算和绑定

    python3 -I -S -B scripts/fuse.py planes.json points.json

同组只保留一个有效测量。排除平面外、近地平线和误差过大的观测。按独立视角寻找严格多数的一致点集，按敏感度加权合并。查看 observations、support、spread 和 status。consensus 可直接使用，single 仅有一组观测，conflict 表示无唯一多数，unusable 表示无可靠观测。缺失或冲突优先重新量点，保持旧版已核对的几何不变。不要以放宽阈值消除冲突。

模板中的 pos、from、to、center、origin 可用地标和整数偏移，如 {"pos":{"anchor":"a","offset":[0,1,0]},"block":"stone"}。使用模板时输出新的数值方案，保留模板供后续修订。以新的输出文件名运行：

    python3 -I -S -B scripts/fuse.py planes.json points-v2.json --template template.json --plan plan.json

示例的 a 为 [0,64,4]，b 为 [-8,67,4]。单视角点经独立核对后可在 planes.json 顶层 accept_single 数组列明编号。冲突点不会自动写入方案。未解决的地标会阻止模板展开，同时保留测量结果。

## 补图时逐构件修订

在 survey.json 顶层添加 components，保留原有 surfaces、groups 和历次有效观测。按部位与具体属性命名，同一属性使用相同计量口径和字符串写法。一条记录只表达一个可以核对的判断。

    {
      "groups":{"crop":"front"},
      "components":{
        "west.bays":{"observations":[
          {"view":"front","value":"3","note":"两根中柱和两根端柱"},
          {"view":"crop","value":"3","note":"可见三个窗洞"},
          {"view":"side","visible":false,"note":"被转角遮住"}]},
        "west.rear":{"assume":"延续三开间","observations":[]}
      }
    }

每个可见观测写 view、value、note。遮挡处写 visible 为 false，不参与判断。无有效视角时填写 assume 并在 inference_notes 交代依据。同组裁剪只计一次。single 表示只有一个独立视角，confirmed 表示至少两个独立视角给出同值，inferred 表示推断，conflict 表示出现不同值。冲突时先查视角归组、遮挡、单位和时间差异。

    python3 -I -S -B scripts/survey.py survey-v2.json materials-v2.json --previous materials-v1.json --template template-v2.json --plan plan-v2.json

--previous 读取上次测量报告。检查 component_changes。replace_inference 表示新图覆盖旧推断，recheck 表示取值改变，evidence_changed 表示证据变化，missing 表示旧记录缺失。对冲突保留上一版可用构件，再独立量测。材质候选和地标仍按各自的测量报告复查。

在模板的 group 或图元写 "evidence":"west.bays","observed_value":"3"。绑定时冲突、缺项或旧值不符会中止，已有报告保留。省略 observed_value 时首次绑定写入当前值。保留它用于下次核对。脚本只核对记录，不会从文字推导实际尺寸。模型需同步更新 bays 等对应参数，再从原模板重新绑定，检查相关门窗、室内、转角和相邻区。对已确认的部位设置[保护范围](sightlines.md)和[关键方块检查](quality.md)。
