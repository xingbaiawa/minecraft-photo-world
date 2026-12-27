# 资料检索

1. 按目标、构件、比例和版本检索公开图纸、分层图或建造教程。仅用通用词，不发送用户图片、文件名、坐标或身份信息。禁网时用本地资料并说明缺口。
2. 核对实际可见的尺寸、连接和材料，记录链接、采用理由与不确定项。按图任务以原图为准，外部资料不计入 views 或验收证据。
3. 按场地换算尺度，用 registry.py --show 核对基岩版状态。复杂部件先试搭再复用。

可选 GrabCraft 文字查询，返回 XYZ 尺寸与材料。--output 指定新文件。

    python3 -I -S -B scripts/blueprints.py --search "$keyword"
    python3 -I -S -B scripts/blueprints.py --model "$id"
