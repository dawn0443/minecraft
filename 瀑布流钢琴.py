import math
import os
import random
import collections

try:
    import mido
except ImportError:
    print("❌ 缺少 mido 库，请在命令行执行: pip install mido")
    exit(1)

# ==========================================
# 🎛️ 全局调参主控台 (直线瀑布流 + 参数方程花朵)
# ==========================================
CONFIG = {
    "NAMESPACE": "test",           
    "CHUNK_SIZE": 100,             
    "FPS": 20,                     
    
    "MIDI_FILE": "12.mid",          
    
    # 琴键配置
    "WHITE_Y": 252,                
    "WHITE_Z_START": 0, "WHITE_Z_END": 13,
    "BLACK_Y1": 252, "BLACK_Y2": 253,         
    "BLACK_Z_START": 0, "BLACK_Z_END": 8,

    # 直线瀑布流专属配置
    "FALL_HEIGHT": 60.0,           
    "FLIGHT_TIME_SEC": 2.5,        

    # 旋转与花朵参数 (保留原味)
    "WING_FREQ_MIN": 0.03,         
    "WING_FREQ_MAX": 0.05, 
    "SPIN_SPEED_RATIO": 3.0,       

    # 拖尾参数 (保留原味)
    "TAIL_ENABLE": True,           
    "TAIL_SPACING": 0.5,          
    "TAIL_ROT_PER_BLOCK": 0.8,    
    "TAIL_RADIUS_MAX": 1.5,        
    "TAIL_MOVE_TIME_SEC": 0.5,     
    "TAIL_LIFESPAN_SEC": 5.0,      
}

# 琴键映射
OCTAVE_MAP = [
    {"is_black": False, "white_offset": 0}, {"is_black": True,  "white_offset": 0}, 
    {"is_black": False, "white_offset": 1}, {"is_black": True,  "white_offset": 1}, 
    {"is_black": False, "white_offset": 2}, {"is_black": False, "white_offset": 3}, 
    {"is_black": True,  "white_offset": 3}, {"is_black": False, "white_offset": 4}, 
    {"is_black": True,  "white_offset": 4}, {"is_black": False, "white_offset": 5}, 
    {"is_black": True,  "white_offset": 5}, {"is_black": False, "white_offset": 6}, 
]

def midi_note_to_coord(note):
    if not (21 <= note <= 108): return None
    if note == 21: return {"type": "white", "x1": -6, "x2": -4}
    if note == 22: return {"type": "black", "x1": -4, "x2": -3}
    base_note = note - 24
    octave, note_in_octave = base_note // 12, base_note % 12
    base_white_count = 2 + octave * 7
    info = OCTAVE_MAP[note_in_octave]
    current_white_idx = base_white_count + info["white_offset"]
    
    if not info["is_black"]:
        x1 = -6 + current_white_idx * 3
        return {"type": "white", "x1": x1, "x2": x1 + 2}
    else:
        x1 = -6 + current_white_idx * 3 + 2
        return {"type": "black", "x1": x1, "x2": x1 + 1}

# ==========================================
# 🧮 向量数学与字符串工具
# ==========================================
class Vec3:
    def __init__(self, x, y, z): self.x, self.y, self.z = x, y, z
    def __add__(self, o): return Vec3(self.x+o.x, self.y+o.y, self.z+o.z)
    def __sub__(self, o): return Vec3(self.x-o.x, self.y-o.y, self.z-o.z)
    def __mul__(self, s): return Vec3(self.x*s, self.y*s, self.z*s)
    def __neg__(self): return Vec3(-self.x, -self.y, -self.z)
    def length(self): return math.sqrt(self.x**2 + self.y**2 + self.z**2)
    def normalize(self):
        l = self.length()
        return Vec3(self.x/l, self.y/l, self.z/l) if l > 0 else Vec3(1,0,0)
    def cross(self, o): return Vec3(self.y*o.z - self.z*o.y, self.z*o.x - self.x*o.z, self.x*o.y - self.y*o.x)

def format_term(val):
    return f"+{val:.4f}" if val >= 0 else f"{val:.4f}"

