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
# 🎛️ 终极全局调参主控台 (尽情修改这里！)
# ==========================================
CONFIG = {
    # --- 1. 基础输出与时间设置 ---
    "ANIMATION_FRAMES": 1000,      # 蝴蝶飞行的保底帧数 (如果在20TPS下，1000帧=50秒)。如果MIDI音乐比这个长，总帧数会自动延长适应音乐！
    "CHUNK_SIZE": 100,             # 性能优化：每个二级索引文件包含多少帧
    "NAMESPACE": "test",           # 数据包命名空间

    # --- 2. 空间与坐标映射 ( Pygame -> Minecraft ) ---
    "MC_SCALE": 0.10,              # 蝴蝶空间坐标压缩比例 (数值越小，蝴蝶群越密集)
    "MC_OFFSET": (73.0, 323.0, 10.0), # 动点和蝴蝶的生成中心偏移 (对应MC里的绝对或相对坐标)

    # --- 3. Boids 群集三法则权重 ---
    "WEIGHT_SEP": 1.5,             # 分离 (Separation): 防穿模排斥力
    "WEIGHT_ALI": 1.0,             # 对齐 (Alignment): 保持相同飞行方向的倾向
    "WEIGHT_COH": 1.0,             # 聚合 (Cohesion): 向中心靠拢的倾向

    # --- 4. 弹幕发射设定 ---
    "SPELL_COUNT": 150,            # 初始发射的蝴蝶总数
    "EMITTER_SPEED": 0.7,          # 隐形发射点在空中的游走速度

    # --- 5. 蝴蝶个体物理极限 ---
    "BOID_SCALE_MIN": 0.75,        # 蝴蝶最小体积
    "BOID_SCALE_MAX": 1.25,        # 蝴蝶最大体积
    "MAX_SPEED_MIN": 260,          # 最小飞行速度
    "MAX_SPEED_MAX": 340,          # 最大飞行速度 (决定群集多疯狂)
    "WING_FREQ_MIN": 0.025,        # 翅膀拍打频率下限
    "WING_FREQ_MAX": 0.045,        # 翅膀拍打频率上限

    # --- 6. 钢琴与 MIDI 设定 ---
    "MIDI_FILE": "1.mid",          # 你的 MIDI 文件路径
    "WHITE_Y": 252,                # 白键所在 Y 高度
    "WHITE_Z_START": 0, "WHITE_Z_END": 13,
    "BLACK_Y_START": 253, "BLACK_Y_END": 254, # 黑键所在 Y 高度范围
    "BLACK_Z_START": 0, "BLACK_Z_END": 8,
}

# 蝴蝶参数方程保持不变
BASE_EQ = "(2.718^cos(t)-2*cos(4*t)-(sin(t/12))^5)"

# ==========================================
# 钢琴音高映射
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

# ==========================================
# 3D 向量引擎与 Boids
# ==========================================
class Vec3:
    def __init__(self, x, y, z): self.x, self.y, self.z = x, y, z
    def __add__(self, o): return Vec3(self.x+o.x, self.y+o.y, self.z+o.z)
    def __sub__(self, o): return Vec3(self.x-o.x, self.y-o.y, self.z-o.z)
    def __mul__(self, s): return Vec3(self.x*s, self.y*s, self.z*s)
    def __neg__(self): return Vec3(-self.x, -self.y, -self.z)
    def length_squared(self): return self.x**2 + self.y**2 + self.z**2
    def length(self): return math.sqrt(self.length_squared())
    def normalize(self):
        l = self.length()
        return Vec3(self.x/l, self.y/l, self.z/l) if l > 0 else Vec3(1,0,0)
    def normalize_ip(self):
        l = self.length()
        if l > 0: self.x /= l; self.y /= l; self.z /= l
    def cross(self, o): return Vec3(self.y*o.z - self.z*o.y, self.z*o.x - self.x*o.z, self.x*o.y - self.y*o.x)
    def dot(self, o): return self.x*o.x + self.y*o.y + self.z*o.z
    def distance_squared_to(self, o): return (self - o).length_squared()
    def angle_to(self, o): 
        mag = self.length() * o.length()
        if mag == 0: return 0
        val = max(-1.0, min(1.0, self.dot(o) / mag))
        return math.degrees(math.acos(val))
    def rotate(self, angle_deg, axis): 
        angle_rad = math.radians(angle_deg)
        cos_a, sin_a = math.cos(angle_rad), math.sin(angle_rad)
        cross_p = axis.cross(self)
        dot_p = axis.dot(self)
        return self * cos_a + cross_p * sin_a + axis * (dot_p * (1 - cos_a))

