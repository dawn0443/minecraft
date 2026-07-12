import math
import os
import random
import colorsys
import collections

try:
    import mido
except ImportError:
    print("❌ 缺少 mido 库，请在命令行执行: pip install mido")
    exit(1)

# ==========================================
# 🎛️ 终极全局调参主控台 (1.12.2 绝对空域弧长版)
# ==========================================
CONFIG = {
    # --- 1. 基础输出设置 ---
    "NAMESPACE": "test",           
    "CHUNK_SIZE": 100,             
    "FPS": 20,                     
    
    # --- 2. 空间与坐标映射 ---
    "MC_FIREWORK_CENTER": (69.0, 304.0, -54.0), 
    
    # --- 3. 弹幕与物理设定 ---
    "BATCH_SIZE": 80,              
    "BURST_RADIUS_MIN": 60.0,      
    "BURST_RADIUS_MAX": 80.0,      
    "AIR_DRAG_K": 3.5,            
    "GUIDANCE_GAIN": 4.5,          

    # --- 4. 纯净美学配色 ---
    "THEME_HUE_MAIN": 210,         
    "THEME_HUE_SPREAD": 20,        

    # --- 5. 蝴蝶形态 ---
    "BOID_SCALE_MIN": 0.8,         
    "BOID_SCALE_MAX": 1.5,         
    "WING_FREQ_MIN": 0.03,         
    "WING_FREQ_MAX": 0.05,         

    # --- 6. 钢琴与 MIDI ---
    "MIDI_FILE": "1.mid",          
    "WHITE_Y": 252,                
    "WHITE_Z_START": 0, "WHITE_Z_END": 13,
    "BLACK_Y_START": 253, "BLACK_Y_END": 254, 
    "BLACK_Z_START": 0, "BLACK_Z_END": 8,

    # --- 7. 双螺旋尾迹设定 (绝对弧长版) ---
    "TAIL_ENABLE": True,           
    "TAIL_SPACING": 0.7,          # 空间发射间距：每隔多少格强制发射一次粒子 (控制均匀度)
    "TAIL_ROT_PER_BLOCK": 1.28,    # 空间旋转频率：每前进1格，尾迹旋转的弧度 (6.28 = 前进1格转1整圈)
    "TAIL_RADIUS_MAX": 1.2,        # 尾迹直到消散时的最大半径 (格)
    "TAIL_MOVE_TIME_SEC": 0.5,     # 【新增】运动时间：粒子散开耗时，此后悬停 (秒)
    "TAIL_LIFESPAN_SEC": 5.0,      # 尾迹存活总时间 (秒)
}

BASE_EQ = "(2.718^cos(t)-2*cos(4*t)-(sin(t/12))^5)"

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

def bezier3(p0, p1, p2, p3, t):
    u = 1 - t
    return p0*(u**3) + p1*(3*t*u**2) + p2*(3*t**2*u) + p3*(t**3)

