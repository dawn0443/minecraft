import os
import re
from PIL import Image, ImageFont, ImageDraw

# ==========================================
# 🎛️ 全局调参主控台 (仅 1.12.2)
# ==========================================
CONFIG = {
    "NAMESPACE": "test",             # 命名空间（导出的文件夹名称）
    "CHUNK_SIZE": 100,               # 区块分组大小
    "LRC_FILE": "1.lrc",             # LRC歌词文件路径
    "FONT_PATH": "zpix.ttf",         # 字体文件路径
    "FONT_SIZE": 16,                 # 字体大小
    
    # ⏱️ 时间与延迟配置
    "DELAY_TICKS": 150,               # 🌟 歌词整体延迟显示的 Tick 数（例如：40 ticks = 2秒，可为负数表示提前）
    "LAST_LINE_DURATION": 100,       # 最后一句歌词的默认存活时间（单位：Tick）
    "ANIM_TICKS": 10,                # 动画持续时间（10 Tick = 0.5秒）
    
    # 🌟 粒子与动画配置
    "PARTICLE_NAME": "endRod",       # 1.12.2 末地烛粒子名
    
    # 坐标与排版
    "SPACING_X": 0.5,                # 字符间距比例
    "LINE_SPACING_Y": 3.6,           # 多行歌词之间的行距（单位：Minecraft米）
    "PIXEL_SCALE": 0.15,             # 粒子缩放精细度
    "BASE_COORD": (49.0, 258.0, -2.0), # 第一行歌词的基准坐标 (X, Y, Z)
}

def lrc_time_to_ticks(time_str):
    """将 LRC 时间转为 Minecraft Ticks (1秒 = 20ticks)"""
    match = re.match(r'\[(\d+):(\d+)\.(\d+)\]', time_str)
    if not match:
        return None
    minutes = int(match.group(1))
    seconds = int(match.group(2))
    ms_str = match.group(3)
    milliseconds = int(ms_str) / (10 ** len(ms_str))
    
    total_seconds = minutes * 60 + seconds + milliseconds
    return int(round(total_seconds * 20))

def text_to_particles(text, font_path, font_size, line_index):
    """将文字转化为相对粒子坐标"""
    try:
        font = ImageFont.truetype(font_path, font_size)
    except IOError:
        print(f"❌ 找不到字体文件: {font_path}，请检查路径。")
        return []

    particle_positions = []
    current_char_offset_x = 0
    line_offset_y = line_index * CONFIG["LINE_SPACING_Y"]

    for char in text:
        bbox = font.getbbox(char)
        if not bbox:
            current_char_offset_x += font_size * 0.5
            continue
        
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        
        img = Image.new("1", (w + 4, h + 4), 0)
        draw = ImageDraw.Draw(img)
        draw.text((-bbox[0] + 2, -bbox[1] + 2), char, font=font, fill=1)
        
        for y in range(img.height):
            for x in range(img.width):
                if img.getpixel((x, y)) == 1:
                    mc_x = (x + current_char_offset_x) * CONFIG["PIXEL_SCALE"]
                    mc_y = (img.height - y) * CONFIG["PIXEL_SCALE"] - line_offset_y
                    particle_positions.append((mc_x, mc_y))
                    
        current_char_offset_x += w + (font_size * CONFIG["SPACING_X"])
        
    return particle_positions

