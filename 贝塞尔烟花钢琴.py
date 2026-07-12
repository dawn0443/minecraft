import os
import re
import math
import random
import colorsys
import collections

# ==========================================
# 📦 依赖库检查
# ==========================================
try:
    import mido
except ImportError:
    print("❌ 缺少 mido 库，请在命令行执行: pip install mido")
    exit(1)

try:
    from PIL import Image, ImageFont, ImageDraw
except ImportError:
    print("❌ 缺少 Pillow 库，请在命令行执行: pip install Pillow")
    exit(1)

# ==========================================
# 🎛️ 终极全局调参主控台 (烟花 + 歌词整合版)
# ==========================================
CONFIG = {
    "NAMESPACE": "test",           
    "CHUNK_SIZE": 100,             
    "FPS": 20,                     
    
    # ------------------
    # 🎤 歌词专属设定
    # ------------------
    "LRC_FILE": "1.lrc",             # LRC歌词文件路径
    "FONT_PATH": "zpix.ttf",         # 字体文件路径
    "FONT_SIZE": 16,                 # 字体大小
    "LRC_DELAY_TICKS": 0,            # 🌟 歌词的微调延迟（基础飞行偏移已自动计算，此处仅作额外微调）
    "LAST_LINE_DURATION": 100,       # 最后一句歌词的默认存活时间（单位：Tick）
    "ANIM_TICKS": 10,                # 动画持续时间（10 Tick = 0.5秒）
    "LRC_PARTICLE": "endRod",        # 歌词粒子名
    "SPACING_X": 0.5,                # 字符间距比例
    "LINE_SPACING_Y": 3.6,           # 多行歌词之间的行距（单位：Minecraft米）
    "PIXEL_SCALE": 0.15,             # 粒子缩放精细度
    "BASE_COORD": (49.0, 258.0, -2.0), # 第一行歌词的基准坐标 (X, Y, Z)

    # ------------------
    # 🎇 烟花与弹幕设定
    # ------------------
    "MC_FIREWORK_CENTER": (69.0, 318.0, -54.0), 
    "BATCH_SIZE": 45,              
    "BURST_RADIUS_MIN": 100.0,      
    "BURST_RADIUS_MAX": 120.0,      
    "AIR_DRAG_K": 1.2,            
    "GUIDANCE_GAIN": 4.5,          

    # --- 实体形态基础缩放与自旋 ---
    "BOID_SCALE_MIN": 1.0,         
    "BOID_SCALE_MAX": 1.5,         
    "WING_FREQ_MIN": 0.03,         
    "WING_FREQ_MAX": 0.05, 
    "SPIN_SPEED_RATIO": 3.0,       

    # --- 钢琴与 MIDI ---
    "MIDI_FILE": "2.mid",          
    "WHITE_Y": 252,                
    "WHITE_Z_START": 0, "WHITE_Z_END": 13,
    "BLACK_Y1": 252, "BLACK_Y2": 253,         
    "BLACK_Z_START": 0, "BLACK_Z_END": 8,

    # --- 双螺旋尾迹设定 ---
    "TAIL_ENABLE": True,           
    "TAIL_SPACING": 0.7,          
    "TAIL_ROT_PER_BLOCK": 0.8,    
    "TAIL_RADIUS_MAX": 1.0,        
    "TAIL_MOVE_TIME_SEC": 0.5,     
    "TAIL_LIFESPAN_SEC": 5.0,      
}

