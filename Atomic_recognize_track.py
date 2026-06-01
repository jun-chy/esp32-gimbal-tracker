"""
ESP32 云台控制器 + YOLO 自动追踪系统 (终极机甲 HUD V2.7 初始归位版)
界面升级：去除多余文本，加入青色/白色/橙色/红色等多层次色彩搭配，
         贯穿十字缩短至倒角边界，呈现纯粹的实战化战术视野。
功能升级：增加程序启动时的云台物理归位初始化。

按键说明:
  T = 开/关 自动追踪目标
  W/A/S/D = 丝滑控制云台
  Q = 退出 | L = 切换激光 | B = 蜂鸣
"""

import threading
import socket
import json
import time
import queue
import concurrent.futures
import cv2
import numpy as np

# 导入 YOLO 库
try:
    from ultralytics import YOLO
    HAS_YOLO = True
except ImportError:
    HAS_YOLO = False
    print("[警告] ultralytics 库未安装。")

try:
    import inputs
    HAS_GAMEPAD = True
except ImportError:
    HAS_GAMEPAD = False

try:
    import keyboard
    HAS_KEYBOARD = True
except ImportError:
    HAS_KEYBOARD = False

# ==================== 核心配置 ====================
ESP32_IP = "192.168.4.1"
ESP32_PORT = 8080
CAMERA_INDEX = 0

# --- 云台初始警戒姿态 ---
INIT_PAN = 90              # 初始水平角度
INIT_TILT = 60            # 初始俯仰角度

# --- 硬件视场角 (非常关键的参数) ---
CAMERA_FOV_H = 45          # 摄像头的水平视场角
CAMERA_FOV_V = 45          # 摄像头的垂直视场角

# --- 丝滑控制参数 ---
SERVO_MAX_SPEED = 1.5
SMOOTHING_FACTOR = 0.30
SERVO_NETWORK_RATE = 0.05

# --- 自动追踪配置 ---
DETECT_CLASSES = [0]            # person 人体检测 (COCO ID: 0)
TRACK_CLASSES = [0]             # 追踪目标: 人体
INVERT_X = False
INVERT_Y = True

# --- 锁定与死区配置 ---
TRACKING_DEADZONE = 15
LOCK_THRESHOLD = 40
BUZZ_COOLDOWN = 3.0
OVERRIDE_TIME = 2.5

# ==================== ESP32 通信 ====================
def esp32_send(cmd_dict):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(2)
        s.connect((ESP32_IP, ESP32_PORT))
        s.sendall((json.dumps(cmd_dict, separators=(',', ':')) + '\n').encode())
        time.sleep(0.03)
        try: s.recv(1024)
        except: pass
        s.close()
    except Exception: pass

