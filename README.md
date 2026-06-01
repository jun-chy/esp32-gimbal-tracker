# 视界一号 — ESP32 云台控制器 + YOLO 自动追踪系统

基于 YOLOv8 的实时人体检测与自动追踪系统，通过 PC 端视觉识别 + ESP32 舵机云台，实现对目标的自动锁定与跟踪。配备战术化 HUD 界面，支持键盘/手柄手动接管。

## 功能特性

- **YOLOv8 人体检测** — 实时识别画面中的人体目标，锁定最近目标并自动追踪
- **战术 HUD 界面** — 多彩科幻风格抬头显示器，包含俯仰角/水平角刻度、目标锁定框、系统状态指示
- **ESP32 舵机云台** — 双舵机（Pan/Tilt）平滑插值控制，角度 0°–180°
- **手动接管** — 键盘 WASD 或游戏手柄随时接管控制权，2.5 秒后自动恢复追踪
- **激光/蜂鸣控制** — 通过 ESP32 控制激光模块和蜂鸣器，锁定目标时自动蜂鸣警示
- **摄像头自适应** — 自动检测可用摄像头设备和最佳后端驱动
- **绝对角度伺服** — 基于摄像头 FOV 的角度误差计算，精确伺服跟踪
- **归位初始化** — 程序启动时云台自动归位到预设警戒姿态

## 硬件需求

| 组件 | 说明 |
|------|------|
| ESP32 开发板 | 作为 WiFi AP，接收控制指令 |
| 舵机 ×2 | 引脚 4（Pan）、引脚 5（Tilt） |
| 激光模块 | 引脚 13 |
| 蜂鸣器 | 引脚 25 |
| USB 摄像头 | 连接 PC，用于视觉识别 |
| PC | 运行 YOLO 推理 + HUD 渲染 |

## 软件依赖

### PC 端（Python）

```bash
pip install ultralytics opencv-python numpy keyboard inputs
```

| 库 | 用途 |
|----|------|
| `ultralytics` | YOLOv8 目标检测 |
| `opencv-python` | 摄像头采集与 HUD 渲染 |
| `numpy` | 数值计算 |
| `keyboard` | 键盘输入（可选） |
| `inputs` | 游戏手柄输入（可选） |

### ESP32 端（Arduino）

需要安装以下 Arduino 库：

- `ArduinoJson` — JSON 解析
- `ESP32Servo` — 舵机控制
- `Network` — TCP Server

## 硬件接线

```
ESP32 引脚分配：
  GPIO 4  → 舵机 1 (Pan, 水平)
  GPIO 5  → 舵机 2 (Tilt, 俯仰)
  GPIO 13 → 激光模块
  GPIO 25 → 蜂鸣器
```

## 快速开始

### 1. 烧录 ESP32 固件

将 `这是要烧录进去单片机的代码，复制然后烧录就好.txt` 中的代码复制到 Arduino IDE，编译并烧录到 ESP32 开发板。

烧录完成后，ESP32 会创建一个名为 `ESP32_Robot` 的 WiFi 热点，密码为 `12345678`。

### 2. 连接 ESP32 WiFi

PC 端连接到 `ESP32_Robot` 热点，ESP32 的默认 IP 为 `192.168.4.1`。

### 3. 下载 YOLO 模型

```bash
# 下载 yolov8n.pt 到项目目录
# 或运行以下 Python 代码自动下载：
python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"
```

### 4. 运行主程序

```bash
python Atomic_recognize_track.py
```

### 5. 摄像头检测（如遇到问题）

如果摄像头无法正常打开，运行诊断脚本：

```bash
python find_camera.py
```

## 操作说明

| 按键 | 功能 |
|------|------|
| `W` / `A` / `S` / `D` | 手动控制云台方向 |
| `T` | 开启/关闭自动追踪（哨兵模式） |
| `L` | 切换激光开关 |
| `B` | 手动蜂鸣测试 |
| `Q` | 退出程序 |

手柄支持：方向键控制云台，A/B/X/Y 对应激光/蜂鸣操作。

## 核心配置

在 `Atomic_recognize_track.py` 中可修改以下参数：

```python
ESP32_IP = "192.168.4.1"    # ESP32 IP 地址
CAMERA_INDEX = 0             # 摄像头索引
CAMERA_FOV_H = 45            # 摄像头水平视场角
CAMERA_FOV_V = 45            # 摄像头垂直视场角
INIT_PAN = 90                # 初始水平角度
INIT_TILT = 60               # 初始俯仰角度
DETECT_CLASSES = [0]         # 检测类别 (0=person)
TRACKING_DEADZONE = 15       # 追踪死区 (像素)
LOCK_THRESHOLD = 40          # 锁定阈值 (像素)
```

> **重要提示：** `CAMERA_FOV_H` 和 `CAMERA_FOV_V` 需要根据实际摄像头视场角设置，直接影响追踪精度。

## HUD 状态说明

| 状态 | 颜色 | 含义 |
|------|------|------|
| STANDBY | 绿色 | 待机，未开启追踪 |
| SEARCHING | 青色 | 哨兵模式下搜索目标 |
| OVERRIDE | 橙色 | 人工接管中 |
| LOCKED | 红色 | 目标已锁定 |

## 项目结构

```
├── Atomic_recognize_track.py          # 主程序（YOLO追踪 + HUD）
├── 这是要烧录进去单片机的代码...       # ESP32 Arduino 固件
├── find_camera.py                     # 摄像头快速检测
├── camera_test.py                     # 摄像头诊断工具
├── find_camera_subprocess.py          # 子进程摄像头检测
├── test_camera.py                     # 摄像头测试（含RealSense）
├── yolov8n.pt                         # YOLOv8 模型（需自行下载）
└── 说明文档.txt                        # 使用说明
```

## 通信协议

PC 端通过 TCP Socket 向 ESP32 发送 JSON 指令：

```json
// 舵机控制
{"cmd": "servo", "pan": 90, "tilt": 60}

// 激光控制
{"cmd": "laser", "state": 1}

// 蜂鸣器
{"cmd": "buzzer", "freq": 2000, "duration": 150}
```

## 常见问题

**Q: 摄像头打不开？**
运行 `find_camera.py` 检测可用摄像头，确认 `CAMERA_INDEX` 设置正确。

**Q: 连接不上 ESP32？**
确认 PC 已连接 `ESP32_Robot` WiFi 热点，IP 地址为 `192.168.4.1`。

**Q: 追踪不准确？**
调整 `CAMERA_FOV_H`、`CAMERA_FOV_V` 以匹配实际摄像头视场角，调整 `INVERT_X`/`INVERT_Y` 修正方向。

## License

MIT
