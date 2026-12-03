"""
Diagnostik Face ID:  python scripts/face_selftest.py
Mencoba kamera nomor 0-4, menilai kecerahan & deteksi wajah, dan menyimpan
satu foto per kamera ke scripts/_debug_cam*.jpg supaya bisa kamu lihat.
Hasil akhirnya menyebut nomor kamera terbaik -> isi CLAY_CAMERA_INDEX di .env
(hanya perlu untuk mode terminal; versi web punya pemilih kamera sendiri).
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import numpy as np
from src import face_auth

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    engine = face_auth.get_engine()
except face_auth.FaceAuthError as e:
    print("[GAGAL]", e); sys.exit(1)
print("[OK] OpenCV", cv2.__version__, "+ model wajah siap")
print("TUTUP OBS / Zoom / Teams dulu kalau sedang berjalan.")
print("Hadap lurus, lalu tengok pelan ke satu sisi dan kembali selama tes.\n")

backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF] if sys.platform.startswith("win") else [cv2.CAP_ANY]
best = None

for index in range(5):
    cap = None
    for backend in backends:
        c = cv2.VideoCapture(index, backend)
        if c.isOpened():
            cap = c; break
        c.release()
    if cap is None:
        continue

    for _ in range(15):
        cap.read(); time.sleep(0.05)

    codes, yaws, bright, saved = {}, [], [], False
    for _ in range(10):
        ok, frame = cap.read()
        if not ok or frame is None:
            codes["gagal_baca"] = codes.get("gagal_baca", 0) + 1
            time.sleep(0.4); continue
        bright.append(float(frame.mean()))
        if not saved:
            cv2.imwrite(os.path.join(HERE, f"_debug_cam{index}.jpg"), frame); saved = True
        okj, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        r = engine.analyse(buf.tobytes())
        codes[r.code] = codes.get(r.code, 0) + 1
        if r.ok: yaws.append(r.yaw)
        time.sleep(0.4)
    cap.release()

    found = codes.get("ok", 0)
    rng = (max(yaws) - min(yaws)) if yaws else 0
    print(f"kamera {index}: wajah terbaca {found}/10 | hasil {codes} | "
          f"kecerahan {np.mean(bright) if bright else 0:.0f}/255 | rentang tengok {rng:.2f}")
    if best is None or found > best[1]:
        best = (index, found)

print()
if best and best[1] > 0:
    print(f"[OK] Kamera terbaik: nomor {best[0]}  -> untuk mode terminal isi CLAY_CAMERA_INDEX={best[0]} di .env")
else:
    print("[GAGAL] Tidak ada kamera yang melihat wajah. Cek foto scripts/_debug_cam*.jpg, "
          "tutup aplikasi yang memakai kamera, dan nyalakan lampu.")