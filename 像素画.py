import math
import os
import collections
import random
from PIL import Image
from perlin_noise import PerlinNoise

try:
    import mido
except ImportError:
    print("❌ 缺少 mido 库，请执行: pip install mido")
    exit(1)

try:
    import numpy as np
    import torch
    from controlnet_aux import LineartAnimeDetector
    from rembg import remove, new_session
except ImportError:
    print("❌ 缺少 AI 视觉库，请执行: pip install numpy torch torchvision controlnet_aux rembg")
    exit(1)

import sys
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)
import settings 

# ==========================================
# 🎛️ Minema 专供：多模态 AI 三轨时序制导引擎 (纯牛顿运动学 / tp 版)
# ==========================================
CONFIG = {
    "NAMESPACE": "test",           
    "CHUNK_SIZE": 100,             
    "FPS": 20,                     
    
    # --- 🎹 整体系统锚点 (钢琴逻辑锚点，画面会绑定在此锚点上) ---
    "PIANO_BASE_X": 73.0,          
    "PIANO_BASE_Y": 75.0,         
    "PIANO_BASE_Z": 0.0,
    
    # --- 🎯 钢琴专属偏移 ---
    # 在上述锚点绑定的基础上，实际生成钢琴琴键时允许额外叠加的微调偏移
    "PIANO_OFFSET": (-8.0, 55.0, 0.0), 
    
    "IMAGE_PATH": "air.png",         
    
    "MAX_WIDTH": 560,              
    "CANVAS_Y": 4.0,               
    "START_Z": 200.0,  
    "CANVAS_OFFSET": (65.0, 0.0, 170.0),             
    
    "MIDI_FILE": "11.mid",          
}

ID_TO_NAME = {
    3: "minecraft:dirt", 5: "minecraft:planks", 1: "minecraft:stone", 7: "minecraft:bedrock",
    17: "minecraft:log", 18: "minecraft:leaves", 24: "minecraft:sandstone", 35: "minecraft:wool",
    41: "minecraft:gold_block", 42: "minecraft:iron_block", 45: "minecraft:brick_block",
    57: "minecraft:diamond_block", 82: "minecraft:clay", 87: "minecraft:netherrack",
    103: "minecraft:melon_block", 159: "minecraft:stained_hardened_clay",
    168: "minecraft:prismarine", 172: "minecraft:hardened_clay", 179: "minecraft:red_sandstone",
    201: "minecraft:purpur_block", 251: "minecraft:concrete"
}

OCTAVE_MAP = [
    {"is_black": False, "white_offset": 0}, {"is_black": True,  "white_offset": 0}, 
    {"is_black": False, "white_offset": 1}, {"is_black": True,  "white_offset": 1}, 
    {"is_black": False, "white_offset": 2}, {"is_black": False, "white_offset": 3}, 
    {"is_black": True,  "white_offset": 3}, {"is_black": False, "white_offset": 4}, 
    {"is_black": True,  "white_offset": 4}, {"is_black": False, "white_offset": 5}, 
    {"is_black": True,  "white_offset": 5}, {"is_black": False, "white_offset": 6}, 
]

def get_closest_block(rgb, color_dict):
    r, g, b = rgb[:3]
    min_dist = float('inf')
    closest_block = list(color_dict.keys())[0]
    for block_key, block_rgb in color_dict.items():
        dist = math.sqrt((r - block_rgb[0])**2 + (g - block_rgb[1])**2 + (b - block_rgb[2])**2)
        if dist < min_dist:
            min_dist = dist
            closest_block = block_key
    return closest_block

def midi_note_to_coord(note):
    if not (21 <= note <= 108): return None
    
    # 🌟 将 PIANO_BASE 和 PIANO_OFFSET 叠加，得到实际生成的坐标
    base_x = CONFIG["PIANO_BASE_X"] + CONFIG["PIANO_OFFSET"][0]
    base_y = CONFIG["PIANO_BASE_Y"] + CONFIG["PIANO_OFFSET"][1]
    base_z = CONFIG["PIANO_BASE_Z"] + CONFIG["PIANO_OFFSET"][2]
    
    if note == 21: return {"type": "white", "x1": base_x - 6, "x2": base_x - 4, "y": base_y, "z": base_z}
    if note == 22: return {"type": "black", "x1": base_x - 4, "x2": base_x - 3, "y": base_y + 1, "z": base_z}
    
    base_note = note - 24
    octave, note_in_octave = base_note // 12, base_note % 12
    base_white_count = 2 + octave * 7
    info = OCTAVE_MAP[note_in_octave]
    current_white_idx = base_white_count + info["white_offset"]
    
    if not info["is_black"]:
        x1 = base_x - 6 + current_white_idx * 3
        return {"type": "white", "x1": x1, "x2": x1 + 2, "y": base_y, "z": base_z}
    else:
        x1 = base_x - 6 + current_white_idx * 3 + 2  
        return {"type": "black", "x1": x1, "x2": x1 + 1, "y": base_y + 1, "z": base_z}