# ==========================================
# 🎨 烟花：高定加权配色方案
# ==========================================
HAUTE_COUTURE_THEMES = [
    {
        "name": "皇室黑金 (Royal Gold)",
        "pool": [
            {"weight": 60, "hue_min": 40, "hue_max": 50, "s": 0.95, "v": 1.0},
            {"weight": 25, "hue_min": 350, "hue_max": 10, "s": 0.95, "v": 0.8},
            {"weight": 15, "hue_min": 0, "hue_max": 0, "s": 0.0, "v": 1.0}
        ]
    },
    {
        "name": "赛博幻梦 (Cyber Neon)",
        "pool": [
            {"weight": 55, "hue_min": 300, "hue_max": 330, "s": 0.90, "v": 1.0},
            {"weight": 30, "hue_min": 180, "hue_max": 200, "s": 0.90, "v": 1.0},
            {"weight": 15, "hue_min": 120, "hue_max": 140, "s": 0.95, "v": 1.0}
        ]
    },
    {
        "name": "冰火交响 (Ice & Fire)",
        "pool": [
            {"weight": 45, "hue_min": 350, "hue_max": 10, "s": 0.95, "v": 1.0},
            {"weight": 45, "hue_min": 210, "hue_max": 230, "s": 0.90, "v": 1.0},
            {"weight": 10, "hue_min": 40, "hue_max": 50, "s": 0.95, "v": 1.0}
        ]
    },
    {
        "name": "翠绿星尘 (Emerald Dust)",
        "pool": [
            {"weight": 60, "hue_min": 130, "hue_max": 150, "s": 0.90, "v": 1.0},
            {"weight": 30, "hue_min": 160, "hue_max": 180, "s": 0.85, "v": 1.0},
            {"weight": 10, "hue_min": 0, "hue_max": 0, "s": 0.0, "v": 1.0}
        ]
    }
]

def pick_color_from_theme(theme):
    total_weight = sum(item["weight"] for item in theme["pool"])
    r = random.uniform(0, total_weight)
    cum = 0
    for item in theme["pool"]:
        cum += item["weight"]
        if r <= cum:
            if item["hue_max"] < item["hue_min"]: 
                h = random.choice([random.uniform(item["hue_min"], 360), random.uniform(0, item["hue_max"])])
            else:
                h = random.uniform(item["hue_min"], item["hue_max"])
            return h, item["s"], item["v"]
    return 0.0, 0.0, 1.0

# ==========================================
# 🎹 烟花：MIDI 与空间向量映射
# ==========================================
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

def format_term(val):
    return f"+{val:.4f}" if val >= 0 else f"{val:.4f}"

# ==========================================
# 🌸 烟花：实体控制类
# ==========================================
class WhiteGuideFlower:
    def __init__(self, t_burst_time, P_target_burst):
        self.T_launch = t_burst_time - 3.0
        self.T_impact = t_burst_time
        
        self.P0 = Vec3(-19.0, 276.0, 33.0)
        self.P3 = P_target_burst 
        
        height_boost = Vec3(0, 30.0, 0) 
        self.P1 = self.P0 + (self.P3 - self.P0) * 0.33 + height_boost
        self.P2 = self.P0 + (self.P3 - self.P0) * 0.66 + height_boost
        
        self.base_scale = 1.0
        self.wing_phase = random.uniform(0, 2*math.pi)
        self.wing_freq = random.uniform(CONFIG["WING_FREQ_MIN"], CONFIG["WING_FREQ_MAX"])
        self.tail_phase = random.uniform(0, 2*math.pi)
        self.s = 0.0
        self.prev_s = 0.0
        self.v = 0.0
        self.dead = False
        
        self.lut = []
        prev_pt = self.P0
        S_cum = 0.0
        for i in range(1, 101):
            pt = bezier3(self.P0, self.P1, self.P2, self.P3, i / 100.0)
            S_cum += (pt - prev_pt).length()
            tangent = (pt - prev_pt).normalize()
            self.lut.append((S_cum, pt, tangent))
            prev_pt = pt
        self.L_total = S_cum
        t0 = (self.lut[0][1] - self.P0).normalize() if self.lut else Vec3(1,0,0)
        self.lut.insert(0, (0.0, self.P0, t0))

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
        progress = (t - self.T_launch) / 3.0
        self.s = progress * self.L_total
        self.v = self.L_total / 3.0 
        self.wing_phase += max(2.0, self.v) * dt * self.wing_freq
        return True