class CommandThread(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.queue = queue.Queue()
    def send(self, cmd): self.queue.put(cmd)
    def run(self):
        while True: esp32_send(self.queue.get())

class SmoothServoThread(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        # 初始化为设定的起始角度
        self.pan, self.tilt = float(INIT_PAN), float(INIT_TILT)
        self.target_pan, self.target_tilt = float(INIT_PAN), float(INIT_TILT)
        self.mode = "MANUAL"
        self.x_dir, self.y_dir = 0, 0
        self.last_sent_pan, self.last_sent_tilt = INIT_PAN, INIT_TILT

    def set_manual_direction(self, x, y):
        self.mode = "MANUAL"
        self.x_dir = x
        self.y_dir = y

    def set_auto_offset(self, angle_x, angle_y):
        self.mode = "AUTO"
        self.target_pan = self.pan + angle_x
        self.target_tilt = self.tilt + angle_y

    def run(self):
        last_send_time = 0
        while True:
            time.sleep(0.016)

            if self.mode == "MANUAL":
                self.target_pan += self.x_dir * SERVO_MAX_SPEED
                self.target_tilt += self.y_dir * SERVO_MAX_SPEED

            self.target_pan = max(0.0, min(180.0, self.target_pan))
            self.target_tilt = max(0.0, min(180.0, self.target_tilt))

            self.pan += (self.target_pan - self.pan) * SMOOTHING_FACTOR
            self.tilt += (self.target_tilt - self.tilt) * SMOOTHING_FACTOR

            now = time.time()
            if now - last_send_time >= SERVO_NETWORK_RATE:
                p, t = int(self.pan), int(self.tilt)
                if p != self.last_sent_pan or t != self.last_sent_tilt:
                    esp32_send({"cmd": "servo", "pan": p, "tilt": t})
                    self.last_sent_pan, self.last_sent_tilt = p, t
                last_send_time = now

# ==================== 手柄线程 ====================
class GamepadThread(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.hat_x, self.hat_y = 0, 0
        self.buttons = []
    def run(self):
        while True:
            try:
                events = inputs.get_gamepad()
                with self.lock:
                    for e in events:
                        if e.code == "ABS_HAT0X": self.hat_x = e.state
                        elif e.code == "ABS_HAT0Y": self.hat_y = e.state
                        elif e.code in ("BTN_SOUTH", "BTN_WEST", "BTN_NORTH", "BTN_EAST"):
                            if e.state == 1: self.buttons.append(e.code)
            except: time.sleep(1)
    def get_state(self):
        with self.lock:
            hx, hy, btns = self.hat_x, self.hat_y, list(self.buttons)
            self.buttons.clear()
        return hx, hy, btns

# ==================== 摄像头读取线程 ====================
class CameraThread(threading.Thread):
    def __init__(self, cap):
        super().__init__(daemon=True)
        self.cap = cap
        self.lock = threading.Lock()
        self.frame = None
        self.ready = False
    def run(self):
        while True:
            ret, frame = self.cap.read()
            if ret and frame is not None:
                with self.lock:
                    self.frame = frame
                    self.ready = True
            else:
                time.sleep(0.01)
    def get_frame(self):
        with self.lock:
            if self.ready:
                self.ready = False
                return self.frame
        return None

# ==================== 标线绘制 (多彩精简 HUD) ====================
def draw_hud(frame, pan, tilt, laser, tracking_enabled, is_overridden, is_locked):
    h, w = frame.shape[:2]
    cx, cy = w // 2, h // 2

    # --- 多彩调色板 (OpenCV 是 BGR 格式) ---
    base_green = (0, 180, 0)
    bright_green = (0, 255, 0)
    cyan = (255, 255, 0)        # 青色 (科技感主色调)
    dim_cyan = (150, 150, 0)    # 暗青色 (用于辅助网格)
    amber = (0, 165, 255)       # 橙色 (用于警报/接管)
    red = (0, 0, 255)           # 红色 (锁定/武器)
    white = (255, 255, 255)

    # 动态状态指示色
    if is_locked:
        color = red
        status_text = "SYS: LOCKED"
    elif is_overridden:
        color = amber
        status_text = "SYS: OVERRIDE"
    elif tracking_enabled:
        color = cyan
        status_text = "SYS: SEARCHING"
    else:
        color = bright_green
        status_text = "SYS: STANDBY"

    margin = 30  # 边界留白

    # --- 1. 十字细线 (只延伸到倒角位置) ---
    cv2.line(frame, (margin, cy), (w - margin, cy), dim_cyan, 1)
    cv2.line(frame, (cx, margin), (cx, h - margin), dim_cyan, 1)

    # --- 2. 四周科幻倒角 ---
    cl = 40
    t = 2

    cv2.line(frame, (margin, margin), (margin + cl, margin), bright_green, t)
    cv2.line(frame, (margin, margin), (margin, margin + cl), bright_green, t)
    cv2.line(frame, (w - margin, margin), (w - margin - cl, margin), bright_green, t)
    cv2.line(frame, (w - margin, margin), (w - margin, margin + cl), bright_green, t)
    cv2.line(frame, (margin, h - margin), (margin + cl, h - margin), bright_green, t)
    cv2.line(frame, (margin, h - margin), (margin, h - margin - cl), bright_green, t)
    cv2.line(frame, (w - margin, h - margin), (w - margin - cl, h - margin), bright_green, t)
    cv2.line(frame, (w - margin, h - margin), (w - margin, h - margin - cl), bright_green, t)

    # --- 3. 纵向滚动刻度线 (俯仰角 TILT) ---
    lx = w // 3
    rx = 2 * w // 3
    scale_spacing = 15

    start_deg_v = int(tilt) - 20
    end_deg_v = int(tilt) + 20

    for deg in range(start_deg_v, end_deg_v + 1):
        if deg % 2 == 0:
            y_pos = int(cy + (deg - tilt) * scale_spacing)
            if margin + 40 < y_pos < h - margin - 40:
                tick_len = 20 if deg % 10 == 0 else 8

                # 左侧
                cv2.line(frame, (lx, y_pos), (lx - tick_len, y_pos), cyan, 1)
                if deg % 10 == 0:
                    cv2.putText(frame, f"{deg:03d}", (lx - tick_len - 35, y_pos + 4), cv2.FONT_HERSHEY_PLAIN, 0.9, cyan, 1)

                # 右侧
                cv2.line(frame, (rx, y_pos), (rx + tick_len, y_pos), cyan, 1)
                if deg % 10 == 0:
                    cv2.putText(frame, f"{deg:03d}", (rx + tick_len + 5, y_pos + 4), cv2.FONT_HERSHEY_PLAIN, 0.9, cyan, 1)

    # 俯仰角游标指示器
    pts_left = np.array([[lx, cy], [lx - 8, cy - 6], [lx - 8, cy + 6]], np.int32)
    cv2.fillPoly(frame, [pts_left], color)
    pts_right = np.array([[rx, cy], [rx + 8, cy - 6], [rx + 8, cy + 6]], np.int32)
    cv2.fillPoly(frame, [pts_right], color)

    # --- 4. 横向滚动刻度线 (水平角 PAN) ---
    top_y = margin + 30
    start_deg_h = int(pan) - 25
    end_deg_h = int(pan) + 25

    for deg in range(start_deg_h, end_deg_h + 1):
        if deg % 2 == 0:
            x_pos = int(cx + (deg - pan) * scale_spacing)
            if margin + 40 < x_pos < w - margin - 40:
                tick_len = 15 if deg % 10 == 0 else 6

                cv2.line(frame, (x_pos, top_y), (x_pos, top_y - tick_len), cyan, 1)
                if deg % 10 == 0:
                    cv2.putText(frame, f"{deg:03d}", (x_pos - 12, top_y - tick_len - 5), cv2.FONT_HERSHEY_PLAIN, 0.9, cyan, 1)

    # 水平角游标指示器
    pts_top = np.array([[cx, top_y], [cx - 6, top_y - 8], [cx + 6, top_y - 8]], np.int32)
    cv2.fillPoly(frame, [pts_top], color)

    # --- 5. 数据排版 ---
    cv2.putText(frame, "OPTICAL TARGETING SYS V2.7", (margin + 10, margin + 20), cv2.FONT_HERSHEY_PLAIN, 1.0, cyan, 1)

    # 左下：云台遥测数据
    cv2.putText(frame, f"AZM (PAN) : {pan:03.1f}", (margin + 10, h - margin - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, cyan, 1)
    cv2.putText(frame, f"ELV (TILT): {tilt:03.1f}", (margin + 10, h - margin), cv2.FONT_HERSHEY_SIMPLEX, 0.5, cyan, 1)

    # 右下：武器与系统控制
    laser_text = "LASER: [ ARMED ]" if laser else "LASER: [ SAFE ]"
    laser_color = red if laser else white
    cv2.putText(frame, laser_text, (w - margin - 150, h - margin - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, laser_color, 2 if laser else 1)
    cv2.putText(frame, status_text, (w - margin - 150, h - margin), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

    return frame

# ==================== 主程序 ====================
def main():
    cmd_thread = CommandThread()
    cmd_thread.start()

    print("=" * 50)
    print("  正在初始化火控系统与物理机械结构...")
    # 发送归位指令让云台立即转到起始角度
    cmd_thread.send({"cmd": "servo", "pan": INIT_PAN, "tilt": INIT_TILT})
    time.sleep(0.5)  # 给舵机0.5秒的时间运转到位

    servo_thread = SmoothServoThread()
    servo_thread.start()

    gp = GamepadThread() if HAS_GAMEPAD else None
    if gp: gp.start()

    yolo_model = None
    if HAS_YOLO:
        print("  正在加载 YOLO 目标认知模块...")
        yolo_model = YOLO(r"d:\baiduwp\视界一号\yolov8n.pt")
        print("  YOLO 模型加载完成")

    print("  正在打开摄像头...")
    cap = None

    def _try_open(idx, backend):
        try:
            c = cv2.VideoCapture(idx, backend)
            if c.isOpened():
                for _ in range(10):
                    ret, f = c.read()
                    if ret and f is not None and f.shape[0] > 0:
                        return c
                    time.sleep(0.05)
                c.release()
        except Exception:
            pass
        return None

    for idx in [1, 0, 2]:
        if cap is not None:
            break
        for backend, name in [(cv2.CAP_DSHOW, "DSHOW"), (cv2.CAP_MSMF, "MSMF"), (cv2.CAP_VFW, "VFW")]:
            print(f"  尝试 Camera({idx}, {name})...", flush=True, end=" ")
            executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            try:
                future = executor.submit(_try_open, idx, backend)
                cap = future.result(timeout=5)
            except concurrent.futures.TimeoutError:
                print("超时", flush=True)
            finally:
                executor.shutdown(wait=False)
            if cap is not None:
                print("成功!", flush=True)
                break
            print("失败", flush=True)

    if cap is None:
        print("  [错误] 无法打开任何摄像头!")
        return
    print("  摄像头已就绪，启动读取线程...")
    cam_thread = CameraThread(cap)
    cam_thread.start()
    time.sleep(0.5)
    cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
    cap.set(cv2.CAP_PROP_EXPOSURE, -3)
    cap.set(cv2.CAP_PROP_FPS, 60)

    print("  创建 HUD 窗口...")
    cv2.namedWindow('HUD: Target Acquisition', cv2.WINDOW_NORMAL)
    cv2.resizeWindow('HUD: Target Acquisition', 960, 720)
    cv2.waitKey(1)
    print("  HUD 窗口已创建，等待首帧...")
    start_wait = time.time()
    while cam_thread.get_frame() is None:
        if time.time() - start_wait > 5:
            print("  [警告] 5秒内未收到摄像头画面，窗口可能黑屏")
            break
        time.sleep(0.1)
    print("  首帧已就绪，开始主循环")

    laser = False
    tracking_enabled = False
    last_buzz_time = 0
    override_timeout = 0
    t_pressed_last = False

    print("=" * 50)
    print("自动护卫拦截系统  视界一号原型机")
    print("  目标: 人体检测与胸口锁定")
    print("=" * 50)
    print("  W/S/A/D = 手动接管")
    print("  T = 开启/关闭  追踪")
    print("  L = 切换激光器")
    print("  B = 手动蜂鸣测试")
    print("=" * 50)

    fps_counter = 0
    fps_time = time.time()
    try:
        while True:
            frame = cam_thread.get_frame()
            if frame is None:
                time.sleep(0.005)
                continue

            h, w = frame.shape[:2]
            cx, cy = w // 2, h // 2

            manual_x, manual_y = 0, 0

            # ---- 1. 获取手动输入 ----
            if gp:
                hx, hy, btns = gp.get_state()
                for b in btns:
                    if b == "BTN_SOUTH":
                        laser = not laser
                        cmd_thread.send({"cmd": "laser", "state": 1 if laser else 0})
                    elif b == "BTN_WEST":
                        cmd_thread.send({"cmd": "buzzer", "freq": 2000, "duration": 100})
                    elif b == "BTN_EAST":
                        laser = False
                        cmd_thread.send({"cmd": "laser", "state": 0})
                if hx != 0: manual_x = -hx
                if hy != 0: manual_y = hy

            if HAS_KEYBOARD:
                try:
                    if keyboard.is_pressed('a'): manual_x = 1
                    if keyboard.is_pressed('d'): manual_x = -1
                    if keyboard.is_pressed('w'): manual_y = -1
                    if keyboard.is_pressed('s'): manual_y = 1

                    is_t_pressed = keyboard.is_pressed('t')
                    if is_t_pressed and not t_pressed_last:
                        tracking_enabled = not tracking_enabled
                        print(f" 哨兵模式: {'ON 开启' if tracking_enabled else 'OFF 关闭'}")
                    t_pressed_last = is_t_pressed
                except: pass

            # ---- 2. 判断人工接管状态 ----
            if manual_x != 0 or manual_y != 0:
                override_timeout = time.time() + OVERRIDE_TIME

            is_overridden = time.time() < override_timeout
            is_locked = False

            # ---- 3. AI 视觉处理与绝对角度计算 ----
            if tracking_enabled and yolo_model:
                results = yolo_model(frame, classes=DETECT_CLASSES, verbose=False)

                best_box = None
                min_dist = float('inf')

                for r in results:
                    for box in r.boxes:
                        x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                        bcx = (x1 + x2) / 2
                        cls_id = int(box.cls[0].cpu().numpy())

                        # 感知层：细框
                        cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), (0, 150, 0), 1)
                        cv2.putText(frame, f"ID:{cls_id}", (int(x1), int(y1)-5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 150, 0), 1)

                        # 决策层：锁定追踪类 (锁定胸口位置)
                        if cls_id in TRACK_CLASSES:
                            chest_y = y1 + (y2 - y1) * 0.28
                            dist = (bcx - cx) ** 2 + (chest_y - cy) ** 2
                            if dist < min_dist:
                                min_dist = dist
                                best_box = (x1, y1, x2, y2, bcx, chest_y, cls_id)

                if best_box:
                    x1, y1, x2, y2, bcx, chest_y, target_cls = best_box

                    # 追踪锁定的粗框与连线
                    cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255), 2)
                    cv2.line(frame, (cx, cy), (int(bcx), int(chest_y)), (0, 0, 255), 2)
                    cv2.circle(frame, (int(bcx), int(chest_y)), 6, (0, 0, 255), -1)
                    cv2.putText(frame, "TARGET: PERSON", (int(x1), int(y1)-20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 1)

                    err_x = cx - bcx
                    err_y = cy - chest_y

                    angle_err_x = err_x * (CAMERA_FOV_H / w)
                    angle_err_y = err_y * (CAMERA_FOV_V / h)

                    if INVERT_X: angle_err_x = -angle_err_x
                    if INVERT_Y: angle_err_y = -angle_err_y

                    if abs(err_x) < TRACKING_DEADZONE: angle_err_x = 0
                    if abs(err_y) < TRACKING_DEADZONE: angle_err_y = 0

                    if abs(err_x) < LOCK_THRESHOLD and abs(err_y) < LOCK_THRESHOLD:
                        is_locked = True
                        cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255), 3)

                        if not is_overridden and time.time() - last_buzz_time > BUZZ_COOLDOWN:
                            cmd_thread.send({"cmd": "buzzer", "freq": 1800, "duration": 150})
                            last_buzz_time = time.time()

                    if not is_overridden:
                        servo_thread.set_auto_offset(angle_err_x, angle_err_y)

            if is_overridden or not tracking_enabled:
                servo_thread.set_manual_direction(manual_x, manual_y)

            # ---- 4. 渲染画面 ----
            current_pan = servo_thread.pan
            current_tilt = servo_thread.tilt
            frame = draw_hud(frame, current_pan, current_tilt, laser, tracking_enabled, is_overridden, is_locked)
            cv2.imshow('HUD: Target Acquisition', frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'): break
            elif key == ord('l'):
                laser = not laser
                cmd_thread.send({"cmd": "laser", "state": 1 if laser else 0})
            elif key == ord('b'):
                cmd_thread.send({"cmd": "buzzer", "freq": 2000, "duration": 100})

            fps_counter += 1
            if time.time() - fps_time >= 2:
                print(f"  运行中... FPS: {fps_counter / (time.time() - fps_time):.1f}")
                fps_counter = 0
                fps_time = time.time()

    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        cv2.destroyAllWindows()
        print(" 系统已离线")

if __name__ == "__main__":
    main()