def parse_midi_to_events():
    mid = mido.MidiFile(CONFIG["MIDI_FILE"])
    all_events = []
    ticks_per_beat = mid.ticks_per_beat
    current_tempo = 500000
    for track in mid.tracks:
        abs_tick = 0
        for msg in track:
            abs_tick += msg.time
            if msg.type in ['note_on', 'note_off']:
                all_events.append({"abs_tick": abs_tick, "type": msg.type, "note": msg.note, "velocity": msg.velocity})
            elif msg.type == 'set_tempo':
                all_events.append({"abs_tick": abs_tick, "type": "set_tempo", "tempo": msg.tempo})
    all_events.sort(key=lambda x: x["abs_tick"])
    parsed_events = []
    current_abs_tick = 0
    current_seconds = 0.0
    for event in all_events:
        delta_tick = event["abs_tick"] - current_abs_tick
        if delta_tick > 0:
            current_seconds += (delta_tick / ticks_per_beat) * (current_tempo / 1000000.0)
            current_abs_tick = event["abs_tick"]
        if event["type"] == "set_tempo":
            current_tempo = event["tempo"]
            continue
        coord = midi_note_to_coord(event["note"])
        if coord:
            parsed_events.append({"time_sec": current_seconds, "type": event["type"], "velocity": event["velocity"], "coord": coord})
    return parsed_events

# --- 📜 白纸背景生成器 ---
def generate_paper_layer(target_width, target_height):
    print("📜 正在生成白纸背景 (白色羊毛 Y=3)...")
    base_dir = CONFIG["NAMESPACE"]
    os.makedirs(base_dir, exist_ok=True)
    filename = os.path.join(base_dir, "paper.mcfunction")
    
    off_x, off_y, off_z = CONFIG["CANVAS_OFFSET"]
    
    x_start = math.floor(CONFIG["PIANO_BASE_X"] - (target_width / 2.0) + off_x)
    x_end = math.floor(CONFIG["PIANO_BASE_X"] - (target_width / 2.0) + (target_width - 1) + off_x)
    
    with open(filename, "w", encoding="utf-8") as f:
        f.write(f"# {CONFIG['NAMESPACE']} 画布白纸底层生成\n")
        f.write(f"# 尺寸: 宽 {target_width} x 高 {target_height}，采用逐行 fill 防超限\n\n")
        
        for y_img in range(target_height):
            tz = math.floor(-(CONFIG["START_Z"] + (target_height - 1 - y_img)) + off_z)
            cmd = f"fill {x_start} 3 {tz} {x_end} 3 {tz} minecraft:wool 0\n"
            f.write(cmd)
            
    print(f"✅ 白纸图层已打包！进入游戏执行: /function {CONFIG['NAMESPACE']}:paper")