def lerp_hsva(current, target, speed_factor):
    h1, s1, v1, a1 = current
    h2, s2, v2, a2 = target
    dh = (h2 - h1 + 180) % 360 - 180
    return [(h1 + dh * speed_factor) % 360, s1 + (s2 - s1) * speed_factor, v1 + (v2 - v1) * speed_factor, a1 + (a2 - a1) * speed_factor]

class Boid3D:
    def __init__(self, pos, vel, spell_type):
        self.pos = pos
        self.vel = vel
        self.direction = self.vel.normalize() if self.vel.length() > 0 else Vec3(1,0,0)
        self.pSpace = 15.0 
        self.base_scale = random.uniform(CONFIG["BOID_SCALE_MIN"], CONFIG["BOID_SCALE_MAX"])       
        self.base_hue = random.uniform(38, 52)             
        self.wing_freq = random.uniform(CONFIG["WING_FREQ_MIN"], CONFIG["WING_FREQ_MAX"])      
        self.max_speed = random.uniform(CONFIG["MAX_SPEED_MIN"], CONFIG["MAX_SPEED_MAX"])          
        self.max_force = random.uniform(150, 220)          
        self.danmaku_timer = 1.0  
        self.wing_phase = random.uniform(0, 2 * math.pi)
        self.current_hsva = [random.randint(40, 60), 5, 100, 100]

    def update(self, allBoids, home_pos, dt, time_sec):
        self.wing_phase += self.vel.length() * dt * self.wing_freq
        
        if self.danmaku_timer > 0:
            self.danmaku_timer -= dt
            self.pos += self.vel * dt
            life_progress = 1.0 - self.danmaku_timer 
            target_h = (345 + self.base_hue * 0.4 - 20) % 360
            if life_progress < 0.2:
                target_s, target_v = life_progress * 5 * 80, 100
            else:
                target_s = 80 + (life_progress - 0.2) / 0.8 * 20
                target_v = 100 - (life_progress - 0.2) / 0.8 * 15
            self.current_hsva = lerp_hsva(self.current_hsva, [target_h, target_s, target_v, 100], 8.0 * dt)
            return  

        turnRate = 120 * dt
        neiboids = sorted([b for b in allBoids if b.danmaku_timer <= 0 and b.pos.distance_squared_to(self.pos) < (self.pSpace * 12)**2 and b != self], key=lambda i: i.pos.distance_squared_to(self.pos))
        del neiboids[7:] 
        ncount = len(neiboids)
        target_dir = None
        
        if ncount > 0:
            xvt = yvt = zvt = xat = yat = zat = 0
            sep_dir = Vec3(0, 0, 0)
            for nBoid in neiboids:
                xvt += nBoid.pos.x; yvt += nBoid.pos.y; zvt += nBoid.pos.z
                xat += nBoid.direction.x; yat += nBoid.direction.y; zat += nBoid.direction.z
                diff = self.pos - nBoid.pos
                dist_sq = diff.length_squared()
                if 0 < dist_sq < (self.pSpace * 6)**2:
                    sep_dir += diff * (1.0 / math.sqrt(dist_sq))

            coh_dir = Vec3(xvt/ncount, yvt/ncount, zvt/ncount) - self.pos
            if coh_dir.length_squared() > 0: coh_dir.normalize_ip()
            ali_dir = Vec3(xat, yat, zat)
            if ali_dir.length_squared() > 0: ali_dir.normalize_ip()
            if sep_dir.length_squared() > 0: sep_dir.normalize_ip()

            blended_dir = (coh_dir * CONFIG["WEIGHT_COH"] + ali_dir * CONFIG["WEIGHT_ALI"] + sep_dir * CONFIG["WEIGHT_SEP"])
            target_dir = blended_dir.normalize() if blended_dir.length_squared() > 0 else Vec3(self.direction.x, self.direction.y, self.direction.z)

        # 边界控制：防止蝴蝶永远飞出视野（以家为中心）
        dist_to_home = math.sqrt(self.pos.distance_squared_to(home_pos))
        boundary_radius = 400.0  
        
        if dist_to_home > boundary_radius:
            attr_dir = home_pos - self.pos
            if attr_dir.length() > 0:
                attr_dir.normalize_ip()
                pull_strength = min(1.0, (dist_to_home - boundary_radius) / 80.0)
                if target_dir:
                    target_dir = (target_dir * (1.0 - pull_strength) + attr_dir * pull_strength).normalize()
                else:
                    target_dir = attr_dir

        # 🛡️ 钢琴包围盒防穿模检测与力场排斥
        mc_x = (self.pos.x - 600) * CONFIG["MC_SCALE"] + CONFIG["MC_OFFSET"][0]
        mc_y = -(self.pos.y - 400) * CONFIG["MC_SCALE"] + CONFIG["MC_OFFSET"][1]
        mc_z = (self.pos.z - 400) * CONFIG["MC_SCALE"] + CONFIG["MC_OFFSET"][2]

        if (-10 < mc_x < 155) and (250 < mc_y < 260) and (-4 < mc_z < 18):
            closest_x = max(-8, min(mc_x, 153))
            closest_y = max(252, min(mc_y, 256))
            closest_z = max(-2, min(mc_z, 16))

            px = mc_x - closest_x
            py = mc_y - closest_y
            pz = mc_z - closest_z

            if px == 0 and py == 0 and pz == 0:
                py = 1.0 

            p_dist = math.sqrt(px**2 + py**2 + pz**2)
            if p_dist > 0: px /= p_dist; py /= p_dist; pz /= p_dist

            force_v_x = px / CONFIG["MC_SCALE"]
            force_v_y = -py / CONFIG["MC_SCALE"]
            force_v_z = pz / CONFIG["MC_SCALE"]

            avoid_dir = Vec3(force_v_x, force_v_y, force_v_z).normalize()

            if target_dir is None:
                target_dir = avoid_dir
            else:
                target_dir = (target_dir * 0.15 + avoid_dir * 0.85).normalize()

        if target_dir is not None:
            angle_diff = self.direction.angle_to(target_dir)
            if angle_diff > 0.8:
                actual_turn = min(turnRate, angle_diff)
                axis = self.direction.cross(target_dir)
                if axis.length() > 0:
                    axis.normalize_ip()
                    self.direction = self.direction.rotate(actual_turn, axis)
                    
        speed_base = (self.max_speed * 0.6) + (7 - ncount)**2 if ncount > 0 else (self.max_speed * 0.6) + 49
        self.vel = self.direction * speed_base
        self.pos += self.vel * dt

        heading_angle = math.degrees(math.atan2(self.vel.z, self.vel.x))
        target_h = self.base_hue + math.sin(math.radians(heading_angle)) * 12 
        density_ratio = min(1.0, ncount / 7.0)
        target_hsva = [target_h, 65 + int(density_ratio * 25), 75 + int(density_ratio * 20), 100]
        self.current_hsva = lerp_hsva(self.current_hsva, target_hsva, 2.5 * dt)