def parse_lrc(lrc_path):
    lrc_dict = {}
    max_tick = 0
    delay = CONFIG["DELAY_TICKS"]
    
    if not os.path.exists(lrc_path):
        print(f"❌ 未找到歌词文件: {lrc_path}")
        return {}, max_tick

    print(f"📖 正在解析多行歌词: {lrc_path} (全局延迟: {delay} ticks) ...")
    with open(lrc_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            times = re.findall(r'\[\d+:\d+\.\d+\]', line)
            text = re.sub(r'\[\d+:\d+\.\d+\]', '', line).strip()
            
            if text and times:
                for t in times:
                    raw_tick = lrc_time_to_ticks(t)
                    if raw_tick is not None:
                        # 核心修改：应用全局延迟
                        delayed_tick = raw_tick + delay
                        if delayed_tick < 0:
                            delayed_tick = 0  # 防止负数导致无法触发
                        
                        if delayed_tick not in lrc_dict:
                            lrc_dict[delayed_tick] = []
                        lrc_dict[delayed_tick].append(text)
                        if delayed_tick > max_tick:
                            max_tick = delayed_tick

    # 核心修复1：计算绝对寿命（精准卡在下一句歌词刷新时结束）
    ticks_sorted = sorted(lrc_dict.keys())
    tick_lifespans = {}
    for i in range(len(ticks_sorted)):
        current_tick = ticks_sorted[i]
        if i < len(ticks_sorted) - 1:
            tick_lifespans[current_tick] = ticks_sorted[i+1] - current_tick
        else:
            tick_lifespans[current_tick] = CONFIG["LAST_LINE_DURATION"]
                            
    # 转换为指令字典
    tick_commands = {}
    bx, by, bz = CONFIG["BASE_COORD"]
    anim_t = CONFIG["ANIM_TICKS"]
    
    for tick, text_list in lrc_dict.items():
        life = tick_lifespans[tick]
        cmds = []
        
        # 核心修复2：多行分离处理
        for idx, text in enumerate(text_list):
            line_particles = []
            positions = text_to_particles(text, CONFIG["FONT_PATH"], CONFIG["FONT_SIZE"], idx)
            
            for px, py in positions:
                line_particles.append((bx + px, by + py, bz))
                
            if not line_particles:
                continue
                
            min_x = min(p[0] for p in line_particles)
            max_x = max(p[0] for p in line_particles)
            min_y = min(p[1] for p in line_particles)
            max_y = max(p[1] for p in line_particles)
            
            center_x = (min_x + max_x) / 2.0
            center_y = (min_y + max_y) / 2.0
            center_z = bz
            
            for fx, fy, fz in line_particles:
                vx = (fx - center_x) / anim_t
                vy = (fy - center_y) / anim_t
                
                expr = f"vx={vx:.4f}*(t<{anim_t});vy={vy:.4f}*(t<{anim_t});vz=0"
                cmd = f"particleex normal {CONFIG['PARTICLE_NAME']} {center_x:.3f} {center_y:.3f} {center_z:.3f} 1.0 1.0 1.0 1.0 240 0 0 0 0 0 0 1 {life} {expr} 1"
                cmds.append(cmd)
            
        if cmds:
            tick_commands[tick] = cmds
            
    return tick_commands, max_tick

def main():
    base_dir = CONFIG["NAMESPACE"]
    frames_dir = os.path.join(base_dir, "frames")
    groups_dir = os.path.join(base_dir, "groups")
    
    os.makedirs(frames_dir, exist_ok=True)
    os.makedirs(groups_dir, exist_ok=True)
    
    tick_commands, total_frames = parse_lrc(CONFIG["LRC_FILE"])
    if not tick_commands:
        print("⚠️ 没有成功生成任何歌词指令，请检查 LRC 格式。")
        return
        
    total_frames += CONFIG["LAST_LINE_DURATION"] + 20 
    
    print("🎬 正在写入多行并列影格 (frames)...")
    for frame, cmds in tick_commands.items():
        with open(os.path.join(frames_dir, f"f{frame}.mcfunction"), "w", encoding="utf-8") as f:
            f.write(f"# 多行歌词影格: {frame} tick\n")
            for c in cmds: 
                f.write(c + "\n")
                
    print("📦 正在建立二阶分组索引 (groups)...")
    groups_count = (total_frames - 1) // CONFIG["CHUNK_SIZE"] + 1
    for g in range(1, groups_count + 1):
        min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
        max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
        
        with open(os.path.join(groups_dir, f"g{g}.mcfunction"), "w", encoding="utf-8") as f:
            f.write(f"# Group {g} (Frames {min_f}-{max_f})\n")
            for frame in range(min_f, max_f + 1):
                if tick_commands.get(frame): 
                    f.write(f"execute @s[score_tick_min={frame},score_tick={frame}] ~ ~ ~ function {CONFIG['NAMESPACE']}:frames/f{frame}\n")
                    
    print("🔑 正在生成入口文件 (main.mcfunction)...")
    with open(os.path.join(base_dir, "main.mcfunction"), "w", encoding="utf-8") as f:
        f.write(f"# 游戏内循环执行此文件: /function {CONFIG['NAMESPACE']}:main\n")
        f.write("scoreboard players add @s tick 1\n\n")
        
        for g in range(1, groups_count + 1):
            min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
            max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
            f.write(f"execute @s[score_tick_min={min_f},score_tick={max_f}] ~ ~ ~ function {CONFIG['NAMESPACE']}:groups/g{g}\n")

    print(f"✨ 转换完成！1.12.2 中心放射动画修复版（含延迟功能）已就绪。")

if __name__ == "__main__":
    main()