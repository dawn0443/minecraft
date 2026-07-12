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
# 🎛️ 终极全局调参主控台
# ==========================================
CONFIG = {
    "NAMESPACE": "test",           
    "CHUNK_SIZE": 100,             
    "FPS": 20,                     
    
    "MC_FIREWORK_CENTER": (69.0, 330.0, -64.0), 
    
    "BATCH_SIZE": 70,              
    "BURST_RADIUS_MIN": 60.0,      
    "BURST_RADIUS_MAX": 90.0,      
    "AIR_DRAG_K": 1.2,            
    
    "MAX_JERK_PER_TICK": 0.08,     
    "MAX_ACCEL_PER_TICK": 1.5,     

    "BOID_SCALE_MIN": 1.0,         
    "BOID_SCALE_MAX": 1.5,         
    "WING_FREQ_MIN": 0.03,         
    "WING_FREQ_MAX": 0.05, 
    "SPIN_SPEED_RATIO": 3.0,       

    "MIDI_FILE": "1.mid",          
    "WHITE_Y": 252,                
    "WHITE_Z_START": 0, "WHITE_Z_END": 13,
    "BLACK_Y1": 252, "BLACK_Y2": 253,         
    "BLACK_Z_START": 0, "BLACK_Z_END": 8,

    "TAIL_ENABLE": True,           
    "TAIL_SPACING": 0.5,          
    "TAIL_ROT_PER_BLOCK": 0.8,    
    "TAIL_RADIUS_MAX": 1.5,        
    "TAIL_MOVE_TIME_SEC": 0.5,     
    "TAIL_LIFESPAN_SEC": 5.0,      
}