# ==========================================
# 🌠 直线瀑布流实体类 (兼容原渲染逻辑)
# ==========================================
class FallingWaterfall:
    def __init__(self, impact_time, coord):
        self.T_launch = impact_time - CONFIG["FLIGHT_TIME_SEC"]
        self.T_impact = impact_time
        
        if coord["type"] == "white": tx, ty = coord["x1"] + 1.5, CONFIG["WHITE_Y"]
        else: tx, ty = coord["x1"] + 1.0, CONFIG["BLACK_Y1"] + 1.0
        tz = -0.5  
        
        # 定义起点(高空)与终点(琴键)
        self.P_target = Vec3(tx, ty, tz)
        self.P_start = Vec3(tx, ty + CONFIG["FALL_HEIGHT"], tz)
        self.L_total = CONFIG["FALL_HEIGHT"]
        
        # 兼容原版时间状态管理
        self.s = 0.0          
        self.prev_s = 0.0     
        self.v = self.L_total / CONFIG["FLIGHT_TIME_SEC"]
        self.dead = False
        
        # 兼容原版花朵相位
        self.wing_freq = random.uniform(CONFIG["WING_FREQ_MIN"], CONFIG["WING_FREQ_MAX"])
        self.wing_phase = random.uniform(0, 2*math.pi)
        self.base_scale = 1.0
        self.tail_phase = random.uniform(0, 2*math.pi)

    def get_state_at_s(self, target_s):
        # 线性插值坐标获取
        ratio = target_s / self.L_total if self.L_total > 0 else 1.0
        pos = self.P_start + (self.P_target - self.P_start) * ratio
        # 瀑布流恒定向下
        tangent = Vec3(0, -1.0, 0)
        return pos, tangent

    def update(self, t, dt):
        if t < self.T_launch: return False
        if t >= self.T_impact: 
            self.dead = True
            return False
            
        self.prev_s = self.s 
        progress = (t - self.T_launch) / CONFIG["FLIGHT_TIME_SEC"]
        self.s = progress * self.L_total
        
        # 驱动花朵旋转
        self.wing_phase += max(2.0, self.v) * dt * self.wing_freq
        return True