class GuidedButterfly:
    def __init__(self, t_launch, event, P_start_random, current_theme):
        self.T_launch = t_launch
        self.T_impact = event["time_sec"]
        tc = event["coord"]
        
        if tc["type"] == "white": tx, ty = tc["x1"] + 1.5, 252.0
        else: tx, ty = tc["x1"] + 1.0, 253.0
        tz = -0.5  
            
        self.P_target = Vec3(tx, ty, tz)
        self.P_start = P_start_random
        self.lut, self.L1, self.L_total = self._build_track()
        
        self.k = CONFIG["AIR_DRAG_K"]
        self.V0 = (self.L1 * self.k) / (1.0 - math.exp(-0.5 * self.k))
        self.a_drag_end = -self.k * self.V0 * math.exp(-0.5 * self.k)
        
        self.s = 0.0          
        self.prev_s = 0.0     
        self.v = self.V0      
        self.active = False
        self.dead = False
        
        h, s, v = pick_color_from_theme(current_theme)
        self.base_hue = h
        self.base_s = s
        self.base_v = v
        
        self.wing_freq = random.uniform(CONFIG["WING_FREQ_MIN"], CONFIG["WING_FREQ_MAX"])
        self.wing_phase = random.uniform(0, 2*math.pi)
        self.base_scale = 1.0
        self.tail_phase = random.uniform(0, 2*math.pi)
        
    def _build_track(self):
        dy = random.uniform(-1.0, 1.0)
        r_xz = math.sqrt(1.0 - dy**2)
        d_theta = random.uniform(0, 2 * math.pi)
        D = Vec3(r_xz * math.cos(d_theta), dy, r_xz * math.sin(d_theta))

        R = random.uniform(CONFIG["BURST_RADIUS_MIN"], CONFIG["BURST_RADIUS_MAX"])
        P0 = self.P_start
        P1 = P0 + D * (R * 0.3)
        P2 = P0 + D * (R * 0.7) + Vec3(random.uniform(-3,3), random.uniform(-3,3), random.uniform(-3,3))
        P3 = P0 + D * R
        B0 = P3
        T_burst = (P3 - P2).normalize() 
        
        L_straight = 30.0
        P_intersect = self.P_target - Vec3(0, 0, L_straight)
        dist_to_intersect = (P_intersect - B0).length()
        
        extend_factor = random.uniform(1.5, 3.0) 
        B1 = B0 + T_burst * (dist_to_intersect * extend_factor)
        pullback_z = max(60.0, dist_to_intersect * 0.8) 
        B3 = P_intersect
        B2 = B3 - Vec3(0, 0, pullback_z)

        samples = []
        S_cum = 0.0
        prev_pt = P0
        
        for i in range(1, 101):
            pt = bezier3(P0, P1, P2, P3, i / 100.0)
            S_cum += (pt - prev_pt).length()
            tangent = (pt - prev_pt).normalize() if i == 1 else (pt - samples[-1][1]).normalize()
            samples.append((S_cum, pt, tangent))
            prev_pt = pt
        L1 = S_cum

        for i in range(1, 301):
            pt = bezier3(B0, B1, B2, B3, i / 300.0)
            S_cum += (pt - prev_pt).length()
            tangent = (pt - samples[-1][1]).normalize()
            samples.append((S_cum, pt, tangent))
            prev_pt = pt
            
        for i in range(1, 61):
            pt = B3 + Vec3(0, 0, L_straight * (i / 60.0))
            S_cum += (pt - prev_pt).length()
            samples.append((S_cum, pt, Vec3(0, 0, 1)))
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
            if T_rem > 1.2:
                T_rem_curve = T_rem - 1.2
                S_rem_curve = (self.L_total - 30.0) - self.s
                
                if T_rem_curve > 0.05:
                    V_avg = S_rem_curve / T_rem_curve
                    if T_rem_curve > 2.0: V_req = V_avg
                    else:
                        blend = (2.0 - T_rem_curve) / 2.0
                        ease = blend * blend
                        V_target = max(max(V_avg * 0.4, 2.5), 2.0 * V_avg - 12.0)
                        V_req = V_avg * (1.0 - ease) + V_target * ease

                    V_req = max(2.5, min(80.0, V_req))
                    
                    T_straight_curve = 1.2
                    if T_rem_curve <= T_straight_curve: current_gain = 2.0
                    elif T_rem_curve <= T_straight_curve + 1.0:
                        current_gain = 2.0 + (T_rem_curve - T_straight_curve) * (CONFIG["GUIDANCE_GAIN"] - 2.0)
                    else: current_gain = CONFIG["GUIDANCE_GAIN"]

                    A_cmd = current_gain * (V_req - self.v) / T_rem_curve
                    blend_progress = min(1.0, (time_active - 0.5) / 1.5)
                    ease_blend = blend_progress * blend_progress * (3 - 2 * blend_progress)
                    
                    self.v += (self.a_drag_end * (1.0 - ease_blend) + A_cmd * ease_blend) * dt
                    self.v = max(2.5, self.v) 
                    self.s += self.v * dt
                else:
                    self.s, self.v = self.L_total - 30.0, 12.0
            else:
                t_straight = 1.2 - T_rem
                a_straight = 21.666666666666668 
                self.s = (self.L_total - 30.0) + 12.0 * t_straight + 0.5 * a_straight * (t_straight ** 2)
                self.v = 12.0 + a_straight * t_straight
                if T_rem <= dt: self.s = self.L_total

        self.s = min(self.s, self.L_total)
        self.wing_phase += max(2.0, self.v) * dt * self.wing_freq
        return True