# ==========================================
# MIDI 解析 -> 游戏 Tick 指令
# ==========================================
def parse_midi_to_commands():
    try:
        mid = mido.MidiFile(CONFIG["MIDI_FILE"])
    except Exception as e:
        print(f"⚠️ 无法加载 {CONFIG['MIDI_FILE']}，将只生成蝴蝶实体。错误: {e}")
        return collections.defaultdict(list), 0
        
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
    
    piano_commands_by_tick = collections.defaultdict(list)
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

        mc_tick = int(round(current_seconds * 20))
        if mc_tick <= 0: mc_tick = 1

        coord = midi_note_to_coord(event["note"])
        if not coord: continue
            
        x1, x2 = coord["x1"], coord["x2"]
        is_on = (event["type"] == 'note_on' and event["velocity"] > 0)
        prefix = "" if is_on else "dim_"
        
        if coord["type"] == "white":
            cmd_l = f"fill {x1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 5"
            cmd_m = f"fill {x1+1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x1+1} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 6"
            cmd_r = f"fill {x2} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_START']} {x2} {CONFIG['WHITE_Y']} {CONFIG['WHITE_Z_END']} blockbuster:{prefix}green 1"
            piano_commands_by_tick[mc_tick].extend([cmd_l, cmd_m, cmd_r])
        else:
            cmd_b = f"fill {x1} {CONFIG['BLACK_Y_START']} {CONFIG['BLACK_Z_START']} {x2} {CONFIG['BLACK_Y_END']} {CONFIG['BLACK_Z_END']} blockbuster:{prefix}green 7"
            piano_commands_by_tick[mc_tick].append(cmd_b)

    max_tick = max(piano_commands_by_tick.keys()) if piano_commands_by_tick else 0
    return piano_commands_by_tick, max_tick