# ==========================================
# 🎨 原味参数渲染核心 (强制纯白 + 原语法)
# ==========================================
def render_entity(tick_commands, frame, t, dt, entity):
    pos, tangent = entity.get_state_at_s(entity.s)
    
    # 构建局部坐标系 (处理 F 垂直向下的情况)
    F = tangent
    UP = Vec3(0, 1, 0)
    R = UP.cross(F)
    if R.length() < 0.001: 
        R = Vec3(1, 0, 0) # 垂直下落时接管向量
    else: 
        R = R.normalize()
    U = F.cross(R).normalize()
    
    # ============ 强制纯白 ============
    r_c, g_c, b_c, a_col = 1.0, 1.0, 1.0, 1.0
    r_str, g_str, b_str, a_str = f"{r_c:.3f}", f"{g_c:.3f}", f"{b_c:.3f}", f"{a_col:.3f}"
    
    # 形变逻辑 (从平铺变成正脸)
    S_rem = entity.L_total - entity.s
    blend = max(0.0, min(1.0, 1.0 - (S_rem - 25.0) / 10.0))
    
    V1_start, V2_start = F, U
    V1_end, V2_end = Vec3(1, 0, 0), Vec3(0, 0, 1)
    
    A1 = (V1_start * (1.0 - blend) + V1_end * blend).normalize()
    A2 = (V2_start * (1.0 - blend) + V2_end * blend).normalize()
    
    theta = entity.wing_phase * CONFIG["SPIN_SPEED_RATIO"]
    Sc = math.cos(theta)
    Ss = math.sin(theta)
    scale = entity.base_scale * 0.8

    K_xA = ( A1.x * Sc + A2.x * Ss) * scale
    K_xB = (-A1.x * Ss + A2.x * Sc) * scale
    K_yA = ( A1.y * Sc + A2.y * Ss) * scale
    K_yB = (-A1.y * Ss + A2.y * Sc) * scale
    K_zA = ( A1.z * Sc + A2.z * Ss) * scale
    K_zB = (-A1.z * Ss + A2.z * Sc) * scale
    
    # 严格保留原表达式及乘号
    expr_A = "(cos(t)+sin(4*t))"
    expr_B = "(sin(t)+cos(4*t))"
    
    rx = f"{K_xA:.4f}*{expr_A}{format_term(K_xB)}*{expr_B}"
    ry = f"{K_yA:.4f}*{expr_A}{format_term(K_yB)}*{expr_B}"
    rz = f"{K_zA:.4f}*{expr_A}{format_term(K_zB)}*{expr_B}"
    pos_str = f"{pos.x:.3f} {pos.y:.3f} {pos.z:.3f}"
    
    # 1. 渲染参数花朵本体
    if pos.z <= 41.0:
        cmd_Flower = f"particleex parameter endRod {pos_str} {r_str} {g_str} {b_str} {a_str} 240 0 0 0 0 70 x={rx};y={ry};z={rz} 0.2 2"
        tick_commands[frame].append(cmd_Flower)

    # 2. 渲染带有物理初速度的拖尾
    if CONFIG["TAIL_ENABLE"]:
        spacing = CONFIG["TAIL_SPACING"]
        T_stop_ticks = CONFIG["TAIL_MOVE_TIME_SEC"] * 20.0
        V_rad_tick_mag = (CONFIG["TAIL_RADIUS_MAX"] / CONFIG["TAIL_MOVE_TIME_SEC"]) * 0.05
        
        first_emit_idx = math.ceil(entity.prev_s / spacing)
        last_emit_idx = math.floor(entity.s / spacing)
        
        for idx in range(first_emit_idx, last_emit_idx + 1):
            s_emit = idx * spacing 
            pos_emit, tang_emit = entity.get_state_at_s(s_emit)
            
            R_emit = UP.cross(tang_emit)
            if R_emit.length() < 0.001: R_emit = Vec3(1, 0, 0)
            else: R_emit = R_emit.normalize()
            U_emit = tang_emit.cross(R_emit).normalize()
            
            theta_emit = s_emit * CONFIG["TAIL_ROT_PER_BLOCK"] + entity.tail_phase
            dir1 = R_emit * math.cos(theta_emit) + U_emit * math.sin(theta_emit)
            dir2 = dir1 * -1.0
            
            v_rad1 = dir1 * V_rad_tick_mag
            v_rad2 = dir2 * V_rad_tick_mag
            
            fraction_ago = (entity.s - s_emit) / (entity.s - entity.prev_s) if entity.s > entity.prev_s else 0
            delta_tau = fraction_ago * dt
            tau_ticks = delta_tau * 20.0
            
            t_emit = t - delta_tau
            time_since_launch = t_emit - entity.T_launch
            
            fwd_fade_in = max(0.0, min(1.0, time_since_launch / 0.8)) 
            V_fwd_tick_mag = (entity.v * 0.05 * fwd_fade_in) * 0.05
            v_fwd = tang_emit * V_fwd_tick_mag
            
            rad_moved_ticks = min(tau_ticks, T_stop_ticks)
            fwd_moved_ticks = tau_ticks
            
            P_sp1 = pos_emit + v_rad1 * rad_moved_ticks + v_fwd * fwd_moved_ticks
            P_sp2 = pos_emit + v_rad2 * rad_moved_ticks + v_fwd * fwd_moved_ticks
            
            L_rem = (CONFIG["TAIL_LIFESPAN_SEC"] - delta_tau) * 20.0
            T_rad_rem = max(0.0, T_stop_ticks - tau_ticks)
            
            if L_rem > 0:
                L_rem_int = int(round(L_rem))
                p_str1 = f"{P_sp1.x:.3f} {P_sp1.y:.3f} {P_sp1.z:.3f}"
                p_str2 = f"{P_sp2.x:.3f} {P_sp2.y:.3f} {P_sp2.z:.3f}"
                
                # 重新启用原版合并速度语法
                vx1, vy1, vz1 = v_rad1.x + v_fwd.x, v_rad1.y + v_fwd.y, v_rad1.z + v_fwd.z
                vx2, vy2, vz2 = v_rad2.x + v_fwd.x, v_rad2.y + v_fwd.y, v_rad2.z + v_fwd.z
                
                v_str1 = f"{vx1:.4f} {vy1:.4f} {vz1:.4f}"
                v_str2 = f"{vx2:.4f} {vy2:.4f} {vz2:.4f}"
                
                t_end_str = f"{max(0.1, T_rad_rem):.2f}"
                
                # 继续保持纯白材质，发送粒子语法
                if P_sp1.z <= 41.0:
                    cmd_T1 = f"particleex parameter endRod {p_str1} {r_str} {g_str} {b_str} {a_str} 240 {v_str1} 0 {t_end_str} x=0;y=0;z=0 1 {L_rem_int}"
                    tick_commands[frame].append(cmd_T1)
                    
                if P_sp2.z <= 41.0:
                    cmd_T2 = f"particleex parameter endRod {p_str2} {r_str} {g_str} {b_str} {a_str} 240 {v_str2} 0 {t_end_str} x=0;y=0;z=0 1 {L_rem_int}"
                    tick_commands[frame].append(cmd_T2)

# ==========================================
# 🎹 流程控制
# ==========================================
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