def render_entity(tick_commands, frame, t, dt, entity, is_white_guide=False):
    pos, tangent = entity.get_state_at_s(entity.s)
    
    F = tangent
    UP = Vec3(0, 1, 0)
    R = UP.cross(F)
    if R.length() < 0.001: R = Vec3(1, 0, 0)
    else: R = R.normalize()
    U = F.cross(R).normalize()
    
    if is_white_guide:
        s_col, v_col, a_col = 0.0, 1.0, 1.0
        r_c, g_c, b_c = 1.0, 1.0, 1.0
    else:
        time_to_impact = max(0, entity.T_impact - t)
        if time_to_impact > 2.0: 
            s_col, v_col, a_col = entity.base_s, entity.base_v, 1.0 
        else:
            progress = 1.0 - (time_to_impact / 2.0)
            s_col = max(0.15, entity.base_s - progress * 0.8) 
            v_col = entity.base_v
            a_col = max(0.0, 1.0 - progress * 0.2)
            
        hue = (entity.base_hue + math.sin(t * 1.5 + entity.wing_phase) * 8) % 360 / 360.0
        r_c, g_c, b_c = colorsys.hsv_to_rgb(hue, s_col, v_col)
        
    r_str, g_str, b_str, a_str = f"{r_c:.3f}", f"{g_c:.3f}", f"{b_c:.3f}", f"{a_col:.3f}"
    
    if is_white_guide: blend = 0.0
    else:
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
    
    expr_A = "(cos(t)+sin(4*t))"
    expr_B = "(sin(t)+cos(4*t))"
    
    rx = f"{K_xA:.4f}*{expr_A}{format_term(K_xB)}*{expr_B}"
    ry = f"{K_yA:.4f}*{expr_A}{format_term(K_yB)}*{expr_B}"
    rz = f"{K_zA:.4f}*{expr_A}{format_term(K_zB)}*{expr_B}"
    pos_str = f"{pos.x:.3f} {pos.y:.3f} {pos.z:.3f}"
    
    cmd_Flower = f"particleex parameter endRod {pos_str} {r_str} {g_str} {b_str} {a_str} 240 0 0 0 0 70 x={rx};y={ry};z={rz} 0.2 2"
    tick_commands[frame].append(cmd_Flower)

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
            
            if is_white_guide:
                r_e, g_e, b_e = 1.0, 1.0, 1.0
            else:
                hue_emit = (entity.base_hue + math.sin(t_emit * 1.5 + entity.wing_phase) * 8) % 360 / 360.0
                r_e, g_e, b_e = colorsys.hsv_to_rgb(hue_emit, s_col, v_col)
            re_str, ge_str, be_str = f"{r_e:.3f}", f"{g_e:.3f}", f"{b_e:.3f}"
            
            if L_rem > 0:
                L_rem_int = int(round(L_rem))
                p_str1 = f"{P_sp1.x:.3f} {P_sp1.y:.3f} {P_sp1.z:.3f}"
                p_str2 = f"{P_sp2.x:.3f} {P_sp2.y:.3f} {P_sp2.z:.3f}"
                
                expr1 = (f"vx={v_rad1.x:.4f}*(t<{T_rad_rem:.2f}){format_term(v_fwd.x)};"
                         f"vy={v_rad1.y:.4f}*(t<{T_rad_rem:.2f}){format_term(v_fwd.y)};"
                         f"vz={v_rad1.z:.4f}*(t<{T_rad_rem:.2f}){format_term(v_fwd.z)}")
                         
                expr2 = (f"vx={v_rad2.x:.4f}*(t<{T_rad_rem:.2f}){format_term(v_fwd.x)};"
                         f"vy={v_rad2.y:.4f}*(t<{T_rad_rem:.2f}){format_term(v_fwd.y)};"
                         f"vz={v_rad2.z:.4f}*(t<{T_rad_rem:.2f}){format_term(v_fwd.z)}")
                
                cmd_T1 = f"particleex normal endRod {p_str1} {re_str} {ge_str} {be_str} {a_str} 240 0 0 0 0 0 0 1 {L_rem_int} {expr1} 1"
                cmd_T2 = f"particleex normal endRod {p_str2} {re_str} {ge_str} {be_str} {a_str} 240 0 0 0 0 0 0 1 {L_rem_int} {expr2} 1"
                
                tick_commands[frame].extend([cmd_T1, cmd_T2])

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


