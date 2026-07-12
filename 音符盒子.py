import mido
import math
import os
import json
from collections import defaultdict

def generate_pure_redstone_daw(midi_file_path):
    print(f"🔄 启动纯净重构版，正在解析 {midi_file_path} ...")
    try:
        mid = mido.MidiFile(midi_file_path)
    except FileNotFoundError:
        print(f"❌ 找不到文件 {midi_file_path}！")
        return
    
    # ================= 1. 物理时空常数 (传统红石轴·空间拉长无损版) =================
    START_X = 0
    START_Y = -60  
    START_Z = 0
    
    # 💡 传统红石音乐的灵魂：空间上拉长！
    # 基础设为 12 刻一拍，它能完美被 2、3、4 整除，通吃 16分音符、三连音、各种复杂切分，物理格点绝不乱拍！
    RS_TICKS_PER_BEAT = 12 
    
    # 获取 MIDI 文件的初始速度 (默认 120 BPM)
    init_tempo = 500000  
    for track in mid.tracks:
        for msg in track:
            if msg.type == 'set_tempo':
                init_tempo = msg.tempo
                break
    bpm = 60000000.0 / init_tempo
    
    # 🎯 飙车公式：由于物理空间被拉长了，游戏内必须大幅提升 TPS 才能缩回原曲的真实听感速度
    # 游戏 TPS = (BPM / 60) * 每拍红石刻 * 2 (因为 1红石刻 = 2游戏刻)
    TARGET_GAME_TPS = int(round((bpm * RS_TICKS_PER_BEAT * 2) / 60))
    
    # 【安全防御】：如果曲子本身太慢，导致算出来的 TPS 低于 30
    # 我们就把物理网格再拉长一倍（一拍24格），强行把游戏 TPS 顶到 60 左右，确保播放极度平滑
    if TARGET_GAME_TPS < 30:
        RS_TICKS_PER_BEAT = 24
        TARGET_GAME_TPS = int(round((bpm * RS_TICKS_PER_BEAT * 2) / 60))
    
    # 维持虚拟时钟变量，无缝兼容后续的 NBT 逻辑
    VIRTUAL_RS_TICKS_PER_SEC = TARGET_GAME_TPS / 2.0
    
    # 单个函数文件的最大指令数限制
    CHUNK_SIZE = 8000
    
    # ================= 完整 General MIDI (GM) 乐器与 Minecraft 方块映射 =================
    INSTRUMENTS = {
        0: ("minecraft:dirt", "Acoustic Grand Piano"),
        1: ("minecraft:coarse_dirt", "Bright Acoustic Piano"),
        2: ("minecraft:podzol", "Electric Grand Piano"),
        3: ("minecraft:rooted_dirt", "Honky-tonk Piano"),
        4: ("minecraft:clay", "Electric Piano 1"),
        5: ("minecraft:terracotta", "Electric Piano 2"),
        6: ("minecraft:moss_block", "Harpsichord"),
        7: ("minecraft:red_nether_bricks", "Clavinet"),
        8: ("minecraft:light_blue_concrete", "Celesta"),
        9: ("minecraft:polished_diorite", "Glockenspiel"),
        10: ("minecraft:amethyst_block", "Music Box"),
        11: ("minecraft:iron_block", "Vibraphone"),
        12: ("minecraft:oak_planks", "Marimba"),
        13: ("minecraft:bone_block", "Xylophone"),
        14: ("minecraft:gold_block", "Tubular Bells"),
        15: ("minecraft:hay_block", "Dulcimer"),
        16: ("minecraft:beehive", "Drawbar Organ"),
        17: ("minecraft:dried_kelp_block", "Percussive Organ"),
        18: ("minecraft:netherrack", "Rock Organ"),
        19: ("minecraft:quartz_block", "Church Organ"),
        20: ("minecraft:mushroom_stem", "Reed Organ"),
        21: ("minecraft:bookshelf", "Accordion"),
        22: ("minecraft:bricks", "Harmonica"),
        23: ("minecraft:mud_bricks", "Tango Accordion"),
        24: ("minecraft:oak_log", "Acoustic Guitar (nylon)"),
        25: ("minecraft:white_wool", "Acoustic Guitar (steel)"),
        26: ("minecraft:shroomlight", "Electric Guitar (jazz)"),
        27: ("minecraft:sea_lantern", "Electric Guitar (clean)"),
        28: ("minecraft:soul_sand", "Electric Guitar (muted)"),
        29: ("minecraft:blackstone", "Overdriven Guitar"),
        30: ("minecraft:obsidian", "Distortion Guitar"),
        31: ("minecraft:glass", "Guitar Harmonics"),
        32: ("minecraft:oak_wood", "Acoustic Bass"),
        33: ("minecraft:spruce_planks", "Electric Bass (finger)"),
        34: ("minecraft:birch_planks", "Electric Bass (pick)"),
        35: ("minecraft:jungle_planks", "Fretless Bass"),
        36: ("minecraft:acacia_planks", "Slap Bass 1"),
        37: ("minecraft:dark_oak_planks", "Slap Bass 2"),
        38: ("minecraft:purpur_block", "Synth Bass 1"),
        39: ("minecraft:purpur_pillar", "Synth Bass 2"),
        40: ("minecraft:cherry_planks", "Violin"),
        41: ("minecraft:mangrove_planks", "Viola"),
        42: ("minecraft:crimson_planks", "Cello"),
        43: ("minecraft:warped_planks", "Contrabass"),
        44: ("minecraft:chiseled_stone_bricks", "Tremolo Strings"),
        45: ("minecraft:melon", "Pizzicato Strings"),
        46: ("minecraft:smooth_sandstone", "Orchestral Harp"),
        47: ("minecraft:stone", "Timpani"),
        48: ("minecraft:calcite", "String Ensemble 1"),
        49: ("minecraft:light_gray_wool", "String Ensemble 2"),
        50: ("minecraft:end_stone", "Synth Strings 1"),
        51: ("minecraft:end_stone_bricks", "Synth Strings 2"),
        52: ("minecraft:soul_soil", "Choir Aahs"),
        53: ("minecraft:cyan_wool", "Voice Oohs"),
        54: ("minecraft:sculk", "Synth Voice"),
        55: ("minecraft:ancient_debris", "Orchestra Hit"),
        56: ("minecraft:waxed_cut_copper", "Trumpet"),
        57: ("minecraft:waxed_exposed_cut_copper", "Trombone"),
        58: ("minecraft:waxed_copper_block", "Tuba"),
        59: ("minecraft:waxed_weathered_cut_copper", "Muted Trumpet"),
        60: ("minecraft:copper_ore", "French Horn"),
        61: ("minecraft:waxed_oxidized_copper", "Brass Section"),
        62: ("minecraft:diamond_block", "Synth Brass 1"),
        63: ("minecraft:diamond_ore", "Synth Brass 2"),
        64: ("minecraft:yellow_terracotta", "Soprano Sax"),
        65: ("minecraft:orange_terracotta", "Alto Sax"),
        66: ("minecraft:red_terracotta", "Tenor Sax"),
        67: ("minecraft:brown_terracotta", "Baritone Sax"),
        68: ("minecraft:white_concrete", "Oboe"),
        69: ("minecraft:light_gray_concrete", "English Horn"),
        70: ("minecraft:gray_concrete", "Bassoon"),
        71: ("minecraft:black_concrete", "Clarinet"),
        72: ("minecraft:stripped_spruce_log", "Piccolo"),
        73: ("minecraft:bamboo_planks", "Flute"),
        74: ("minecraft:bamboo_block", "Recorder"),
        75: ("minecraft:stripped_bamboo_block", "Pan Flute"),
        76: ("minecraft:tinted_glass", "Blown Bottle"),
        77: ("minecraft:cherry_log", "Shakuhachi"),
        78: ("minecraft:iron_bars", "Whistle"),
        79: ("minecraft:packed_mud", "Ocarina"),
        80: ("minecraft:emerald_block", "Lead 1 (square)"),
        81: ("minecraft:emerald_ore", "Lead 2 (sawtooth)"),
        82: ("minecraft:lapis_block", "Lead 3 (calliope)"),
        83: ("minecraft:lapis_ore", "Lead 4 (chiff)"),
        84: ("minecraft:purple_glazed_terracotta", "Lead 5 (charang)"),
        85: ("minecraft:magenta_glazed_terracotta", "Lead 6 (voice)"),
        86: ("minecraft:cyan_glazed_terracotta", "Lead 7 (fifths)"),
        87: ("minecraft:blue_glazed_terracotta", "Lead 8 (bass + lead)"),
        88: ("minecraft:ochre_froglight", "Pad 1 (new age)"),
        89: ("minecraft:glowstone", "Pad 2 (warm)"),
        90: ("minecraft:verdant_froglight", "Pad 3 (polysynth)"),
        91: ("minecraft:crying_obsidian", "Pad 4 (choir)"),
        92: ("minecraft:white_stained_glass", "Pad 5 (bowed)"),
        93: ("minecraft:netherite_block", "Pad 6 (metallic)"),
        94: ("minecraft:beacon", "Pad 7 (halo)"),
        95: ("minecraft:pink_wool", "Pad 8 (sweep)"),
        96: ("minecraft:dripstone_block", "FX 1 (rain)"),
        97: ("minecraft:dead_tube_coral_block", "FX 2 (soundtrack)"),
        98: ("minecraft:magenta_concrete", "FX 3 (crystal)"),
        99: ("minecraft:soul_lantern", "FX 4 (atmosphere)"),
        100: ("minecraft:shulker_box", "FX 5 (brightness)"),
        101: ("minecraft:deepslate_emerald_ore", "FX 6 (goblins)"),
        102: ("minecraft:reinforced_deepslate", "FX 7 (echoes)"),
        103: ("minecraft:polished_blackstone", "FX 8 (sci-fi)"),
        104: ("minecraft:barrel", "Sitar"),
        105: ("minecraft:orange_concrete", "Banjo"),
        106: ("minecraft:red_sandstone", "Shamisen"),
        107: ("minecraft:chiseled_quartz_block", "Koto"),
        108: ("minecraft:bamboo_mosaic", "Kalimba"),
        109: ("minecraft:crimson_stem", "Bag Pipe"),
        110: ("minecraft:acacia_log", "Fiddle"),
        111: ("minecraft:warped_stem", "Shanai"),
        112: ("minecraft:prismarine_bricks", "Tinkle Bell"),
        113: ("minecraft:lodestone", "Agogo"),
        114: ("minecraft:raw_iron_block", "Steel Drums"),
        115: ("minecraft:crafting_table", "Woodblock"),
        116: ("minecraft:crimson_hyphae", "Taiko Drum"),
        117: ("minecraft:warped_hyphae", "Melodic Tom"),
        118: ("minecraft:honeycomb_block", "Synth Drum"),
        119: ("minecraft:bell", "Reverse Cymbal"),
        120: ("minecraft:polished_andesite", "Guitar Fret Noise"),
        121: ("minecraft:lime_wool", "Breath Noise"),
        122: ("minecraft:dark_prismarine", "Seashore"),
        123: ("minecraft:birch_log", "Bird Tweet"),
        124: ("minecraft:polished_blackstone_bricks", "Telephone Ring"),
        125: ("minecraft:iron_trapdoor", "Helicopter"),
        126: ("minecraft:gilded_blackstone", "Applause"),
        127: ("minecraft:tuff", "Gunshot"),
        128: ("minecraft:sandstone", "Standard Drum Kit")
    }

    # ================= 2. 绝对时间拉直与物理网格映射 (智能去重合并版) =================
    parsed_notes = []
    
    # 步骤 A：将所有轨道的相对时间全部拉直为全局“绝对 MIDI Tick”
    all_events = []
    for track_idx, track in enumerate(mid.tracks):
        abs_tick = 0
        for msg in track:
            abs_tick += msg.time
            all_events.append((abs_tick, track_idx, msg))
            
    # 👑 核心修复：提取所有换乐器事件的编号
    all_program_numbers = [msg.program for _, _, msg in all_events if msg.type == 'program_change']
    
    # 判断是否包含【真正有效】的多种乐器（如果全是0，说明是FL导出的假全钢琴信号）
    has_real_instruments = any(p != 0 for p in all_program_numbers)
    
    if not has_real_instruments:
        print("💡 检测到 FL Studio 导出的乐器事件全为 0 (纯钢琴隐式合并)。")
        print("🚀 已自动为您开启【物理轨道强行分轨机制】！将按 Track 强行剥离单簧管、钢琴等不同轨道。")

    def get_event_priority(msg):
        if msg.type == 'set_tempo': return 0
        elif msg.type == 'program_change': return 1
        return 2

    all_events.sort(key=lambda x: (x[0], get_event_priority(x[2]), x[1]))
    
    channel_instruments = {i: 0 for i in range(16)}
    active_notes = {} 
    
    for abs_tick, track_idx, msg in all_events:
        if msg.type == 'program_change':
            channel_instruments[msg.channel] = msg.program
            
        elif msg.type == 'note_on' and getattr(msg, 'velocity', 0) > 0:
            # 👑 核心分轨分发逻辑
            if has_real_instruments:
                # 如果 MIDI 带有真正的多种乐器分配，走标准通道逻辑
                inst_id = channel_instruments[msg.channel]
                if msg.channel == 9: inst_id = 128
            else:
                # 如果全是 0（被FL坑了），则根据物理轨道号轮流强行赋予红石音色，各归各家！
                # 0:钢琴, 24:吉他, 40:小提琴, 116:太鼓, 56:小号, 73:长笛
                preset_insts = [0, 24, 40, 116, 56, 73]
                inst_id = preset_insts[track_idx % len(preset_insts)]
                
            if inst_id not in INSTRUMENTS: 
                inst_id = 0
            
            rs_tick = int(round(abs_tick * (RS_TICKS_PER_BEAT / mid.ticks_per_beat)))
            key = (track_idx, msg.channel, msg.note)
            
            if key in active_notes:
                an = active_notes.pop(key)
                duration_midi = abs_tick - an['start_abs_tick']
                sustain_ticks = max(1, int(round(duration_midi * (RS_TICKS_PER_BEAT * 2 / mid.ticks_per_beat))))
                parsed_notes.append({
                    'rs_tick': an['start_rs_tick'],
                    'inst': an['inst'],
                    'note': msg.note,
                    'vel': an['vel'],
                    'duration_sec': sustain_ticks / TARGET_GAME_TPS 
                })
                
            active_notes[key] = {
                'start_abs_tick': abs_tick,
                'start_rs_tick': rs_tick,
                'vel': msg.velocity,
                'inst': inst_id
            }
            
        elif msg.type == 'note_off' or (msg.type == 'note_on' and getattr(msg, 'velocity', 0) == 0):
            key = (track_idx, msg.channel, msg.note)
            if key in active_notes:
                an = active_notes.pop(key)
                duration_midi = abs_tick - an['start_abs_tick']
                sustain_ticks = max(1, int(round(duration_midi * (RS_TICKS_PER_BEAT * 2 / mid.ticks_per_beat))))
                parsed_notes.append({
                    'rs_tick': an['start_rs_tick'],
                    'inst': an['inst'],
                    'note': msg.note,
                    'vel': an['vel'],
                    'duration_sec': sustain_ticks / TARGET_GAME_TPS
                })

    # 未闭合音符收尾
    max_abs_tick = max([e[0] for e in all_events]) if all_events else 0
    for key, an in active_notes.items():
        _, _, note_key = key
        duration_midi = max_abs_tick - an['start_abs_tick']
        sustain_ticks = max(1, int(round(duration_midi * (RS_TICKS_PER_BEAT * 2 / mid.ticks_per_beat))))
        parsed_notes.append({
            'rs_tick': an['start_rs_tick'],
            'inst': an['inst'],
            'note': note_key,
            'vel': an['vel'],
            'duration_sec': sustain_ticks / TARGET_GAME_TPS
        })
    # ================= 3. 计算极限和弦并发，动态分配物理单轨 =================
    # 👑 核心修复点：将解析出来的音符列表 parsed_notes，重新按红石 Tick (时间点) 聚类分组
    tick_events = defaultdict(list)
    for n in parsed_notes:
        tick_events[n['rs_tick']].append(n)
        
    max_voices_per_inst = defaultdict(int)
    tick_lane_allocation = defaultdict(list)
    
    for rs_tick, notes in tick_events.items():
        inst_group = defaultdict(list)
        for n in notes:
            inst_group[n['inst']].append(n)
            
        for inst, inst_notes in inst_group.items():
            max_voices_per_inst[inst] = max(max_voices_per_inst[inst], len(inst_notes))
            for i, n in enumerate(inst_notes):
                tick_lane_allocation[rs_tick].append({
                    'inst': inst,
                    'voice_idx': i,
                    'note': n['note'],
                    'vel': n['vel'],
                    'duration_sec': n['duration_sec'] # 携带真实秒数进入布局
                })

    # ================= 4. Z轴排列规划 =================
    z_cursor = START_Z
    lane_z_map = {} 
    
    print("\n--- 📐 物理阵列规划 ---")
    for inst, max_voices in max_voices_per_inst.items():
        inst_name = INSTRUMENTS[inst][1]
        lanes_needed = math.ceil(max_voices / 3)
        print(f"[{inst_name}]: 极值瞬时和弦数 {max_voices} 个 -> 分配 {lanes_needed} 条主线干道")
        
        for l in range(lanes_needed):
            lane_z_map[(inst, l)] = z_cursor
            z_cursor += 4 
            
    total_z_width = z_cursor
    max_tick = max(tick_lane_allocation.keys())
    total_x_length = max_tick * 2
    
    # ================= 5. 生成纯粹的红石铺设指令 =================
    print("\n正在生成铺设指令...")
    commands = []
    
    for rs_tick in range(max_tick + 1):
        x_rep = START_X + rs_tick * 2      
        x_blk = x_rep + 1                  
        
        current_notes = tick_lane_allocation.get(rs_tick, [])
        
        for (inst, lane_idx), z_center in lane_z_map.items():
            base_block = INSTRUMENTS[inst][0]
            
            # --- 动力骨干 ---
            commands.append(f"setblock {x_rep} {START_Y} {z_center} minecraft:smooth_stone")
            commands.append(f"setblock {x_rep} {START_Y+1} {z_center} minecraft:repeater[facing=west,delay=1]")
            commands.append(f"setblock {x_blk} {START_Y+1} {z_center} {base_block}") 
            
            # --- 3路发声 ---
            note_top = next((n for n in current_notes if n['inst'] == inst and n['voice_idx'] == lane_idx*3 + 0), None)
            note_left = next((n for n in current_notes if n['inst'] == inst and n['voice_idx'] == lane_idx*3 + 1), None)
            note_right = next((n for n in current_notes if n['inst'] == inst and n['voice_idx'] == lane_idx*3 + 2), None)
            
            if note_top:
                vel = math.ceil((note_top['vel'] / 127.0) * 127)
                # 动态计算真实刻数：真实秒数 * 缩放后的TPS。至少保证有1刻长度。
                sustain_ticks = max(1, round(note_top['duration_sec'] * TARGET_GAME_TPS))
                nbt = f"{{note:{note_top['note']}, velocity:{vel}, sustainTime:{sustain_ticks}}}"
                commands.append(f"setblock {x_blk} {START_Y+2} {z_center} extendednoteblock:extended_note_block{nbt}")
                
            if note_left:
                vel = math.ceil((note_left['vel'] / 127.0) * 127)
                sustain_ticks = max(1, round(note_left['duration_sec'] * TARGET_GAME_TPS))
                nbt = f"{{note:{note_left['note']}, velocity:{vel}, sustainTime:{sustain_ticks}}}"
                commands.append(f"setblock {x_blk} {START_Y} {z_center-1} {base_block}")
                commands.append(f"setblock {x_blk} {START_Y+1} {z_center-1} extendednoteblock:extended_note_block{nbt}")
                
            if note_right:
                vel = math.ceil((note_right['vel'] / 127.0) * 127)
                sustain_ticks = max(1, round(note_right['duration_sec'] * TARGET_GAME_TPS))
                nbt = f"{{note:{note_right['note']}, velocity:{vel}, sustainTime:{sustain_ticks}}}"
                commands.append(f"setblock {x_blk} {START_Y} {z_center+1} {base_block}")
                commands.append(f"setblock {x_blk} {START_Y+1} {z_center+1} extendednoteblock:extended_note_block{nbt}")

    # ================= 6. 导出数据包 (带有安全切片机制) =================
    pack_name = "daw_core"
    namespace = "music_mod"
    
    chunks_dir = os.path.join(pack_name, f"data/{namespace}/functions/chunks")
    os.makedirs(chunks_dir, exist_ok=True)
    
    with open(f"{pack_name}/pack.mcmeta", 'w', encoding='utf-8') as f:
        json.dump({"pack": {"pack_format": 15, "description": "红石阵列 (带自动切片)"}}, f, ensure_ascii=False)
        
    chunked_commands = [commands[i:i + CHUNK_SIZE] for i in range(0, len(commands), CHUNK_SIZE)]
    for i, chunk in enumerate(chunked_commands):
        with open(os.path.join(chunks_dir, f"c{i}.mcfunction"), 'w', encoding='utf-8') as f:
            f.write("\n".join(chunk))

    with open(f"{pack_name}/data/{namespace}/functions/build.mcfunction", 'w', encoding='utf-8') as f:
        f.write(f"fill {START_X} {START_Y} {START_Z - 2} {START_X + total_x_length + 2} {START_Y + 3} {START_Z + total_z_width + 2} air\n")
        for i in range(len(chunked_commands)):
            f.write(f"function {namespace}:chunks/c{i}\n")

    # ================= 7. 控制台指南与调试输出 =================
    print("\n" + "="*50)
    print("🎉 【数据包生成成功！】曲速完美还原指南：")
    print("="*50)
    
    # 计算原曲真实的 BPM
    bpm = 60000000.0 / init_tempo
    
    print(f"🎼 当前乐曲原生 BPM (曲速): {bpm:.1f}")
    print(f"🎵 MIDI 时钟分辨率 (PPQ): {mid.ticks_per_beat}")
    print(f"⚙️ 为了 100% 还原此曲速，进游戏后请【务必】输入：")
    print(f"    👉  /tick rate {int(TARGET_GAME_TPS)}")
    print(f"    (提示：每首不同的曲子算出来的这个数字都不同！)")
    print("-" * 50)
    print(f"📁 数据包位置: ./{pack_name}")
    print(f"🔨 建筑生成指令: /function {namespace}:build")
    print("="*50 + "\n")

    # 保留原本的音符指令校驗調試輸出
    print("🔍 【FL Studio 軌道映射校驗】: 提取前 10 個生成的音符指令")
    print("格式說明: X軸代表時間進度(數字越大概率越靠後)，note 代表音高")
    print("-" * 50)
    
    debug_count = 0
    for cmd in commands:
        if "extendednoteblock:extended_note_block" in cmd:
            parts = cmd.split(" ")
            if len(parts) >= 4:
                x_coord = parts[1]
                z_coord = parts[3]
                nbt_data = parts[4] if len(parts) > 4 else ""
                print(f"⏰ [X: {x_coord:4s} | Z: {z_coord:3s}] -> 生成音符盒: {nbt_data}")
                debug_count += 1
                if debug_count >= 10:
                    break
    print("-" * 50)

if __name__ == '__main__':
    generate_pure_redstone_daw('20.mid')