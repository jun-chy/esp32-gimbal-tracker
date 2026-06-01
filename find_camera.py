"""快速检测可用摄像头 - 逐个测试不卡死"""
import cv2
import time

print("检测可用摄像头...")
backends = [
    ("DSHOW", cv2.CAP_DSHOW),
    ("VFW", cv2.CAP_VFW),
    ("MSMF", cv2.CAP_MSMF),
]

for idx in [1, 0, 2, 3]:
    for name, backend in backends:
        print(f"  Camera({idx}, {name})...", flush=True, end=" ")
        try:
            cap = cv2.VideoCapture(idx, backend)
            ok = cap.isOpened()
            if ok:
                ret, frame = cap.read()
                if ret and frame is not None and frame.shape[0] > 0 and frame.shape[1] > 0:
                    print(f"OK! 分辨率: {frame.shape[1]}x{frame.shape[0]}", flush=True)
                    cap.release()
                    print(f"\n推荐设置: CAMERA_INDEX = {idx}, backend = cv2.CAP_{name}")
                    exit(0)
            cap.release()
            print("失败", flush=True)
        except Exception as e:
            print(f"error: {e}", flush=True)

print("\n未找到可用摄像头！")