HAUTE_COUTURE_THEMES = [
    {
        "name": "熔岩炽爆 (Magma Eruption)",
        "pool": [
            {"weight": 60, "h": 25,  "s": 0.95, "v": 1.0},
            {"weight": 20, "h": 45,  "s": 0.90, "v": 1.0},
            {"weight": 10, "h": 5,   "s": 0.95, "v": 1.0},
            {"weight": 5,  "h": 45,  "s": 0.15, "v": 1.0},
            {"weight": 5,  "h": 10,  "s": 0.95, "v": 0.4}
        ]
    },
    {
        "name": "狂热洋红 (Frenzy Magenta)",
        "pool": [
            {"weight": 60, "h": 325, "s": 0.90, "v": 1.0},
            {"weight": 20, "h": 345, "s": 0.85, "v": 1.0},
            {"weight": 10, "h": 15,  "s": 0.85, "v": 1.0},
            {"weight": 5,  "h": 330, "s": 0.10, "v": 1.0},
            {"weight": 5,  "h": 310, "s": 0.95, "v": 0.4}
        ]
    },
    {
        "name": "闪电耀斑 (Plasma Flare)",
        "pool": [
            {"weight": 60, "h": 60,  "s": 0.90, "v": 1.0},
            {"weight": 20, "h": 80,  "s": 0.85, "v": 1.0},
            {"weight": 10, "h": 40,  "s": 0.95, "v": 1.0},
            {"weight": 5,  "h": 60,  "s": 0.05, "v": 1.0},
            {"weight": 5,  "h": 65,  "s": 1.0,  "v": 0.35}
        ]
    },
    {
        "name": "绯红女皇 (Crimson Empress)",
        "pool": [
            {"weight": 60, "h": 0,   "s": 0.95, "v": 1.0},
            {"weight": 20, "h": 10,  "s": 0.90, "v": 1.0},
            {"weight": 10, "h": 340, "s": 0.85, "v": 1.0},
            {"weight": 5,  "h": 0,   "s": 0.20, "v": 1.0},
            {"weight": 5,  "h": 350, "s": 1.0,  "v": 0.25}
        ]
    },
    {
        "name": "辉煌圣耀 (Sacred Radiance)",
        "pool": [
            {"weight": 60, "h": 45,  "s": 0.85, "v": 1.0},
            {"weight": 20, "h": 30,  "s": 0.90, "v": 1.0},
            {"weight": 10, "h": 50,  "s": 0.45, "v": 1.0},
            {"weight": 5,  "h": 0,   "s": 0.0,  "v": 1.0},
            {"weight": 5,  "h": 25,  "s": 0.95, "v": 0.3}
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
            return item["h"], item["s"], item["v"]
    return 0.0, 0.0, 1.0 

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
        progress = max(0.0, min(1.0, progress))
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
        
        self.burst_k = 4.6  # 爆炸专属极高阻力，确保 0.5 秒时速度降至约 10%
        self.k = CONFIG["AIR_DRAG_K"]  # 保留原变量以防后续阶段使用
        self.V0 = (self.L1 * self.burst_k) / (1.0 - math.exp(-0.5 * self.burst_k))
        
        self.s = 0.0          
        self.prev_s = 0.0     
        self.v = self.V0      
        self.a = 0.0          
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
        
        # 1. 构造一个纯侧向的弯曲向量
        rand_v = Vec3(random.uniform(-1.0, 1.0), random.uniform(-1.0, 1.0), random.uniform(-1.0, 1.0))
        # 手动计算点积，剔除在发射方向 D 上的分量，确保弯曲是纯粹的“侧向”
        dot_val = rand_v.x * D.x + rand_v.y * D.y + rand_v.z * D.z
        bend_dir = rand_v - D * dot_val
        bend_dir = bend_dir.normalize()
        
        # 2. 设定弯曲幅度：大概是爆炸半径的 25% 到 40% (可微调)
        bend_vec = bend_dir * (R * random.uniform(0.25, 0.40))
        
        # 3. 维持原本向外放射的 D * R 逻辑，但把控制点 P1 和 P2 往侧面拉
        P1 = P0 + D * (R * 0.3) + bend_vec * 0.5  # 前半段开始轻微弯曲
        P2 = P0 + D * (R * 0.7) + bend_vec        # 后半段弯曲到极值
        P3 = P0 + D * R                           # 终点严格保持在半径为 R 的球面上
        
        B0 = P3
        T_burst = (P3 - P2).normalize()
        
        S_cum_p1 = 0.0
        prev_pt = P0
        samples_p1 = []
        for i in range(1, 101):
            pt = bezier3(P0, P1, P2, P3, i / 100.0)
            S_cum_p1 += (pt - prev_pt).length()
            tangent = (pt - prev_pt).normalize() if i == 1 else (pt - samples_p1[-1][1]).normalize()
            samples_p1.append((S_cum_p1, pt, tangent))
            prev_pt = pt
            
        L1 = S_cum_p1
        burst_k = 4.6  # 使用爆破专属阻力计算第二段起始速度
        V_init = (L1 * burst_k) / (1.0 - math.exp(-0.5 * burst_k))
        V0_p2 = V_init * math.exp(-0.5 * burst_k)
        
        T_total = self.T_impact - self.T_launch
        T_phase2 = max(0.1, T_total - 1.7) 
        target_D = ((V0_p2 + 12.0) / 2.0) * T_phase2
        
        L_straight = 30.0
        P_intersect = self.P_target - Vec3(0, 0, L_straight)
        dist_to_intersect = (P_intersect - B0).length()
        
        extend_base = random.uniform(1.5, 3.0) * dist_to_intersect
        pullback_base = max(60.0, dist_to_intersect * 0.8)
        B3_pt = P_intersect
        
        def get_p2_bezier(scale):
            b1 = B0 + T_burst * (extend_base * scale)
            b2 = B3_pt - Vec3(0, 0, pullback_base * scale) + Vec3(0, 100.0 * (scale - 1.0), 0)
            return b1, b2
            
        def estimate_len(b1, b2):
            slen = 0.0
            prv = B0
            for i in range(1, 21): 
                pt = bezier3(B0, b1, b2, B3_pt, i / 20.0)
                slen += (pt - prv).length()
                prv = pt
            return slen

        b1_base, b2_base = get_p2_bezier(1.0)
        base_len = estimate_len(b1_base, b2_base)
        
        B1, B2 = b1_base, b2_base
        if base_len < target_D:
            low, high = 1.0, 50.0
            for _ in range(15):
                mid = (low + high) / 2.0
                b1_mid, b2_mid = get_p2_bezier(mid)
                if estimate_len(b1_mid, b2_mid) < target_D:
                    low = mid
                else:
                    high = mid
            final_scale = (low + high) / 2.0
            B1, B2 = get_p2_bezier(final_scale)

        samples = samples_p1
        S_cum = L1
        prev_pt = samples[-1][1] if samples else P0
        
        for i in range(1, 301):
            pt = bezier3(B0, B1, B2, B3_pt, i / 300.0)
            S_cum += (pt - prev_pt).length()
            tangent = (pt - samples[-1][1]).normalize()
            samples.append((S_cum, pt, tangent))
            prev_pt = pt
            
        for i in range(1, 61):
            pt = B3_pt + Vec3(0, 0, L_straight * (i / 60.0))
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
        T_rem = self.T_impact - t
        
        L_phase3 = 30.0                  
        T_phase3 = 1.2          
        V_phase3_start = 12.0            
        A_phase3 = 21.666666666666668    
        S_phase2_end = self.L_total - L_phase3
        
        if time_active <= 0.5:
            # 爆炸阶段使用爆破专属的高阻力系数 burst_k
            self.s = (self.V0 / self.burst_k) * (1 - math.exp(-self.burst_k * time_active))
            self.v = self.V0 * math.exp(-self.burst_k * time_active)
            self.a = -self.burst_k * self.v
            
        elif T_rem > T_phase3:
            T_rem_p2 = T_rem - T_phase3
            t_horizon = max(T_rem_p2, 0.1)
            S_rem_p2 = S_phase2_end - self.s
            
            if S_rem_p2 <= 0:
                self.s = S_phase2_end
                self.v = V_phase3_start 
                self.a = 0.0
            else:
                a_req_sec = (6.0 * S_rem_p2) / (t_horizon ** 2) - (4.0 * self.v + 2.0 * V_phase3_start) / t_horizon
                a_tick = self.a * (dt ** 2)
                a_req_tick = a_req_sec * (dt ** 2)
                
                delta_a_tick = a_req_tick - a_tick
                max_jerk_tick = CONFIG["MAX_JERK_PER_TICK"]
                
                if t_horizon < 0.3:
                    relax_factor = 1.0 + (0.3 - t_horizon) / 0.3 * 10.0
                    max_jerk_tick *= relax_factor
                    
                delta_a_tick = max(-max_jerk_tick, min(max_jerk_tick, delta_a_tick))
                a_tick += delta_a_tick
                
                if t_horizon >= 0.3:
                    max_accel_tick = CONFIG["MAX_ACCEL_PER_TICK"]
                    a_tick = max(-max_accel_tick, min(max_accel_tick, a_tick))
                    
                self.a = a_tick / (dt ** 2)
                self.v += self.a * dt
                self.v = max(2.0, self.v) 
                self.s += self.v * dt
                
                if self.s > S_phase2_end:
                    self.s = S_phase2_end
                    self.v = V_phase3_start
                    self.a = 0.0

        else:
            t_straight = T_phase3 - max(0.0, T_rem)
            self.s = S_phase2_end + V_phase3_start * t_straight + 0.5 * A_phase3 * (t_straight ** 2)
            self.v = V_phase3_start + A_phase3 * t_straight
            self.a = A_phase3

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
    
    if pos.z <= 41.0:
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
            
            emit_S_rem = entity.L_total - s_emit
            if (not is_white_guide) and (emit_S_rem <= 30.0):
                continue
            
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
                
                # 🔥 【核心重构区：极简直线常数初速度】 🔥
                # 直接将径向膨胀速度与轴向拖尾速度合并为三维空间内的单一常数向量
                vx1, vy1, vz1 = v_rad1.x + v_fwd.x, v_rad1.y + v_fwd.y, v_rad1.z + v_fwd.z
                vx2, vy2, vz2 = v_rad2.x + v_fwd.x, v_rad2.y + v_fwd.y, v_rad2.z + v_fwd.z
                
                v_str1 = f"{vx1:.4f} {vy1:.4f} {vz1:.4f}"
                v_str2 = f"{vx2:.4f} {vy2:.4f} {vz2:.4f}"
                
                # 设定生命周期截断终点 tEnd (防止出现极小值导致逻辑错误，保底 0.1)
                t_end_str = f"{max(0.1, T_rad_rem):.2f}"
                
                if P_sp1.z <= 41.0:
                    # 使用极其省性能的 parameter 占位符拦截物理运算
                    cmd_T1 = f"particleex parameter endRod {p_str1} {re_str} {ge_str} {be_str} {a_str} 240 {v_str1} 0 {t_end_str} x=0;y=0;z=0 1 {L_rem_int}"
                    tick_commands[frame].append(cmd_T1)
                    
                if P_sp2.z <= 41.0:
                    cmd_T2 = f"particleex parameter endRod {p_str2} {re_str} {ge_str} {be_str} {a_str} 240 {v_str2} 0 {t_end_str} x=0;y=0;z=0 1 {L_rem_int}"
                    tick_commands[frame].append(cmd_T2)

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
    print("🚀 启动 C2 级时空制导引擎 (极限优化 parameter 悬停定格版)...")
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
            
    total_frames = max(piano_commands_by_frame.keys()) + int(2.0 * CONFIG["FPS"])
    print(f"🎵 载入 {len(note_on_events)} 个有效音符。生成 {len(white_flowers)} 朵引导白花，{len(butterflies)} 枚制导弹幕。")

    dt = 1.0 / CONFIG["FPS"]
    tick_commands = collections.defaultdict(list)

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

    print(f"\n✅ 绝对空间连续螺旋花朵演算完毕！")
    print(f"📊 ================= 数据统计 =================")
    print(f"   - 核心粒子与方块指令: {total_particle_block_cmds} 条")
    print(f"   - 框架循环调度指令:   {total_framework_cmds} 条")
    print(f"   - 💥 总计生成指令数:  {total_particle_block_cmds + total_framework_cmds} 条")
    print(f"===============================================\n")

if __name__ == '__main__':
    main()