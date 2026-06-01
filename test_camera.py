"""摄像头诊断 - 跳过 MSMF，优先 DSHOW"""
import cv2
import time

print("OpenCV version:", cv2.__version__)
print()

indices = [1, 0, 2]
backends = [("DSHOW(DirectShow)", cv2.CAP_DSHOW), ("ANY", cv2.CAP_ANY)]

found_idx = None
found_backend_name = None

for idx in indices:
    for name, backend in backends:
        print(f"尝试 Camera({idx}, {name})...", flush=True, end=" ")
        try:
            cap = cv2.VideoCapture(idx, backend)
            ok = cap.isOpened()
            print("opened" if ok else "failed", flush=True)
            if ok:
                frame = None
                for _ in range(20):
                    ret, f = cap.read()
                    if ret and f is not None:
                        frame = f
                        break
                    time.sleep(0.05)
                if frame is not None:
                    print(f"  => 成功! 画面 {frame.shape}", flush=True)
                    cap.release()
                    found_idx = idx
                    found_backend_name = name
                    break
                else:
                    print(f"  => 已打开但读取不到画面", flush=True)
                    cap.release()
        except Exception as e:
            print(f"error: {e}", flush=True)
    if found_idx is not None:
        break

if found_idx is None:
    print("\n=== Standard backends failed! ===")
    try:
        import pyrealsense2 as rs
        print("检测到 Intel RealSense SDK，尝试 RealSense...")
        ctx = rs.context()
        devices = ctx.query_devices()
        if len(devices) > 0:
            for i, dev in enumerate(devices):
                print(f"  RealSense 设备 {i}: {dev.get_info(rs.camera_info.name)}")
            found_idx = "realsense"
            found_backend_name = "RealSense"
        else:
            print("  RealSense SDK 已安装但未检测到设备")
    except ImportError:
        print("  pyrealsense2 未安装")
        print("  安装命令: pip install pyrealsense2")

print(f"\n最终结果: {found_idx} via {found_backend_name}" if found_idx else "\n所有摄像头未找到！")
