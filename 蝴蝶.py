import math

# --- 配置 ---
total_frames = 120  
filename = "butterfly_physics.mcfunction"
base_eq = "(2.718^cos(t)-2*cos(4*t)-(sin(t/12))^5)"

# --- 向量工具函数 ---
def normalize(v):
    length = math.sqrt(v[0]**2 + v[1]**2 + v[2]**2)
    return (v[0]/length, v[1]/length, v[2]/length) if length > 0 else (0, 0, 1)

def cross(v1, v2):
    return (v1[1]*v2[2] - v1[2]*v2[1],
            v1[2]*v2[0] - v1[0]*v2[2],
            v1[0]*v2[1] - v1[1]*v2[0])

# --- 1. 物理引擎：逐帧预计算轨迹与姿态 ---
positions = []
flap_angles = []

x, y, z = 16.0, 6.0, -2.0
vy = 0.0
vx = 0.0
vz_base = 0.05
cycle = 30  

for frame in range(total_frames + 5):  
    tick = frame % cycle
    
    # 极大幅度的生物学运动阶段
    if tick < 8:
        # 1. 猛烈下拍：从背上合拢(1.2弧度)猛烈拍击到身下(-0.6弧度)
        flap = 1.2 - (tick / 8.0) * 1.8
        lift = 0.25      # 匹配大幅度拍打的强劲升力
        thrust = 0.15    # 强前向推力
    elif tick < 14:
        # 2. 迅速上抬：从身下(-0.6弧度)抽回为高举状态(0.8弧度)
        flap = -0.6 + ((tick - 8) / 6.0) * 1.4
        lift = 0.01      
        thrust = 0.02
    else:
        # 3. 滑翔期：保持微 V 字形张开(0.8弧度左右)
        flap = 0.8 + 0.1 * math.sin((tick - 14) * 0.5)
        lift = 0.0       
        thrust = 0.0     
        
    flap_angles.append(flap)
    
    # 受力计算
    gravity = -0.05
    vy += (gravity + lift)
    vy *= 0.85  
    
    wander_z = 0.03 * math.sin(frame * 0.15) 
    vx_target = 0.1 + thrust
    vx = vx * 0.8 + vx_target * 0.2  
    
    x += vx
    y += vy
    z += (vz_base + wander_z + thrust * 0.4)
    positions.append((x, y, z))

# --- 2. 真实旋转矩阵渲染与生成 ---
with open(filename, "w", encoding="utf-8") as f:
    f.write("# 初始化: /scoreboard objectives add tick dummy\n")
    f.write("# 驱动 (循环): /scoreboard players add @p tick 1\n")
    f.write("# 运行 (循环): /function 命名空间:butterfly_physics\n\n")

    for frame in range(1, total_frames + 1):
        pos = positions[frame]
        next_pos = positions[frame + 1] 
        
        dir_x = next_pos[0] - pos[0]
        dir_y = (next_pos[1] - pos[1]) * 0.6
        dir_z = next_pos[2] - pos[2]
        
        F = normalize((dir_x, dir_y, dir_z))
        R = normalize(cross((0, 1, 0), F))
        U = normalize(cross(F, R))
        
        # 获取真实的拍打角度 (弧度)
        theta = flap_angles[frame]

        # 核心修复：运用真正的 3D 三角函数旋转，消除大角度折叠时的剪切形变
        C_xx_R, C_xz_R = R[0]*math.cos(theta) + U[0]*math.sin(theta), F[0]
        C_yx_R, C_yz_R = R[1]*math.cos(theta) + U[1]*math.sin(theta), F[1]
        C_zx_R, C_zz_R = R[2]*math.cos(theta) + U[2]*math.sin(theta), F[2]

        C_xx_L, C_xz_L = R[0]*math.cos(theta) - U[0]*math.sin(theta), F[0]
        C_yx_L, C_yz_L = R[1]*math.cos(theta) - U[1]*math.sin(theta), F[1]
        C_zx_L, C_zz_L = R[2]*math.cos(theta) - U[2]*math.sin(theta), F[2]

        def build_expr(C_x, C_z):
            k1, k2 = C_x * 0.177, C_z * 0.25
            return f"({k1:.3f}*sin(t)+{k2:.3f}*cos(t))*{base_eq}"

        rx, ry, rz = build_expr(C_xx_R, C_xz_R), build_expr(C_yx_R, C_yz_R), build_expr(C_zx_R, C_zz_R)
        lx, ly, lz = build_expr(C_xx_L, C_xz_L), build_expr(C_yx_L, C_yz_L), build_expr(C_zx_L, C_zz_L)

        hide_R = f"y=y+(sin(t)*{base_eq}<0)*10000"
        hide_L = f"y=y+(sin(t)*{base_eq}>0)*10000"

        pos_str = f"{pos[0]:.3f} {pos[1]:.3f} {pos[2]:.3f}"
        target = f"@p[score_tick_min={frame},score_tick={frame}]"
        
        cmd_right = f"execute {target} ~ ~ ~ particleex parameter endRod {pos_str} 1 0 1 1 240 0 0 0 0 75 x={rx};z={rz};y={ry};{hide_R} 0.2 2\n"
        cmd_left  = f"execute {target} ~ ~ ~ particleex parameter endRod {pos_str} 1 0 1 1 240 0 0 0 0 75 x={lx};z={lz};y={ly};{hide_L} 0.2 2\n"

        f.write(f"# --- Frame {frame} ---\n")
        f.write(cmd_right)
        f.write(cmd_left)
        f.write("\n")

    f.write("# 循环重置\n")
    f.write(f"scoreboard players set @p[score_tick_min={total_frames + 1}] tick 1\n")

print(f"✅ 生成完毕！纯净旋转矩阵已实装。")