def prepare_image_pixels():
    image_full_path = os.path.join(current_dir, CONFIG["IMAGE_PATH"])

    if not os.path.exists(image_full_path):
        print(f"❌ 找不到图片 {image_full_path}")
        return [], [], [], 0, 0
        
    # ==========================================
    # 🌟 阶段 1：读取【高清原图】并保持分辨率
    # ==========================================
    img_hd = Image.open(image_full_path).convert("RGB")
    orig_width, orig_height = img_hd.size
    
    # 提前计算好最终 Minecraft 里的方块网格尺寸
    if orig_width > CONFIG["MAX_WIDTH"]:
        target_width = CONFIG["MAX_WIDTH"]
        target_height = int((CONFIG["MAX_WIDTH"] / orig_width) * orig_height)
    else:
        target_width, target_height = orig_width, orig_height
        
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"⚡ 当前深度学习推理设备: {device.upper()}")
    
    print(f"🎨 [1/3] 正在加载高清原图 (分辨率: {orig_width}x{orig_height})...")
    color_map = settings.colors

    print("👁️ [2/3] 正在对高清原图进行 Anime Lineart 线稿提取...")
    processor = LineartAnimeDetector.from_pretrained("lllyasviel/Annotators").to(device)
    ai_edge_hd = processor(img_hd)
    # 确保 AI 输出的分辨率与你的原图绝对一致
    if ai_edge_hd.size != (orig_width, orig_height):
        ai_edge_hd = ai_edge_hd.resize((orig_width, orig_height), Image.Resampling.LANCZOS)
    
    print("🧠 [3/3] 正在启动 Rembg AI 剥离高清人物主体...")
    session = new_session("isnet-anime")
    img_no_bg_hd = remove(img_hd, session=session) 
    
    # ==========================================
    # 🌟 阶段 2：输出【高清图】供 PS 修改
    # ==========================================
    print("\n⏸️ 【进入人工干预模式】")
    temp_lineart_path = os.path.join(current_dir, f"temp_lineart_{CONFIG['NAMESPACE']}.png")
    temp_character_path = os.path.join(current_dir, f"temp_character_{CONFIG['NAMESPACE']}.png")
    
    # 直接保存高清图像
    ai_edge_hd.save(temp_lineart_path)
    img_no_bg_hd.save(temp_character_path) 
    
    print(f"✅ 高清 AI 图像已生成！尺寸均为 {orig_width}x{orig_height}，请在 PS 中修改：")
    print(f"  1. 高清线稿: {temp_lineart_path}")
    print(f"  2. 高清人物: {temp_character_path}")
    input("  👉 修改并【保存】完毕后，请在此处按【回车键】继续运行...")
    
    # ==========================================
    # 🌟 阶段 3：读取修改后的高清图，并【压缩映射】到方块网格
    # ==========================================
    print(f"\n▶️ 正在读取修改后的高清图，并压缩至 MC 方块网格 ({target_width}x{target_height})...")
    try:
        # 读取用户修改的高清线稿，转为灰度图，并压缩到 target_width
        user_edge_img = Image.open(temp_lineart_path).convert("L")
        user_edge_img_small = user_edge_img.resize((target_width, target_height), Image.Resampling.LANCZOS)
        edges = np.array(user_edge_img_small)
        
        # 读取用户修改的高清人物图，提取透明通道，并压缩到 target_width
        user_char_img = Image.open(temp_character_path).convert("RGBA")
        user_char_img_small = user_char_img.resize((target_width, target_height), Image.Resampling.LANCZOS)
        alpha_channel = np.array(user_char_img_small)[:, :, 3] 
        
        # 原图也等比压缩，用于提取颜色
        img_rgb_small = img_hd.resize((target_width, target_height), Image.Resampling.LANCZOS)
        print("✅ 映射数据准备就绪！")
    except Exception as e:
        print(f"❌ 读取图片失败，退回使用原始 AI 数据进行压缩。错误: {e}")
        edges = np.array(ai_edge_hd.convert("L").resize((target_width, target_height), Image.Resampling.LANCZOS))
        alpha_channel = np.array(img_no_bg_hd.resize((target_width, target_height), Image.Resampling.LANCZOS))[:, :, 3]
        img_rgb_small = img_hd.resize((target_width, target_height), Image.Resampling.LANCZOS)
    
    # ==========================================
    # 🌟 阶段 4：执行重叠计算与方块判定
    # ==========================================
    lineart_pixels = []
    character_color_pixels = []
    background_pixels = []
    
    preview_img_arr = np.zeros((target_height, target_width, 3), dtype=np.uint8)
    
    off_x, off_y, off_z = CONFIG["CANVAS_OFFSET"]

    print("🔍 正在计算重叠矩阵并生成方块指令...")
    for y in range(target_height):
        for x in range(target_width):
            tx = CONFIG["PIANO_BASE_X"] - (target_width / 2.0) + x + off_x
            ty = CONFIG["CANVAS_Y"] + off_y
            tz = -(CONFIG["START_Z"] + (target_height - 1 - y)) + off_z
            
            # 由于图像被压缩，原本细锐的线稿边缘会产生抗锯齿（灰色）。
            # 放宽阈值至 200，抓取被 LANCZOS 压缩变浅的线条
            is_edge = edges[y, x] < 200
            is_character = alpha_channel[y, x] > 128

            if is_edge:
                lineart_pixels.append(("minecraft:concrete", 15, tx, ty, tz))
                preview_img_arr[y, x] = [0, 0, 0]
            else:
                rgb = img_rgb_small.getpixel((x, y))
                block_key = get_closest_block(rgb, color_map)
                block_name = ID_TO_NAME.get(block_key[0], "minecraft:stone")
                data_value = block_key[1]
                
                block_rgb = color_map[block_key][:3] 
                
                if is_character:
                    character_color_pixels.append((block_name, data_value, tx, ty, tz))
                    preview_img_arr[y, x] = block_rgb
                else:
                    background_pixels.append((block_name, data_value, tx, ty, tz))
                    preview_img_arr[y, x] = [int(c * 0.4) for c in block_rgb]
            
    preview_filename = f"preview_{CONFIG['NAMESPACE']}.png"
    Image.fromarray(preview_img_arr).save(preview_filename)
    print(f"🖼️ 【最终预览图已生成】压缩映射完成，请查看 '{preview_filename}'！")
            
    def get_z_depth(pixel_data): return pixel_data[4] 
    
    lineart_pixels.sort(key=get_z_depth, reverse=True) 
    character_color_pixels.sort(key=get_z_depth, reverse=True) 
    background_pixels.sort(key=get_z_depth, reverse=True) 

    return lineart_pixels, character_color_pixels, background_pixels, target_width, target_height