def main():
    print("🚀 启动纯白瀑布流+参数花朵引擎...")
    raw_events = parse_midi_to_events()
    
    TOTAL_OFFSET = CONFIG["FLIGHT_TIME_SEC"] + 2.0 
    
    piano_commands_by_frame = collections.defaultdict(list)
    waterfalls = []
    
    for e in raw_events:
        e["time_sec"] += TOTAL_OFFSET
        mc_frame = int(round(e["time_sec"] * CONFIG["FPS"]))
        coord = e["coord"]
        
        is_on = (e["type"] == 'note_on' and e["velocity"] > 0)
        x1, x2 = coord["x1"], coord["x2"]
        
        if coord["type"] == "white":
            prefix = "" if is_on else "dim_"
            cmd_l = f"fill {x1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 5"
            cmd_m = f"fill {x1+1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x1+1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 6"
            cmd_r = f"fill {x2} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x2} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 1"
            piano_commands_by_frame[mc_frame].extend([cmd_l, cmd_m, cmd_r])
        else:
            block_material = "blockbuster:green 3" if is_on else "blockbuster:dim_green 7"
            cmd_b = f"fill {x1} {CONFIG['BLACK_Y1']} {CONFIG['BLACK_Z_START']} {x2} {CONFIG['BLACK_Y2']} {CONFIG['BLACK_Z_END']} {block_material}"
            piano_commands_by_frame[mc_frame].append(cmd_b)
            
        if is_on: waterfalls.append(FallingWaterfall(e["time_sec"], coord))

    total_frames = max(piano_commands_by_frame.keys()) + int(2.0 * CONFIG["FPS"])
    print(f"🎵 载入 {len(waterfalls)} 朵下落中的花朵。")

    dt = 1.0 / CONFIG["FPS"]
    tick_commands = collections.defaultdict(list)

    for frame in range(1, total_frames + 1):
        t = frame * dt
        if frame in piano_commands_by_frame:
            tick_commands[frame].extend(piano_commands_by_frame[frame])
            
        active_count = 0
        for wf in waterfalls:
            if not wf.dead and wf.update(t, dt):
                active_count += 1
                render_entity(tick_commands, frame, t, dt, wf)

        if frame % 200 == 0:
            print(f"  演算进度: {frame}/{total_frames} 帧 | 当前活跃瀑布: {active_count}")

    print("📁 开始打包底层索引...")
    base_dir = CONFIG["NAMESPACE"]  
    frames_dir = os.path.join(base_dir, "frames")
    groups_dir = os.path.join(base_dir, "groups")
    os.makedirs(frames_dir, exist_ok=True)
    os.makedirs(groups_dir, exist_ok=True)
    
    total_particle_block_cmds = 0
    total_framework_cmds = 0
    
    for frame, cmds in tick_commands.items():
        if not cmds: continue 
        total_particle_block_cmds += len(cmds)
        with open(os.path.join(frames_dir, f"f{frame}.mcfunction"), "w", encoding="utf-8") as f:
            for c in cmds: f.write(c + "\n")
            
    groups_count = (total_frames - 1) // CONFIG["CHUNK_SIZE"] + 1
    for g in range(1, groups_count + 1):
        min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
        max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
        with open(os.path.join(groups_dir, f"g{g}.mcfunction"), "w", encoding="utf-8") as f:
            for frame in range(min_f, max_f + 1):
                if tick_commands.get(frame): 
                    f.write(f"execute @s[score_tick_min={frame},score_tick={frame}] ~ ~ ~ function {CONFIG['NAMESPACE']}:frames/f{frame}\n")
                    total_framework_cmds += 1
                
    with open(os.path.join(base_dir, "main.mcfunction"), "w", encoding="utf-8") as f:
        f.write(f"# 游戏内循环执行此文件: /function {CONFIG['NAMESPACE']}:main\n")
        f.write("scoreboard players add @a tick 1\n\n")
        total_framework_cmds += 1
        
        for g in range(1, groups_count + 1):
            min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
            max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
            f.write(f"execute @a[score_tick_min={min_f},score_tick={max_f}] ~ ~ ~ function {CONFIG['NAMESPACE']}:groups/g{g}\n")
            total_framework_cmds += 1
            
        f.write(f"\nscoreboard players set @a[score_tick_min={total_frames + 1}] tick 1\n")
        total_framework_cmds += 1

    print(f"\n✅ 纯白参数方程花朵 + 瀑布流轨迹演算完毕！")

if __name__ == '__main__':
    main()