# ==========================================
# 🎤 歌词：解析与生成逻辑
# ==========================================
def lrc_time_to_ticks(time_str):
    """将 LRC 时间转为 Minecraft Ticks"""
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

def parse_lrc(lrc_path, global_offset_ticks):
    """解析LRC并注入整体的时间推移偏移量，实现音轨与琴键的帧对齐"""
    lrc_dict = {}
    max_tick = 0
    delay = CONFIG["LRC_DELAY_TICKS"]
    
    if not os.path.exists(lrc_path):
        print(f"⚠️ 未找到歌词文件: {lrc_path} (跳过歌词生成)")
        return {}, max_tick

    print(f"📖 正在解析多行歌词并同步音轨偏移 ({global_offset_ticks} ticks) ...")
    with open(lrc_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            times = re.findall(r'\[\d+:\d+\.\d+\]', line)
            text = re.sub(r'\[\d+:\d+\.\d+\]', '', line).strip()
            
            if text and times:
                for t in times:
                    raw_tick = lrc_time_to_ticks(t)
                    if raw_tick is not None:
                        # 核心修改：叠加 MIDI 产生的物理前置时间，保证时间轴完全吻合
                        delayed_tick = raw_tick + global_offset_ticks + delay
                        if delayed_tick < 0:
                            delayed_tick = 0 
                        
                        if delayed_tick not in lrc_dict:
                            lrc_dict[delayed_tick] = []
                        lrc_dict[delayed_tick].append(text)
                        if delayed_tick > max_tick:
                            max_tick = delayed_tick

    ticks_sorted = sorted(lrc_dict.keys())
    tick_lifespans = {}
    for i in range(len(ticks_sorted)):
        current_tick = ticks_sorted[i]
        if i < len(ticks_sorted) - 1:
            tick_lifespans[current_tick] = ticks_sorted[i+1] - current_tick
        else:
            tick_lifespans[current_tick] = CONFIG["LAST_LINE_DURATION"]
                            
    tick_commands_lrc = collections.defaultdict(list)
    bx, by, bz = CONFIG["BASE_COORD"]
    anim_t = CONFIG["ANIM_TICKS"]
    
    for tick, text_list in lrc_dict.items():
        life = tick_lifespans[tick]
        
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
                cmd = f"particleex normal {CONFIG['LRC_PARTICLE']} {center_x:.3f} {center_y:.3f} {center_z:.3f} 1.0 1.0 1.0 1.0 240 0 0 0 0 0 0 1 {life} {expr} 1"
                tick_commands_lrc[tick].append(cmd)
            
    return tick_commands_lrc, max_tick

# ==========================================
# 🚀 调度主函数
# ==========================================
def main():
    print("🚀 启动 C2 级时空制导引擎 (加权配色 + 歌词同步版)...")
    raw_events = parse_midi_to_events()
    
    FLIGHT_TIME = 4.5
    PRE_LAUNCH_TIME = 3.0
    TOTAL_OFFSET = FLIGHT_TIME + PRE_LAUNCH_TIME 
    
    piano_commands_by_frame = collections.defaultdict(list)
    note_on_events = []
    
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
            
        if is_on: note_on_events.append(e)

    white_flowers = []
    butterflies = []
    bz = CONFIG["BATCH_SIZE"]
    base_x, base_y, base_z = CONFIG["MC_FIREWORK_CENTER"]

    for i in range(0, len(note_on_events), bz):
        batch = note_on_events[i:i+bz]
        t_launch = batch[0]["time_sec"] - FLIGHT_TIME 
        
        r_offset = random.uniform(0, 20.0)
        theta_offset = random.uniform(0, 2 * math.pi)
        P_start_random = Vec3(
            base_x + r_offset * math.cos(theta_offset),
            base_y,
            base_z + r_offset * math.sin(theta_offset)
        )
        
        current_theme = random.choice(HAUTE_COUTURE_THEMES)
        white_flowers.append(WhiteGuideFlower(t_launch, P_start_random))
        
        for e in batch: 
            butterflies.append(GuidedButterfly(t_launch, e, P_start_random, current_theme))
            
    total_frames = max(piano_commands_by_frame.keys()) + int(2.0 * CONFIG["FPS"]) if piano_commands_by_frame else 0
    print(f"🎵 载入 {len(note_on_events)} 个有效音符。生成 {len(white_flowers)} 朵引导白花，{len(butterflies)} 枚制导弹幕。")

    dt = 1.0 / CONFIG["FPS"]
    tick_commands = collections.defaultdict(list)

    # 1. 演算烟花轨迹
    for frame in range(1, total_frames + 1):
        t = frame * dt
        if frame in piano_commands_by_frame:
            tick_commands[frame].extend(piano_commands_by_frame[frame])
            
        active_count = 0
        
        for wf in white_flowers:
            if not wf.dead and wf.update(t, dt):
                active_count += 1
                render_entity(tick_commands, frame, t, dt, wf, is_white_guide=True)
                
        for b in butterflies:
            if not b.dead and b.update(t, dt):
                active_count += 1
                render_entity(tick_commands, frame, t, dt, b, is_white_guide=False)

        if frame % 200 == 0:
            print(f"  演算进度: {frame}/{total_frames} 帧 | 当前滞空实体: {active_count}")

    # 2. 注入 LRC 歌词指令
    global_offset_ticks = int(TOTAL_OFFSET * CONFIG["FPS"]) 
    lrc_cmds, max_lrc_tick = parse_lrc(CONFIG["LRC_FILE"], global_offset_ticks)
    
    for frame, cmds in lrc_cmds.items():
        tick_commands[frame].extend(cmds)
        
    # 动态更新最大帧数，防止歌词在烟花打完后被截断
    total_frames = max(total_frames, max_lrc_tick + CONFIG["LAST_LINE_DURATION"] + 20)

    # 3. 输出写入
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
        f.write("scoreboard players add @a tick 1\n\n") # 使用 @a 确保对所有玩家同步
        for g in range(1, groups_count + 1):
            min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
            max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, total_frames)
            f.write(f"execute @a[score_tick_min={min_f},score_tick={max_f}] ~ ~ ~ function {CONFIG['NAMESPACE']}:groups/g{g}\n")
        f.write(f"\nscoreboard players set @a[score_tick_min={total_frames + 1}] tick 1\n")

    print(f"✅ 绝对空间连续螺旋花朵与同步歌词演算完毕！")

if __name__ == '__main__':
    main()