def process_pixel_layer(layer_pixels, layer_notes, tick_commands, pre_launch_time, use_noise=False):
    if not layer_pixels or not layer_notes: 
        return
        
    total_notes = len(layer_notes)
    base_alloc = len(layer_pixels) // total_notes
    remainder = len(layer_pixels) % total_notes
    note_alloc_caps = [base_alloc + (1 if i < remainder else 0) for i in range(total_notes)]
    
    if use_noise:
        note_current_counts = [0] * total_notes
        
        # 每次运行生成一个 1 到 100000000 之间的随机数作为新种子
        dynamic_seed = random.randint(1, 100000000) 
        noise = PerlinNoise(octaves=2, seed=dynamic_seed)
        
        NOISE_SCALE = 0.005
    else:
        note_idx = 0
        current_alloc = 0

    for px in layer_pixels:
        b_name, b_data, tx, ty, tz = px
        block_x, block_y, block_z = math.floor(tx), math.floor(ty), math.floor(tz)
        
        if use_noise:
            raw_noise = noise([block_x * NOISE_SCALE, block_z * NOISE_SCALE])
            n_val = max(0.0, min(0.9999, raw_noise + 0.5))
            target_note_idx = int(n_val * total_notes)
            search_steps = 0
            while note_current_counts[target_note_idx] >= note_alloc_caps[target_note_idx] and search_steps < total_notes:
                target_note_idx = (target_note_idx + 1) % total_notes
                search_steps += 1
            note_current_counts[target_note_idx] += 1
            note = layer_notes[target_note_idx]
        else:
            if current_alloc >= note_alloc_caps[note_idx]:
                note_idx += 1
                current_alloc = 0
                if note_idx >= total_notes: 
                    note_idx = total_notes - 1
            current_alloc += 1
            note = layer_notes[note_idx]
        
        flight_ticks = random.randint(20, 65)
        launch_frame = int(round((note["time_sec"] + pre_launch_time) * CONFIG["FPS"]))
        land_frame = launch_frame + (flight_ticks - 1)
        
        coord = note["coord"]
        sx = coord["x1"] + 1.5 if coord["type"] == "white" else coord["x1"] + 1.0
        sy = coord["y"] if coord["type"] == "white" else coord["y"] + 1.0
        sz = coord["z"] - 0.5
            
        target_x = block_x + 0.5
        target_z = block_z + 0.5
        target_y = float(block_y) - 0.2
        start_x, start_y, start_z = sx, sy, sz
            
        unique_tag = f"fb_{block_x}_{block_y}_{block_z}".replace('-', 'm') 
        
        # 修复了这里的转义语法错误
        cmd_summon = (
            f"summon armor_stand {sx:.5f} {sy:.5f} {sz:.5f} "
            f"{{Invisible:1b,Marker:1b,NoGravity:1b,Tags:[\"{unique_tag}\"],"
            f"Passengers:[{{id:\"falling_block\",Block:\"{b_name}\",Data:{b_data},Time:1,DropItem:0b,Tags:[\"{unique_tag}\"]}}]}}"
        )
        tick_commands[launch_frame].append(cmd_summon)
        
        for step in range(1, flight_ticks):
            cur_frame = launch_frame + step
            t = step / flight_ticks
            ease_t = 1.0 - math.pow(1.0 - t, 3)
            
            cur_x = start_x + (target_x - start_x) * ease_t
            cur_z = start_z + (target_z - start_z) * ease_t
            arc_height = 12.0  
            arc_offset = math.sin(t * math.pi) * arc_height
            cur_y = start_y + (target_y - start_y) * ease_t + arc_offset
            
            cmd_tp = f"tp @e[tag={unique_tag}] {cur_x:.5f} {cur_y:.5f} {cur_z:.5f}"
            tick_commands[cur_frame].append(cmd_tp)
        
        cmd_kill = f"kill @e[tag={unique_tag}]"
        cmd_setblock = f"setblock {block_x} {block_y} {block_z} {b_name} {b_data} replace"
        tick_commands[land_frame].extend([cmd_kill, cmd_setblock])