class GuidedButterfly:
    def __init__(self, t_launch, event):
        self.T_launch = t_launch
        self.T_impact = event["time_sec"]
        tc = event["coord"]
        tx = (tc["x1"] + tc.get("x2", tc["x1"])) / 2.0
        if tc["type"] == "white":
            ty, tz = CONFIG["WHITE_Y"], (CONFIG["WHITE_Z_START"] + CONFIG["WHITE_Z_END"]) / 2.0
        else:
            ty, tz = CONFIG["BLACK_Y_START"], (CONFIG["BLACK_Z_START"] + CONFIG["BLACK_Z_END"]) / 2.0
            
        self.P_target = Vec3(tx, ty, tz)
        self.P_start = Vec3(*CONFIG["MC_FIREWORK_CENTER"])
        self.lut, self.L1, self.L_total = self._build_track()
        
        self.k = CONFIG["AIR_DRAG_K"]
        self.V0 = (self.L1 * self.k) / (1.0 - math.exp(-0.5 * self.k))
        self.a_drag_end = -self.k * self.V0 * math.exp(-0.5 * self.k)
        
        self.s = 0.0          
        self.prev_s = 0.0     
        self.v = self.V0      
        self.active = False
        self.dead = False
        
        spread = random.uniform(-CONFIG["THEME_HUE_SPREAD"], CONFIG["THEME_HUE_SPREAD"])
        self.base_hue = (CONFIG["THEME_HUE_MAIN"] + spread) % 360
        self.wing_freq = random.uniform(CONFIG["WING_FREQ_MIN"], CONFIG["WING_FREQ_MAX"])
        self.wing_phase = random.uniform(0, 2*math.pi)
        self.base_scale = random.uniform(CONFIG["BOID_SCALE_MIN"], CONFIG["BOID_SCALE_MAX"])
        self.tail_phase = random.uniform(0, 2*math.pi)
        
    def _build_track(self):
        dy = random.uniform(-1.0, 1.0)
        r_xz = math.sqrt(1.0 - dy**2)
        d_theta = random.uniform(0, 2 * math.pi)
        dx = r_xz * math.cos(d_theta)
        dz = r_xz * math.sin(d_theta)
        D = Vec3(dx, dy, dz)

        R = random.uniform(CONFIG["BURST_RADIUS_MIN"], CONFIG["BURST_RADIUS_MAX"])
        P0 = self.P_start
        P1 = P0 + D * (R * 0.3)
        P2 = P0 + D * (R * 0.7) + Vec3(random.uniform(-3,3), random.uniform(-3,3), random.uniform(-3,3))
        P3 = P0 + D * R

        B0 = P3
        T_burst = (P3 - P2).normalize() 
        dist_to_target = (self.P_target - P3).length()
        
        extend_factor = random.uniform(1.2, 2.5) 
        
        # 【极简修复曲率】：直接利用第一段末端的切线 T_burst 延伸出 B1，删掉生硬的 Y 轴突变
        B1 = B0 + T_burst * (dist_to_target * extend_factor)
        
        side_vec = T_burst.cross(Vec3(0, 1, 0))
        if side_vec.length() < 0.01: side_vec = Vec3(1, 0, 0)
        side_vec = side_vec.normalize()
        drift_mag = random.uniform(-1.0, 1.0) * dist_to_target * 1.5 
        drift = side_vec * drift_mag
        
        B2 = self.P_target + Vec3(0, max(80.0, dist_to_target * 1.2), 0) + drift
        B3 = self.P_target

        samples = []
        S_cum = 0.0
        prev_pt = P0
        for i in range(1, 101):
            pt = bezier3(P0, P1, P2, P3, i / 100.0)
            S_cum += (pt - prev_pt).length()
            if i == 1: tangent = (pt - prev_pt).normalize()
            else: tangent = (pt - samples[-1][1]).normalize()
            samples.append((S_cum, pt, tangent))
            prev_pt = pt
        L1 = S_cum

        for i in range(1, 301):
            pt = bezier3(B0, B1, B2, B3, i / 300.0)
            S_cum += (pt - prev_pt).length()
            tangent = (pt - samples[-1][1]).normalize()
            samples.append((S_cum, pt, tangent))
            prev_pt = pt
            
        samples.insert(0, (0.0, P0, (P1-P0).normalize()))
        return samples, L1, S_cum

    def get_state_at_s(self, target_s):
        low, high = 0, len(self.lut) - 1
        while low <= high:
            mid = (low + high) // 2
            if self.lut[mid][0] < target_s: low = mid + 1
            elif self.lut[mid][0] > target_s: high = mid - 1
            else: return self.lut[mid][1], self.lut[mid][2]
            
        if high < 0: return self.lut[0][1], self.lut[0][2]
        if low >= len(self.lut): return self.lut[-1][1], self.lut[-1][2]

        s1, p1, t1 = self.lut[high]
        s2, p2, t2 = self.lut[low]
        ratio = (target_s - s1) / (s2 - s1) if s2 != s1 else 0
        pos = p1 + (p2 - p1) * ratio
        tangent = (t1 + (t2 - t1) * ratio).normalize()
        return pos, tangent

    def update(self, t, dt):
        if t < self.T_launch: return False
        if t >= self.T_impact: 
            self.dead = True
            return False
            
        self.prev_s = self.s 
        time_active = t - self.T_launch
        
        if time_active <= 0.5:
            self.s = (self.V0 / self.k) * (1 - math.exp(-self.k * time_active))
            self.v = self.V0 * math.exp(-self.k * time_active)
        else:
            T_rem = self.T_impact - t
            S_rem = self.L_total - self.s
            if T_rem > dt:
                V_req = S_rem / T_rem 
                A_cmd = CONFIG["GUIDANCE_GAIN"] * (V_req - self.v) / T_rem
                blend_progress = min(1.0, (time_active - 0.5) / 1.5)
                ease_blend = blend_progress * blend_progress * (3 - 2 * blend_progress)
                
                current_a = self.a_drag_end * (1.0 - ease_blend) + A_cmd * ease_blend
                self.v += current_a * dt
                self.v = max(2.5, self.v) 
                self.s += self.v * dt
            else:
                self.s = self.L_total

        self.s = min(self.s, self.L_total)
        self.wing_phase += max(2.0, self.v) * dt * self.wing_freq
        return True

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
    print("🚀 启动 C2 级时空制导引擎 (绝对空域匀称+精准悬停版)...")
    raw_events = parse_midi_to_events()
    TIME_OFFSET = 4.5
    piano_commands_by_frame = collections.defaultdict(list)
    note_on_events = []
    
    for e in raw_events:
        e["time_sec"] += TIME_OFFSET
        mc_frame = int(round(e["time_sec"] * CONFIG["FPS"]))
        coord = e["coord"]
        is_on = (e["type"] == 'note_on' and e["velocity"] > 0)
        prefix = "" if is_on else "dim_"
        
        x1, x2 = coord["x1"], coord["x2"]
        if coord["type"] == "white":
            cmd_l = f"fill {x1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 5"
            cmd_m = f"fill {x1+1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x1+1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 6"
            cmd_r = f"fill {x2} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x2} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 1"
            piano_commands_by_frame[mc_frame].extend([cmd_l, cmd_m, cmd_r])
        else:
            cmd_b = f"fill {x1} {CONFIG['BLACK_Y_START']} {CONFIG['BLACK_Z_START']} {x2} {CONFIG['BLACK_Y_END']} {CONFIG['BLACK_Z_END']} blockbuster:{prefix}green 7"
            piano_commands_by_frame[mc_frame].append(cmd_b)
        if is_on: note_on_events.append(e)

    butterflies = []
    bz = CONFIG["BATCH_SIZE"]
    for i in range(0, len(note_on_events), bz):
        batch = note_on_events[i:i+bz]
        t_launch = batch[0]["time_sec"] - TIME_OFFSET 
        for e in batch: butterflies.append(GuidedButterfly(t_launch, e))
            
    total_frames = max(piano_commands_by_frame.keys()) + int(2.0 * CONFIG["FPS"])
    print(f"🎵 载入 {len(note_on_events)} 个有效音符。生成 {len(butterflies)} 枚制导实体。")

    dt = 1.0 / CONFIG["FPS"]
    tick_commands = collections.defaultdict(list)

    for frame in range(1, total_frames + 1):
        t = frame * dt
        if frame in piano_commands_by_frame:
            tick_commands[frame].extend(piano_commands_by_frame[frame])
            
        active_count = 0
        for b in butterflies:
            if b.dead: continue
            is_active = b.update(t, dt)
            if not is_active: continue
            active_count += 1
            
            pos, tangent = b.get_state_at_s(b.s)
            F = tangent
            UP = Vec3(0, 1, 0)
            R = UP.cross(F)
            if R.length() < 0.001: R = Vec3(1, 0, 0)
            else: R.normalize()
            U = F.cross(R).normalize()
            
            time_to_impact = max(0, b.T_impact - t)
            if time_to_impact > 2.0: s_col, v_col, a_col = 0.90, 1.00, 1.0
            else:
                progress = 1.0 - (time_to_impact / 2.0)
                s_col = max(0.1, 0.90 - progress * 0.8)
                v_col = 1.00
                a_col = max(0.0, 1.0 - progress * 0.2)
                
            hue = (b.base_hue + math.sin(t * 1.5 + b.wing_phase) * 8) % 360 / 360.0
            r_c, g_c, b_c = colorsys.hsv_to_rgb(hue, s_col, v_col)
            r_str, g_str, b_str, a_str = f"{r_c:.3f}", f"{g_c:.3f}", f"{b_c:.3f}", f"{a_col:.3f}"
            
            theta = b.wing_phase
            C_xx_R, C_xz_R = R.x*math.cos(theta) + U.x*math.sin(theta), F.x
            C_yx_R, C_yz_R = R.y*math.cos(theta) + U.y*math.sin(theta), F.y
            C_zx_R, C_zz_R = R.z*math.cos(theta) + U.z*math.sin(theta), F.z
            C_xx_L, C_xz_L = R.x*math.cos(theta) - U.x*math.sin(theta), F.x
            C_yx_L, C_yz_L = R.y*math.cos(theta) - U.y*math.sin(theta), F.y
            C_zx_L, C_zz_L = R.z*math.cos(theta) - U.z*math.sin(theta), F.z

            def build_expr(C_x, C_z, scale):
                return f"({C_x * scale:.3f}*sin(t)+{C_z * scale:.3f}*cos(t))*{BASE_EQ}"

            k_x, k_z = 0.177 * b.base_scale, 0.25 * b.base_scale
            rx, ry, rz = build_expr(C_xx_R, C_xz_R, k_x), build_expr(C_yx_R, C_yz_R, k_x), build_expr(C_zx_R, C_zz_R, k_z)
            lx, ly, lz = build_expr(C_xx_L, C_xz_L, k_x), build_expr(C_yx_L, C_yz_L, k_x), build_expr(C_zx_L, C_zz_L, k_z)

            hide_R = f"y=y+(sin(t)*{BASE_EQ}<0)*10000"
            hide_L = f"y=y+(sin(t)*{BASE_EQ}>0)*10000"
            pos_str = f"{pos.x:.3f} {pos.y:.3f} {pos.z:.3f}"
            
            cmd_R = f"particleex parameter endRod {pos_str} {r_str} {g_str} {b_str} {a_str} 240 0 0 0 0 75 x={rx};z={rz};y={ry};{hide_R} 0.2 2"
            cmd_L = f"particleex parameter endRod {pos_str} {r_str} {g_str} {b_str} {a_str} 240 0 0 0 0 75 x={lx};z={lz};y={ly};{hide_L} 0.2 2"
            tick_commands[frame].extend([cmd_R, cmd_L])

            # --- 2. 尾迹生成 (完美融合 t<N 悬停表达式) ---
            if CONFIG["TAIL_ENABLE"]:
                spacing = CONFIG["TAIL_SPACING"]
                # 计算出必须的运动速度 (格/秒)
                tail_speed_bps = CONFIG["TAIL_RADIUS_MAX"] / CONFIG["TAIL_MOVE_TIME_SEC"]
                
                first_emit_idx = math.ceil(b.prev_s / spacing)
                last_emit_idx = math.floor(b.s / spacing)
                
                for idx in range(first_emit_idx, last_emit_idx + 1):
                    s_emit = idx * spacing 
                    
                    pos_emit, tang_emit = b.get_state_at_s(s_emit)
                    
                    R_emit = UP.cross(tang_emit)
                    if R_emit.length() < 0.001: R_emit = Vec3(1, 0, 0)
                    else: R_emit = R_emit.normalize()
                    U_emit = tang_emit.cross(R_emit).normalize()
                    
                    theta_emit = s_emit * CONFIG["TAIL_ROT_PER_BLOCK"] + b.tail_phase
                    
                    dir1 = R_emit * math.cos(theta_emit) + U_emit * math.sin(theta_emit)
                    dir2 = dir1 * -1.0
                    
                    v_r1 = dir1 * tail_speed_bps
                    v_r2 = dir2 * tail_speed_bps
                    
                    fraction_ago = (b.s - s_emit) / (b.s - b.prev_s) if b.s > b.prev_s else 0
                    delta_tau = fraction_ago * dt
                    
                    P_sp1 = pos_emit + v_r1 * delta_tau
                    P_sp2 = pos_emit + v_r2 * delta_tau
                    
                    L_rem = (CONFIG["TAIL_LIFESPAN_SEC"] - delta_tau) * 20.0
                    
                    # 【核心】计算粒子在指令表达式里还能继续移动的 Tick 数
                    T_stop_ticks = max(0.0, (CONFIG["TAIL_MOVE_TIME_SEC"] - delta_tau) * 20.0)
                    
                    t_emit = t - delta_tau
                    hue_emit = (b.base_hue + math.sin(t_emit * 1.5 + b.wing_phase) * 8) % 360 / 360.0
                    r_e, g_e, b_e = colorsys.hsv_to_rgb(hue_emit, s_col, v_col)
                    re_str, ge_str, be_str = f"{r_e:.3f}", f"{g_e:.3f}", f"{b_e:.3f}"
                    
                    if L_rem > 0:
                        L_rem_int = int(round(L_rem))
                        p_str1 = f"{P_sp1.x:.3f} {P_sp1.y:.3f} {P_sp1.z:.3f}"
                        p_str2 = f"{P_sp2.x:.3f} {P_sp2.y:.3f} {P_sp2.z:.3f}"
                        
                        v_tick1 = v_r1 * 0.05 
                        v_tick2 = v_r2 * 0.05
                        
                        # 【采用逻辑布尔门】：严格遵循你提供的 vx=V*(t<N) 方式
                        expr1 = f"vx={v_tick1.x:.4f}*(t<{T_stop_ticks:.2f});vy={v_tick1.y:.4f}*(t<{T_stop_ticks:.2f});vz={v_tick1.z:.4f}*(t<{T_stop_ticks:.2f})"
                        expr2 = f"vx={v_tick2.x:.4f}*(t<{T_stop_ticks:.2f});vy={v_tick2.y:.4f}*(t<{T_stop_ticks:.2f});vz={v_tick2.z:.4f}*(t<{T_stop_ticks:.2f})"
                        
                        cmd_T1 = f"particleex normal endRod {p_str1} {re_str} {ge_str} {be_str} {a_str} 240 0 0 0 0 0 0 1 {L_rem_int} {expr1} 1"
                        cmd_T2 = f"particleex normal endRod {p_str2} {re_str} {ge_str} {be_str} {a_str} 240 0 0 0 0 0 0 1 {L_rem_int} {expr2} 1"
                        
                        tick_commands[frame].extend([cmd_T1, cmd_T2])

        if frame % 200 == 0:
            print(f"  演算进度: {frame}/{total_frames} 帧 | 滞空蝴蝶: {active_count} 只")

    print("📁 开始打包底层索引...")
    base_dir = CONFIG["NAMESPACE"]  
    frames_dir = os.path.join(base_dir, "frames")
    groups_dir = os.path.join(base_dir, "groups")
    os.makedirs(frames_dir, exist_ok=True)
    os.makedirs(groups_dir, exist_ok=True)
    
    for frame, cmds in tick_commands.items():
        if not cmds: continue 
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
                
    with open(os.path.join(base_dir, "main.mcfunction"), "w", encoding="utf-8") as f:
        f.write(f"# 游戏内循环执行此文件: /function {CONFIG['NAMESPACE']}:main\n")
        f.write("scoreboard players add @a tick 1\n\n")
        for g in range(1, groups_count + 1):
            min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
            max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
            f.write(f"execute @a[score_tick_min={min_f},score_tick={max_f}] ~ ~ ~ function {CONFIG['NAMESPACE']}:groups/g{g}\n")
        f.write(f"\nscoreboard players set @a[score_tick_min={total_frames + 1}] tick 1\n")

    print(f"✅ 绝对空间连续螺旋演算完毕！")

if __name__ == '__main__':
    main()