# ==========================================
# 主生成逻辑 (整合 MIDI 与 蝴蝶轨迹)
# ==========================================
def main():
    print("🚀 初始化物理引擎与弹幕发射器...")
    
    # 1. 优先解析 MIDI 音乐
    piano_cmds, max_midi_tick = parse_midi_to_commands()
    
    # 2. 计算最终生成的总帧数 (取动画预设与音乐长度的最大值)
    FINAL_TOTAL_FRAMES = max(CONFIG["ANIMATION_FRAMES"], max_midi_tick)
    print(f"🎵 MIDI 解析完成，最高 Tick: {max_midi_tick}。最终将烘焙 {FINAL_TOTAL_FRAMES} 帧。")

    boids = []
    FPS = 20
    dt = 1.0 / FPS
    spawn_remaining = CONFIG["SPELL_COUNT"]
    spawn_timer = 1.0
    time_sec = 0.0
    
    # 初始化主指令容器 (把解析好的钢琴指令先塞进去)
    tick_commands = {i: piano_cmds.get(i, []) for i in range(1, FINAL_TOTAL_FRAMES + 1)}

    print(f"🦋 开始烘焙物理轨迹与 3D 矩阵...")
    for frame in range(1, FINAL_TOTAL_FRAMES + 1):
        time_sec += dt
        
        spd = CONFIG["EMITTER_SPEED"]
        attractor_pos = Vec3(600 + math.sin(time_sec * 0.7 * spd) * 400, 
                             400 + math.cos(time_sec * 0.5 * spd) * 266, 
                             400 + math.sin(time_sec * 0.9 * spd) * 266)
        
        mc_attr_x = (attractor_pos.x - 600) * CONFIG["MC_SCALE"] + CONFIG["MC_OFFSET"][0]
        mc_attr_y = -(attractor_pos.y - 400) * CONFIG["MC_SCALE"] + CONFIG["MC_OFFSET"][1] 
        mc_attr_z = (attractor_pos.z - 400) * CONFIG["MC_SCALE"] + CONFIG["MC_OFFSET"][2]
        attr_pos_str = f"~{mc_attr_x:.3f} ~{mc_attr_y:.3f} ~{mc_attr_z:.3f}"
        
        # 发射器发光点
        cmd_emitter = f"particleex normal endRod {attr_pos_str} 1.000 0.900 0.600 0.8 0 0 0 0 0 0.1 0 1"
        tick_commands[frame].append(cmd_emitter)
        
        if spawn_remaining > 0:
            spawn_timer += dt
            if spawn_timer >= 0.04: 
                arms = 6; base_angle = time_sec * 3.5 
                burst_speed = 350.0 + math.sin(time_sec * 5.0) * 150.0
                for arm in range(arms):
                    if spawn_remaining <= 0: break
                    arm_angle = base_angle + arm * (2 * math.pi / arms)
                    vx = math.cos(arm_angle) * burst_speed
                    vy = math.sin(arm_angle) * burst_speed
                    vz = random.uniform(-10, 10)
                    boids.append(Boid3D(pos=Vec3(attractor_pos.x, attractor_pos.y, attractor_pos.z), 
                                        vel=Vec3(vx, vy, vz), spell_type=1))
                    spawn_remaining -= 1
                spawn_timer = 0.0

        for boid in boids:
            # 边界控制的 home_pos 锁定在 600, 400, 400
            boid.update(boids, Vec3(600, 400, 400), dt, time_sec)
            
            mc_x = (boid.pos.x - 600) * CONFIG["MC_SCALE"] + CONFIG["MC_OFFSET"][0]
            mc_y = -(boid.pos.y - 400) * CONFIG["MC_SCALE"] + CONFIG["MC_OFFSET"][1] 
            mc_z = (boid.pos.z - 400) * CONFIG["MC_SCALE"] + CONFIG["MC_OFFSET"][2]
            
            F = boid.vel.normalize()
            UP = Vec3(0, 1, 0)
            R = UP.cross(F)
            if R.length_squared() < 0.001: R = Vec3(1, 0, 0)
            else: R.normalize_ip()
            U = F.cross(R).normalize()
            
            theta = boid.wing_phase
            
            h = (boid.current_hsva[0] % 360) / 360.0
            s = max(0, min(100, boid.current_hsva[1])) / 100.0
            v = max(0, min(100, boid.current_hsva[2])) / 100.0
            r, g, b = colorsys.hsv_to_rgb(h, s, v)
            a = max(0, min(100, boid.current_hsva[3])) / 100.0 
            
            r_str, g_str, b_str, a_str = f"{r:.3f}", f"{g:.3f}", f"{b:.3f}", f"{a:.3f}"
            
            C_xx_R, C_xz_R = R.x*math.cos(theta) + U.x*math.sin(theta), F.x
            C_yx_R, C_yz_R = R.y*math.cos(theta) + U.y*math.sin(theta), F.y
            C_zx_R, C_zz_R = R.z*math.cos(theta) + U.z*math.sin(theta), F.z

            C_xx_L, C_xz_L = R.x*math.cos(theta) - U.x*math.sin(theta), F.x
            C_yx_L, C_yz_L = R.y*math.cos(theta) - U.y*math.sin(theta), F.y
            C_zx_L, C_zz_L = R.z*math.cos(theta) - U.z*math.sin(theta), F.z

            def build_expr(C_x, C_z, scale):
                return f"({C_x * scale:.3f}*sin(t)+{C_z * scale:.3f}*cos(t))*{BASE_EQ}"

            k_x, k_z = 0.177 * boid.base_scale, 0.25 * boid.base_scale
            rx, ry, rz = build_expr(C_xx_R, C_xz_R, k_x), build_expr(C_yx_R, C_yz_R, k_x), build_expr(C_zx_R, C_zz_R, k_z)
            lx, ly, lz = build_expr(C_xx_L, C_xz_L, k_x), build_expr(C_yx_L, C_yz_L, k_x), build_expr(C_zx_L, C_zz_L, k_z)

            hide_R = f"y=y+(sin(t)*{BASE_EQ}<0)*10000"
            hide_L = f"y=y+(sin(t)*{BASE_EQ}>0)*10000"
            
            pos_str = f"{mc_x:.3f} {mc_y:.3f} {mc_z:.3f}"
            
            cmd_R = f"particleex parameter endRod {pos_str} {r_str} {g_str} {b_str} {a_str} 240 0 0 0 0 75 x={rx};z={rz};y={ry};{hide_R} 0.2 2"
            cmd_L = f"particleex parameter endRod {pos_str} {r_str} {g_str} {b_str} {a_str} 240 0 0 0 0 75 x={lx};z={lz};y={ly};{hide_L} 0.2 2"
            
            tick_commands[frame].extend([cmd_R, cmd_L])

        if frame % 100 == 0:
            print(f"  已完成: {frame}/{FINAL_TOTAL_FRAMES} 帧 (存活蝴蝶数: {len(boids)})")

    # ==========================================
    # 多层索引文件写入
    # ==========================================
    print("📁 开始生成严格分级的目录结构...")
    base_dir = CONFIG["NAMESPACE"]  
    frames_dir = os.path.join(base_dir, "frames")
    groups_dir = os.path.join(base_dir, "groups")

    os.makedirs(frames_dir, exist_ok=True)
    os.makedirs(groups_dir, exist_ok=True)
    
    for tick, cmds in tick_commands.items():
        if not cmds: continue # 优化：空帧不生成文件
        with open(os.path.join(frames_dir, f"f{tick}.mcfunction"), "w", encoding="utf-8") as f:
            for c in cmds: f.write(c + "\n")
            
    groups_count = (FINAL_TOTAL_FRAMES - 1) // CONFIG["CHUNK_SIZE"] + 1
    for g in range(1, groups_count + 1):
        min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
        max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, FINAL_TOTAL_FRAMES)
        with open(os.path.join(groups_dir, f"g{g}.mcfunction"), "w", encoding="utf-8") as f:
            for tick in range(min_f, max_f + 1):
                if tick_commands.get(tick): # 只有当帧有指令时，才建立调用关系
                    f.write(f"execute @s[score_tick_min={tick},score_tick={tick}] ~ ~ ~ function {CONFIG['NAMESPACE']}:frames/f{tick}\n")
                
    with open(os.path.join(base_dir, "main.mcfunction"), "w", encoding="utf-8") as f:
        f.write(f"# 游戏内循环执行此文件: /function {CONFIG['NAMESPACE']}:main\n")
        f.write("scoreboard players add @a tick 1\n\n")
        for g in range(1, groups_count + 1):
            min_f = (g - 1) * CONFIG["CHUNK_SIZE"] + 1
            max_f = min(min_f + CONFIG["CHUNK_SIZE"] - 1, FINAL_TOTAL_FRAMES)
            f.write(f"execute @a[score_tick_min={min_f},score_tick={max_f}] ~ ~ ~ function {CONFIG['NAMESPACE']}:groups/g{g}\n")
        f.write(f"\nscoreboard players set @a[score_tick_min={FINAL_TOTAL_FRAMES + 1}] tick 1\n")

    print(f"✅ 生成完毕！请将当前的 `{CONFIG['NAMESPACE']}` 文件夹覆盖入存档。")

if __name__ == '__main__':
    main()