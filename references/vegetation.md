# 树木和绿化带

先按可见轮廓选择树形。观察树皮、树干宽度、分枝点、树冠分层和透空处。同一树种在光照和阴影下的差别不作为混种依据。记录树根位置、行道树株距、树冠与檐口的相对高度。看不清单株的林地可按图中范围、空隙和树种比例近似。参考图没有花时保持默认无花。

## 单株与行道树

tree 的 pos 是最下方原木坐标，脚下需有可种植土层。height 可省略，表示主干原木高度，树顶叶片另占约 1 至 2 格。树形参照常见原版轮廓，按坐标和整数 seed 做可复现的变化。保留持久树叶，侧枝按实际方向设置原木轴。

| species | 主干格数 | 判断依据 |
| --- | --- | --- |
| oak | 4–6 | 直干、两层宽冠和两层窄顶，角落不齐 |
| birch | 5–7 | 白色树皮、较高的枝下空间、浅色叶冠 |
| spruce | 6–10 | 单格尖顶，下部有宽窄相间的针叶层 |
| fancy_oak | 7–11 | 高干向外分枝，各枝末端长出相连的叶簇 |
| dark_oak | 6–8 | 2×2 粗干、偏移的宽厚树冠。pos 取树干最小 X、Z 角，四格地面需同高 |

模板可给 tree 传入 trunk 和 leaves，如 `{"type":"tree","pos":[4,65,8],"trunk":"$bark","leaves":"$crown"}`。绑定后按原木或树叶名称推断树种。大橡树需另写 `"species":"fancy_oak"`。指定的种类和材料需匹配。行道树用 repeat 控制间距。固定坐标若与已有建筑冲突或缺少土层，会报出位置，按图调整树根、树高或树种。

## 林地与绿化带

grove 和 greenbelt 的 from、to 给出含两端的可种植**地面**范围。平地两端 Y 相同，坡地用最低与最高地面 Y，每列从上往下检查首个非空气方块，跳过铺装、水面和不适合种植的列。树冠可能超出根部范围。土层常用 grass_block 或 dirt。

- grove 的 species 可用单个树种或对象中的正整数权重，默认橡树、白桦、大橡树按 6、2、1 混合。spacing 是最小水平株距，范围 3–24，默认 5。density 控制候选密度，范围 0–1，默认 0.72。自动保留疏密变化，遇障碍跳过整株，查看构建报告 vegetation 中的实际数量。重要单株单独用 tree。
- greenbelt 的 style 可选 trimmed 等高修剪、layered 前低后高、natural 成片错落。默认 layered。height 为最高 1–3 格。front 朝向人行道，north、south、west、east 依次为 −Z、+Z、−X、+X。默认沿长边布局，横向朝南、纵向朝东。block 与 accent 可引用树叶别名，分别用于主体和局部配色。非修剪式可用 flowers 列出 poppy、dandelion、oxeye_daisy、cornflower、allium、azure_bluet 的子集，花丛按段点缀。
- 先完成地形、硬质铺装和建筑，再依次放置指定单株、自动林地、灌木和花。出生点和检查点附近的竖直空间自动保留。对整条通道、路口视线、门窗前方，使用 plant_clearance 的 from、to 标记需留空的实际三维范围。对人行道至少保留两格净高，高处允许树冠伸入。复核重要开口和路径。

以下独立方案可直接用于预览。通道沿 Z 轴贯穿两条种植带。

    {
      "name":"木径",
      "spawn":[15,65,0],
      "checkpoints":[[15,65,25]],
      "parts":[
        {"from":[0,64,0],"to":[30,64,25],"block":"grass_block"},
        {"from":[14,64,0],"to":[16,64,25],"block":"smooth_stone"},
        {"type":"plant_clearance","from":[14,65,0],"to":[16,68,25]},
        {"type":"repeat","count":4,"step":[8,0,0],"part":{"type":"tree","species":"birch","pos":[3,65,5],"seed":9}},
        {"type":"greenbelt","from":[1,64,8],"to":[29,64,10],"front":"south","style":"layered","flowers":["poppy","oxeye_daisy"],"seed":12},
        {"type":"grove","from":[3,64,15],"to":[27,64,22],"spacing":5,"species":{"oak":4,"spruce":1},"seed":18}
      ]
    }
