"""
CLAY FACE ID -- VERSI TERMINAL
================================================
Dipakai oleh src/main.py (mode CLI) supaya CLAY di terminal juga
tidak bisa dibuka tanpa scan wajah. Memakai webcam lewat OpenCV dan
logika verifikasi yang SAMA dengan versi web (src/face_auth.py).
"""

import os
import sys
import time

from src import face_auth


FRAME_COUNT = 10
FRAME_INTERVAL = 0.4

# (jumlah frame, instruksi) -- sama seperti halaman web: lurus -> tengok -> lurus
STEPS = [
    (4, "Menghadap lurus ke kamera..."),
    (4, "Tengok kepala pelan ke satu sisi..."),
    (2, "Kembali menghadap lurus..."),
]


def _open_camera(cv2, index=0):
    backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform.startswith("win") else [cv2.CAP_ANY]

    for backend in backends:
        capture = cv2.VideoCapture(index, backend)

        if capture.isOpened():
            return capture

        capture.release()

    return None


def capture_frames(camera_index=None):
    """Ambil beberapa frame dari webcam sambil memberi instruksi ke user."""

    if camera_index is None:
        try:
            camera_index = int(os.getenv("CLAY_CAMERA_INDEX", "0").strip() or 0)
        except ValueError:
            camera_index = 0

    try:
        import cv2
    except ImportError as error:
        raise face_auth.FaceAuthError(
            "OpenCV belum terpasang. Jalankan: pip install -r requirements.txt"
        ) from error

    capture = _open_camera(cv2, camera_index)

    if capture is None:
        raise face_auth.FaceAuthError(
            "Kamera tidak bisa dibuka (mungkin sedang dipakai aplikasi lain)."
        )

    frames = []

    try:
        for _ in range(8):          # buang frame awal: kamera masih menyesuaikan cahaya
            capture.read()

        for count, instruction in STEPS:
            print(f"  {instruction}")

            for _ in range(count):
                ok, frame = capture.read()

                if ok:
                    encoded_ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])

                    if encoded_ok:
                        frames.append(buffer.tobytes())

                time.sleep(FRAME_INTERVAL)

    finally:
        capture.release()

    return frames


def require_face_unlock():
    """
    Meminta scan wajah di terminal. Return True kalau cocok.
    Dipanggil sekali di awal src/main.py.
    """

    print("\n[Face ID] CLAY terkunci. Scan wajah untuk masuk.")

    if not face_auth.is_enrolled():
        print(
            "[Face ID] Wajah belum didaftarkan.\n"
            "          Jalankan dulu:  python src/web.py\n"
            "          lalu daftarkan wajahmu di browser, setelah itu CLI bisa dipakai."
        )
        return False

    for attempt in range(1, 4):
        remaining = face_auth.lockout_remaining()

        if remaining > 0:
            print(f"[Face ID] Terkunci sementara. Coba lagi dalam {remaining} detik.")
            return False

        try:
            print(f"[Face ID] Percobaan {attempt}/3 -- bersiap...")
            time.sleep(1.0)

            frames = capture_frames()
            result = face_auth.verify(frames)

        except face_auth.FaceAuthError as error:
            print(f"[Face ID] {error}")
            return False

        if result.ok:
            print("[Face ID] Cocok. Selamat datang.\n")
            return True

        print(f"[Face ID] {result.message}")

        if result.code == "locked":
            return False

    print("[Face ID] Gagal 3 kali. CLAY ditutup.")
    return False