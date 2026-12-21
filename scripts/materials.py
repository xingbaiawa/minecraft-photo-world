"""Bedrock states for common construction details and approximate preview swatches."""

FLOWERS = {"poppy":"d74d39", "dandelion":"f3c533", "oxeye_daisy":"eee9d6",
           "cornflower":"597adc", "allium":"c289dd", "azure_bluet":"dce8d1"}


SWATCHES={
    "lime_terracotta":"687634","green_terracotta":"4c522a","cut_sandstone":"dfd3a5",
    "cherry_leaves":"ecaabe","oak_leaves":"62863b","cracked_stone_bricks":"74736f",
    "quartz_block":"eeeae3","dried_kelp_block":"354529","netherite_block":"433e43",
    "yellow_wool":"edb41d","coal_block":"24242a",
    "blue_ice":"75a9f5","ice":"9ec8f4","packed_ice":"91c9fc","snow":"f8fcff",
    "smooth_quartz":"ebe8e3","quartz_pillar":"e8e4de","smooth_stone":"a4a5a6",
    "bone_block":"e5e1ce","clay":"a0a9ba","gravel":"887e7a","cyan_terracotta":"565c60",
    "andesite":"888889","polished_diorite":"c4c6c6","iron_bars":"98999a",
    "brick_block":"a66050","white_concrete_powder":"e1e3e3","bamboo_planks":"d5bc55",
    "lapis_block":"244faa","waxed_copper":"c57552","waxed_oxidized_copper":"55a48c",
    "dead_bubble_coral_block":"847b77","polished_deepslate":"47474b",
    "light_gray_carpet":"979796","stone_brick_wall":"82817d","andesite_wall":"888889",
    "ladder":"a47c43","lantern":"de8636","soul_lantern":"43bbc6",
    "water":"416ecd","lava":"f57c21","cobblestone_wall":"737373",
    "oak_fence":"a98957","spruce_fence":"775134","nether_brick_fence":"352028",
    "trapdoor":"987343","iron_trapdoor":"bebebe",
    "light_gray_concrete_powder":"9d9c97","diorite":"bababc"}
for stem,color in {"smooth_stone":"a4a5a6","polished_andesite":"939496","andesite":"888889",
                   "quartz":"e6e2de","smooth_quartz":"ebe8e3","stone_brick":"82817d",
                   "polished_deepslate":"47474b","normal_stone":"838382",
                   "oak":"c29962","spruce":"825333","dark_oak":"503522"}.items():
    for suffix in (["_slab"] if stem=="smooth_stone" else ["_slab","_stairs"]):
        SWATCHES[stem+suffix]=color

# Preview swatches. Color is a rendering aid, never an identification score.
for dye, wool, terracotta in zip(
        "white orange magenta light_blue yellow lime pink gray light_gray cyan purple blue brown green red black".split(),
        "e9ecec f07613 bd44b3 3aafd9 edb41d 70b919 ed8dac 3e4447 8e8e86 158991 792aac 35399d 724728 546d1b a12722 141519".split(),
        "d1b2a1 a15325 95576c 716c89 ba8523 687634 a14e4e 392a23 876b62 565c60 764656 4a3c5b 4d3323 4c522a 8e3c2e 251610".split()):
    for suffix, rgb in (("_wool", wool), ("_terracotta", terracotta),
                        ("_concrete_powder", wool), ("_stained_glass", wool),
                        ("_stained_glass_pane", wool)):
        SWATCHES.setdefault(dye + suffix, rgb)
SWATCHES.update(FLOWERS)
SWATCHES.update({"sand":"dccfa3","red_sand":"bd6621","dark_prismarine":"335b50",
                 "birch_leaves":"74954b","spruce_leaves":"466844",
                 "jungle_leaves":"568532","acacia_leaves":"67933c","dark_oak_leaves":"365c23",
                 "mangrove_leaves":"4c782c","birch_log":"d6d2c7","birch_planks":"d7c185",
                 "dark_oak_log":"413021","cherry_log":"41232a","cherry_planks":"e6b3ad",
                 "acacia_log":"695e52","jungle_log":"554527","mangrove_log":"554638"})

def preset(spec):
    name,_,mode=spec.partition("@")
    name=name.removeprefix("minecraft:")
    if name=="ladder" and mode:
        faces=("north","south","west","east")
        if mode not in faces:
            raise ValueError("Ladder requires @north, @south, @west or @east")
        return {"name":name,"states":{"facing_direction":2+faces.index(mode)}}
    if name in ("lantern","soul_lantern") and mode:
        if mode not in ("hanging","standing"):
            raise ValueError("Lantern requires @hanging or @standing")
        return {"name":name,"states":{"hanging":mode=="hanging"}}
    if name in ("water","lava") and mode:
        if mode!="source":
            raise ValueError("Use @source or explicit liquid_depth")
        return {"name":name,"states":{"liquid_depth":0}}
    if name.endswith("_stairs"):
        face,_,half=(mode or "east").partition(":")
        if face not in ("east","west","south","north") or half not in ("","bottom","top"):
            raise ValueError("Stairs require @east, @west, @north or @south, optional :top")
        return {"name":name,"states":{"weirdo_direction":("east","west","south","north").index(face),
                                      "upside_down_bit":half=="top"}}
    if name.endswith("_slab") and not name.endswith("_double_slab"):
        mode=mode or "bottom"
        if mode not in ("top","bottom"):
            raise ValueError("Slabs require @top or @bottom")
        return {"name":name,"states":{"minecraft:vertical_half":mode}}
    if name.endswith("_leaves") and name in SWATCHES:
        if mode:
            raise ValueError("Leaves have no axis")
        return {"name":name,"states":{"persistent_bit":True,"update_bit":False}}
    if name in ("bone_block","quartz_pillar","smooth_quartz","quartz_block") or name.endswith("_log"):
        if mode not in ("","x","y","z"):
            raise ValueError("Pillar axis must be x/y/z")
        props={"pillar_axis":mode or "y"}
        if name=="bone_block":
            props["deprecated"]=0
        return {"name":name,"states":props}
    if mode:
        raise ValueError("Unknown block shorthand "+spec)
    return {"name":name}

def mixer(weights,seed,resolve):
    if not weights or not all(type(w) is int and w>0 for w in weights.values()):
        raise ValueError("mix needs positive integer weights")
    choices=[resolve(name) for name in weights]
    ends=[]
    total=0
    for weight in weights.values():
        total+=weight
        ends.append(total)
    def choose(pos):
        x,y,z=pos
        n=(x*73856093 ^ y*19349663 ^ z*83492791 ^ seed)&0xffffffff
        n=((n^(n>>16))*0x7feb352d)&0xffffffff
        n=((n^(n>>15))*0x846ca68b)&0xffffffff
        n=(n^(n>>16))%total
        for end,b in zip(ends,choices):
            if n<end:
                return b
    return choose
