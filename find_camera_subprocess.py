"""子进程方式检测摄像头 - 避免主进程卡死，优先尝试不会挂的后端"""
import sys
sys.path.insert(0, r"C:\Users\lenovo\AppData\Local\Programs\Python\Python313\Lib\site-packages")

import cv2
import json

indexes_to_try = [1, 2, 0]

result = {"index": None, "backend": None}

for idx in indexes_to_try:
    # MSMF 先试（有时不卡），VFW 次之，DSHOW 最后（可能卡死）
    for backend, name in [(cv2.CAP_MSMF, "MSMF"), (cv2.CAP_VFW, "VFW"), (cv2.CAP_DSHOW, "DSHOW")]:
        try:
            cap = cv2.VideoCapture(idx, backend)
            ok = cap.isOpened()
            if ok:
                ret, frame = cap.read()
                if ret and frame is not None and frame.shape[0] > 0 and frame.shape[1] > 0:
                    result["index"] = idx
                    result["backend"] = name
                    result["resolution"] = f"{frame.shape[1]}x{frame.shape[0]}"
                    cap.release()
                    print(json.dumps(result))
                    sys.exit(0)
            cap.release()
        except:
            pass

# 都没找到
print(json.dumps(result))
sys.exit(1)
