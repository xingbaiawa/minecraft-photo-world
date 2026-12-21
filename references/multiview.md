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

## 计算和绑定

    python3 -I -S -B scripts/fuse.py planes.json points.json

同组只保留一个有效测量。排除平面外、近地平线和误差过大的观测。按独立视角寻找严格多数的一致点集，按敏感度加权合并。查看 observations、support、spread 和 status。consensus 可直接使用，single 仅有一组观测，conflict 表示无唯一多数，unusable 表示无可靠观测。缺失或冲突优先重新量点，保持旧版已核对的几何不变。不要以放宽阈值消除冲突。

模板中的 pos、from、to、center 可用地标和整数偏移，如 {"pos":{"anchor":"a","offset":[0,1,0]},"block":"stone"}。使用模板时输出新的数值方案，保留模板供后续修订。以新的输出文件名运行：

    python3 -I -S -B scripts/fuse.py planes.json points-v2.json --template template.json --plan plan.json

示例的 a 为 [0,64,4]，b 为 [-8,67,4]。单视角点经独立核对后可在 planes.json 顶层 accept_single 数组列明编号。冲突点不会自动写入方案。未解决的地标会阻止模板展开，同时保留测量结果。