def main():
    print("🚀 启动 Minema 多模态 AI 制导引擎...")
    raw_events = parse_midi_to_events()
    
    lineart_pixels, char_pixels, bg_pixels, t_width, t_height = prepare_image_pixels()  
    total_pixels = len(lineart_pixels) + len(char_pixels) + len(bg_pixels)
    
    note_on_events = [e for e in raw_events if e["type"] == 'note_on' and e["velocity"] > 0]
    total_notes = len(note_on_events)
    
    if total_notes == 0 or total_pixels == 0: 
        print("❌ 解析失败，有效音符或像素数量为 0。")
        return
        
    PRE_LAUNCH_TIME = 0.5  
    tick_commands = collections.defaultdict(list)

    for e in raw_events:
        mc_frame = int(round((e["time_sec"] + PRE_LAUNCH_TIME) * CONFIG["FPS"]))
        coord = e["coord"]
        is_on = (e["type"] == 'note_on' and e["velocity"] > 0)
        x1, x2, y_base, z_base = coord["x1"], coord["x2"], coord["y"], coord["z"]
        
        if coord["type"] == "white":
            if is_on:
                b1 = "blockbuster:dim_green 4"
                b2 = "blockbuster:dim_green 4"
                b3 = "blockbuster:dim_green 4"
            else:
                b1 = "blockbuster:dim_green 5"
                b2 = "blockbuster:dim_green 6"
                b3 = "blockbuster:dim_green 1"
                
            # 白键拉长至 +19
            tick_commands[mc_frame].extend([
                f"fill {x1} {y_base} {z_base} {x1} {y_base} {z_base+19} {b1}",
                f"fill {x1+1} {y_base} {z_base} {x1+1} {y_base} {z_base+19} {b2}",
                f"fill {x2} {y_base} {z_base} {x2} {y_base} {z_base+19} {b3}"
            ])
        else:
            block_material = "blockbuster:green 3" if is_on else "blockbuster:dim_green 7"
            # 黑键拉长至 +11
            tick_commands[mc_frame].append(f"fill {x1} {y_base} {z_base} {x2} {y_base+1} {z_base+11} {block_material}")

    note_on_events.sort(key=lambda x: x["time_sec"])
    
    # ==========================================
    # 🌟 修改：硬核线稿层保底音符分配逻辑
    # ==========================================
    c_lineart = max(600, int(total_notes * 0.25))
    if c_lineart > total_notes * 0.5: # 防止线稿把音符全占了
        c_lineart = int(total_notes * 0.4)
        
    # 剩下的音符由人物和背景按比例瓜分
    remaining_notes = total_notes - c_lineart
    total_remain_pixels = len(char_pixels) + len(bg_pixels) if (len(char_pixels) + len(bg_pixels)) > 0 else 1
    
    c_char = int(remaining_notes * (len(char_pixels) / total_remain_pixels))
    
    notes_lineart = note_on_events[:c_lineart]
    notes_char = note_on_events[c_lineart : c_lineart + c_char]
    notes_bg = note_on_events[c_lineart + c_char :]

    print(f"🎵 智能分配完毕，总计 {total_notes} 个有效音符：")
    print(f"  ✒️ 阶段一 (硬核线稿层): {len(lineart_pixels)} 像素 -> 占用 {len(notes_lineart)} 音符")
    print(f"  🎨 阶段二 (人物色彩层): {len(char_pixels)} 像素 -> 占用 {len(notes_char)} 音符")
    print(f"  🌌 阶段三 (背景散落层): {len(bg_pixels)} 像素 -> 占用 {len(notes_bg)} 音符")

    process_pixel_layer(lineart_pixels, notes_lineart, tick_commands, PRE_LAUNCH_TIME, use_noise=True)
    process_pixel_layer(char_pixels, notes_char, tick_commands, PRE_LAUNCH_TIME, use_noise=True)
    process_pixel_layer(bg_pixels, notes_bg, tick_commands, PRE_LAUNCH_TIME, use_noise=True)

    print("📁 开始打包底层索引...")
    
    base_dir = CONFIG["NAMESPACE"]  
    frames_dir = os.path.join(base_dir, "frames")
    groups_dir = os.path.join(base_dir, "groups")
    os.makedirs(frames_dir, exist_ok=True)
    os.makedirs(groups_dir, exist_ok=True)
    
    # 1. 生成画布白纸
    generate_paper_layer(t_width, t_height)
    
    # 2. 🟢 极致精简版：直接生成钢琴全员 Note Off (88键) 重置文件
    with open(os.path.join(base_dir, "reset_piano.mcfunction"), "w", encoding="utf-8") as f:
        f.write(f"# {CONFIG['NAMESPACE']} 钢琴未按压状态生成档\n")
        for note in range(21, 109):
            c = midi_note_to_coord(note)
            if c:
                if c["type"] == "white":
                    f.write(f"fill {c['x1']} {c['y']} {c['z']} {c['x1']} {c['y']} {c['z']+19} blockbuster:dim_green 5\n")
                    f.write(f"fill {c['x1']+1} {c['y']} {c['z']} {c['x1']+1} {c['y']} {c['z']+19} blockbuster:dim_green 6\n")
                    f.write(f"fill {c['x2']} {c['y']} {c['z']} {c['x2']} {c['y']} {c['z']+19} blockbuster:dim_green 1\n")
                else:
                    f.write(f"fill {c['x1']} {c['y']} {c['z']} {c['x2']} {c['y']+1} {c['z']+11} blockbuster:dim_green 7\n")
    print(f"✅ 钢琴重置档已打包！进入游戏执行: /function {CONFIG['NAMESPACE']}:reset_piano")
    
    total_frames = max(tick_commands.keys()) + 20 if tick_commands else 0
    
    # 修复了这里的回车符问题
    for frame, cmds in tick_commands.items():
        if not cmds: continue 
        with open(os.path.join(frames_dir, f"f{frame}.mcfunction"), "w", encoding="utf-8") as f:
            for c in cmds: f.write(c + "\n")
            
    if total_frames > 0:
        groups_count = (total_frames - 1) // CONFIG["CHUNK_SIZE"] + 1
        for g in range(1, groups_count + 1):
            min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
            max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
            with open(os.path.join(groups_dir, f"g{g}.mcfunction"), "w", encoding="utf-8") as f:
                for frame in range(min_f, max_f + 1):
                    if tick_commands.get(frame): 
                        f.write(f"execute @a[score_tick_min={frame},score_tick={frame}] ~ ~ ~ function {CONFIG['NAMESPACE']}:frames/f{frame}\n")
                    
        with open(os.path.join(base_dir, "main.mcfunction"), "w", encoding="utf-8") as f:
            f.write(f"# /function {CONFIG['NAMESPACE']}:main\n")
            f.write("scoreboard players add @a tick 1\n\n")
            for g in range(1, groups_count + 1):
                min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
                max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
                f.write(f"execute @a[score_tick_min={min_f},score_tick={max_f}] ~ ~ ~ function {CONFIG['NAMESPACE']}:groups/g{g}\n")
            f.write(f"\nscoreboard players set @a[score_tick_min={total_frames + 1}] tick 1\n")

    print(f"✅ 渲染打包完毕！可以移交 Minema 执行录制。")

if __name__ == '__main__':
    main()