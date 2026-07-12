import math
import os
import collections

try:
    import mido
except ImportError:
    print("❌ 缺少 mido 库，请在命令行执行: pip install mido")
    exit(1)

# ==========================================
# 🎛️ 基础全局调参
# ==========================================
CONFIG = {
    "NAMESPACE": "test",           
    "CHUNK_SIZE": 100,             
    "FPS": 20,                     
    "MIDI_FILE": "1.mid",          
    
    # 琴键指令渲染坐标 (完全还原原版)
    "WHITE_Y": 252,                
    "WHITE_Z_START": 0, "WHITE_Z_END": 13,
    "BLACK_Y1": 252, "BLACK_Y2": 253,         
    "BLACK_Z_START": 0, "BLACK_Z_END": 8,
    
    # 跳跃动画参数
    "JUMP_HEIGHT_RATIO": 0.25, 
    "MIN_JUMP_HEIGHT": 1.2,    
    "TOTAL_OFFSET_SEC": 2.0,   # 统一延迟2秒，留给开场
}

OCTAVE_MAP = [
    {"is_black": False, "white_offset": 0}, {"is_black": True,  "white_offset": 0}, 
    {"is_black": False, "white_offset": 1}, {"is_black": True,  "white_offset": 1}, 
    {"is_black": False, "white_offset": 2}, {"is_black": False, "white_offset": 3}, 
    {"is_black": True,  "white_offset": 3}, {"is_black": False, "white_offset": 4}, 
    {"is_black": True,  "white_offset": 4}, {"is_black": False, "white_offset": 5}, 
    {"is_black": True,  "white_offset": 5}, {"is_black": False, "white_offset": 6}, 
]

class Vec3:
    def __init__(self, x, y, z): 
        self.x, self.y, self.z = float(x), float(y), float(z)

def midi_note_to_coord(note):
    """
    返回琴键的fill指令边界范围，以及完全对齐原代码花朵的“最前方且居中”消失点
    """
    if not (21 <= note <= 108): return None
    
    if note == 21: 
        return {"type": "white", "x1": -6, "x2": -4, "target_pos": Vec3(-6.0 + 1.5, CONFIG["WHITE_Y"], -0.5)}
    if note == 22: 
        return {"type": "black", "x1": -4, "x2": -3, "target_pos": Vec3(-4.0 + 1.0, CONFIG["BLACK_Y2"], -0.5)}
        
    base_note = note - 24
    octave, note_in_octave = base_note // 12, base_note % 12
    base_white_count = 2 + octave * 7
    info = OCTAVE_MAP[note_in_octave]
    current_white_idx = base_white_count + info["white_offset"]
    
    if not info["is_black"]:
        x1 = -6 + current_white_idx * 3
        return {
            "type": "white", "x1": x1, "x2": x1 + 2, 
            "target_pos": Vec3(x1 + 1.5, CONFIG["WHITE_Y"], -0.5)
        }
    else:
        x1 = -6 + current_white_idx * 3 + 2
        return {
            "type": "black", "x1": x1, "x2": x1 + 1, 
            "target_pos": Vec3(x1 + 1.0, CONFIG["BLACK_Y2"], -0.5)
        }

def get_jump_pos(p1, p2, progress):
    """真实的重力抛物线轨迹计算"""
    x = p1.x + (p2.x - p1.x) * progress
    z = p1.z + (p2.z - p1.z) * progress
    
    dx = p2.x - p1.x
    dz = p2.z - p1.z
    dist = math.sqrt(dx**2 + dz**2)
    
    height = max(CONFIG["MIN_JUMP_HEIGHT"], dist * CONFIG["JUMP_HEIGHT_RATIO"])
    base_y = p1.y + (p2.y - p1.y) * progress
    
    parabola_y = 4 * height * progress * (1.0 - progress)
    
    return x, base_y + parabola_y, z

class BlockTracker:
    def __init__(self, tag):
        self.tag = tag
        self.current_pitch = -1
        self.current_pos = None
        self.time_landed = 0.0

