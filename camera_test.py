"""
摄像头诊断脚本
"""
import cv2
import time

print("=" * 50)
print("摄像头诊断工具")
print("=" * 50)

backends = [
    ("CAP_ANY", cv2.CAP_ANY),
    ("CAP_MSMF", cv2.CAP_MSMF),
    ("CAP_DSHOW", cv2.CAP_DSHOW),
    ("CAP_VFW", cv2.CAP_VFW),
]

indices = [0, 1, 2, 3, 4]
results = {}

for idx in indices:
    print(f"\n--- 索引 {idx} ---")
    results[idx] = None
    for name, backend in backends:
        cap = cv2.VideoCapture(idx, backend)
        if cap.isOpened():
            ok = False
            for _ in range(30):
                ret, frame = cap.read()
                if ret and frame is not None:
                    ok = True
                    break
            cap.release()
            if ok:
                print(f"  成功: {name} | 画面={frame.shape}")
                results[idx] = (name, backend)
                break
            else:
                print(f"  已打开({name})但读取超时")
        else:
            print(f"  失败: {name}")

print("\n" + "=" * 50)
print("诊断结果:")
for idx, r in results.items():
    if r:
        print(f"  摄像头 {idx}: {r[0]}")
    else:
        print(f"  摄像头 {idx}: 未找到")
print("=" * 50)