def main():
    print("🚀 开始解析 MIDI 并还原琴键动画与轨道隔离...")
    mid = mido.MidiFile(CONFIG["MIDI_FILE"])
    
    track_chords = collections.defaultdict(list)
    all_piano_events = [] 
    
    ticks_per_beat = mid.ticks_per_beat
    
    for track_idx, track in enumerate(mid.tracks):
        current_tempo = 500000
        current_abs_tick = 0
        current_seconds = 0.0
        raw_notes = []
        
        for msg in track:
            current_abs_tick += msg.time
            delta_tick = msg.time
            if delta_tick > 0:
                current_seconds += (delta_tick / ticks_per_beat) * (current_tempo / 1000000.0)
            
            if msg.type == 'set_tempo':
                current_tempo = msg.tempo
                continue
                
            if msg.type in ['note_on', 'note_off']:
                coord = midi_note_to_coord(msg.note)
                if not coord: continue
                
                is_on = (msg.type == 'note_on' and msg.velocity > 0)
                event_time = current_seconds + CONFIG["TOTAL_OFFSET_SEC"]
                
                all_piano_events.append({
                    "time_sec": event_time, 
                    "is_on": is_on, 
                    "coord": coord
                })
                
                if is_on:
                    raw_notes.append({"time_sec": event_time, "pitch": msg.note, "coord": coord})
        
        if not raw_notes:
            continue
            
        # 聚合和弦
        chords = []
        current_chord = []
        chord_time = raw_notes[0]["time_sec"]
        
        for n in raw_notes:
            if n["time_sec"] - chord_time < 0.05:
                current_chord.append(n)
            else:
                current_chord.sort(key=lambda x: x["pitch"], reverse=True) 
                chords.append({"time_sec": chord_time, "notes": current_chord})
                current_chord = [n]
                chord_time = n["time_sec"]
        if current_chord:
            current_chord.sort(key=lambda x: x["pitch"], reverse=True)
            chords.append({"time_sec": chord_time, "notes": current_chord})
            
        track_chords[track_idx] = chords

    print("🎹 正在生成琴键按下反馈与方块连续跳跃网...")
    
    tick_commands = collections.defaultdict(list)
    summon_commands = []
    global_a_counter = 1 
    
    # ==========================
    # 1. 生成琴键按下与抬起的指令
    # ==========================
    for event in all_piano_events:
        mc_frame = int(round(event["time_sec"] * CONFIG["FPS"]))
        coord = event["coord"]
        is_on = event["is_on"]
        x1, x2 = coord["x1"], coord["x2"]
        
        if coord["type"] == "white":
            prefix = "" if is_on else "dim_"
            cmd_l = f"fill {x1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 5"
            cmd_m = f"fill {x1+1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x1+1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 6"
            cmd_r = f"fill {x2} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x2} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 1"
            tick_commands[mc_frame].extend([cmd_l, cmd_m, cmd_r])
        else:
            block_material = "blockbuster:green 3" if is_on else "blockbuster:dim_green 7"
            cmd_b = f"fill {x1} {CONFIG['BLACK_Y1']} {CONFIG['BLACK_Z_START']} {x2} {CONFIG['BLACK_Y2']} {CONFIG['BLACK_Z_END']} {block_material}"
            tick_commands[mc_frame].append(cmd_b)

    # ==========================
    # 2. 生成多轨道方块跳跃与追逐指令
    # ==========================
    for track_idx, chords in track_chords.items():
        max_concurrency = max(len(c["notes"]) for c in chords)
        print(f"  - 轨道 {track_idx}: 生成 {max_concurrency} 个方块 (统一使用 blockbuster:green 6b)")
        
        blocks = []
        for _ in range(max_concurrency):
            blocks.append(BlockTracker(f"a{global_a_counter}"))
            global_a_counter += 1
        
        for chord_idx, chord in enumerate(chords):
            T_chord = chord["time_sec"]
            chord_notes = chord["notes"]
            
            if chord_idx == 0:
                for i, b in enumerate(blocks):
                    target_note = chord_notes[min(i, len(chord_notes) - 1)]
                    b.current_pitch = target_note["pitch"]
                    b.current_pos = target_note["coord"]["target_pos"]
                    b.time_landed = T_chord
                    
                    pos = b.current_pos
                    # 严格使用你提供的单一材质
                    nbt = f'{{Tags:["{b.tag}"],Invulnerable:1b,PersistenceRequired:1b,NoGravity:1b,Invisible:1b,ShowArms:1b,Rotation:[0f],Pose:{{Head:[0f,0f,0f],Body:[0f,0f,0f],LeftArm:[0f,0f,0f],RightArm:[0f,0f,0f],LeftLeg:[0f,0f,0f],RightLeg:[0f,0f,0f]}},Passengers:[{{id:"minecraft:falling_block",Tags:["aa"],Time:-2147483648,Block:"blockbuster:green",Data:6b}}]}}'
                    summon_cmd = f"summon minecraft:armor_stand {pos.x:.3f} {pos.y:.3f} {pos.z:.3f} {nbt}"
                    summon_commands.append(summon_cmd)
                continue
                
            sorted_blocks = sorted(blocks, key=lambda b: b.current_pitch, reverse=True)
            
            for i, b in enumerate(sorted_blocks):
                target_note = chord_notes[min(i, len(chord_notes) - 1)]
                start_pos = b.current_pos
                target_pos = target_note["coord"]["target_pos"]
                
                time_avail = T_chord - b.time_landed
                jump_duration = max(0.05, time_avail) 
                
                jump_start_t = T_chord - jump_duration
                start_tick = int(jump_start_t * CONFIG["FPS"])
                end_tick = int(T_chord * CONFIG["FPS"])
                
                for tick in range(start_tick, end_tick + 1):
                    progress = 1.0 if start_tick == end_tick else (tick - start_tick) / (end_tick - start_tick)
                    x, y, z = get_jump_pos(start_pos, target_pos, progress)
                    cmd = f"tp @e[type=armor_stand,tag={b.tag},c=1] {x:.3f} {y:.3f} {z:.3f}"
                    tick_commands[tick].append(cmd)
                
                b.current_pitch = target_note["pitch"]
                b.current_pos = target_pos
                b.time_landed = T_chord

    print("📁 开始打包输出 (文件结构保持原样)...")
    base_dir = CONFIG["NAMESPACE"]  
    frames_dir = os.path.join(base_dir, "frames")
    groups_dir = os.path.join(base_dir, "groups")
    os.makedirs(frames_dir, exist_ok=True)
    os.makedirs(groups_dir, exist_ok=True)
    
    total_frames = max(tick_commands.keys()) + 20 if tick_commands else 100
    
    for frame, cmds in tick_commands.items():
        if not cmds: continue
        with open(os.path.join(frames_dir, f"f{frame}.mcfunction"), "w", encoding="utf-8") as f:
            for c in cmds: f.write(c + "\n")
            
    with open(os.path.join(base_dir, "init.mcfunction"), "w", encoding="utf-8") as f:
        f.write("# 初始化生成所有的连跳方块\n")
        for i in range(1, global_a_counter):
            f.write(f"kill @e[type=armor_stand,tag=a{i}]\n")
        f.write("\n")
        for c in summon_commands: f.write(c + "\n")
        f.write("\nscoreboard objectives add tick dummy\n")
        f.write("scoreboard players set @a tick 0\n")

    groups_count = (total_frames - 1) // CONFIG["CHUNK_SIZE"] + 1
    for g in range(1, groups_count + 1):
        min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
        max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
        with open(os.path.join(groups_dir, f"g{g}.mcfunction"), "w", encoding="utf-8") as f:
            for frame in range(min_f, max_f + 1):
                if tick_commands.get(frame): 
                    f.write(f"execute @s[score_tick_min={frame},score_tick={frame}] ~ ~ ~ function {CONFIG['NAMESPACE']}:frames/f{frame}\n")
                
    with open(os.path.join(base_dir, "main.mcfunction"), "w", encoding="utf-8") as f:
        f.write(f"# 高频/循环执行\n")
        f.write("scoreboard players add @a tick 1\n\n")
        
        for g in range(1, groups_count + 1):
            min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
            max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
            f.write(f"execute @a[score_tick_min={min_f},score_tick={max_f}] ~ ~ ~ function {CONFIG['NAMESPACE']}:groups/g{g}\n")
            
        f.write(f"\nscoreboard players set @a[score_tick_min={total_frames + 1}] tick 1\n")

    print("✅ 全部修正完毕！")

if __name__ == '__main__':
    main()