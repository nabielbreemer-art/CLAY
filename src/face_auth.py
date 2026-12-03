"""
CLAY FACE ID
================================================
Mesin verifikasi wajah untuk membuka CLAY. Semua proses berjalan
LOKAL di laptopmu -- tidak ada foto/embedding yang dikirim ke
layanan luar.

Komponen:

  * Detektor wajah : YuNet  (OpenCV Zoo, Apache-2.0, ~230 KB)
  * Pengenal wajah : SFace  (OpenCV Zoo, Apache-2.0, ~38 MB)
    Keduanya dijalankan lewat cv2.FaceDetectorYN / cv2.FaceRecognizerSF,
    jadi TIDAK butuh dlib / CMake / compiler C++.

  * Penyimpanan    : data/face/owner_face.json -- hanya "embedding"
    (deretan 128 angka per frame), BUKAN foto. Meski begitu ini tetap
    data biometrik: jangan di-commit ke git (sudah ada di .gitignore).

Alur singkat:

  enroll(frames)  -> dipakai SEKALI saat pertama kali (atau saat daftar
                     ulang). Menyimpan template wajah pemilik.
  verify(frames)  -> dipakai setiap CLAY dibuka. Menerima "burst" frame
                     dari kamera, memeriksa (1) wajah cocok dengan
                     pemilik dan (2) liveness sederhana: kepala harus
                     ditengokkan sedikit lalu kembali lurus.

Tentang liveness (anti-foto):
  Foto datar yang diputar/digoyang hampir tidak mengubah posisi relatif
  hidung terhadap kedua mata, sedangkan wajah 3D asli berubah jelas saat
  menengok. Pengecekan ini menahan serangan "tempel foto/layar HP yang
  diam" -- tetapi BUKAN perlindungan penuh terhadap video rekaman atau
  topeng 3D. Anggap ini pengaman tingkat laptop pribadi, bukan
  pengaman tingkat bank.

Konfigurasi opsional lewat .env (semua ada default):

  FACE_MATCH_THRESHOLD=0.42     batas kemiripan cosine (makin tinggi makin ketat)
  FACE_LIVENESS=true            false = matikan cek tengok kepala
  FACE_LIVENESS_MIN_YAW=0.15    seberapa jauh kepala harus menengok
  FACE_MAX_FAILS=5              gagal berapa kali sebelum dikunci sementara
"""

import hashlib
import json
import os
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np


# =========================================
# PATH & KONSTANTA
# =========================================

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MODEL_DIR = os.path.join(PROJECT_ROOT, "models", "face")
FACE_DATA_DIR = os.path.join(PROJECT_ROOT, "data", "face")
FACE_STORE_PATH = os.path.join(FACE_DATA_DIR, "owner_face.json")
ACCESS_LOG_PATH = os.path.join(PROJECT_ROOT, "logs", "face_access.log")

# Hash & ukuran di bawah diambil dari berkas pointer Git-LFS resmi
# repositori opencv/opencv_zoo, jadi unduhan yang rusak/dimodifikasi
# akan ditolak.
MODEL_SPECS = {
    "detector": {
        "file": "face_detection_yunet_2023mar.onnx",
        "url": (
            "https://github.com/opencv/opencv_zoo/raw/main/models/"
            "face_detection_yunet/face_detection_yunet_2023mar.onnx"
        ),
        "sha256": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        "size": 232589,
    },
    "recognizer": {
        "file": "face_recognition_sface_2021dec.onnx",
        "url": (
            "https://github.com/opencv/opencv_zoo/raw/main/models/"
            "face_recognition_sface/face_recognition_sface_2021dec.onnx"
        ),
        "sha256": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        "size": 38696353,
    },
}

STORE_VERSION = 1
MODEL_TAG = "yunet2023mar+sface2021dec"

# Frame dianggap "menghadap lurus" kalau |yaw| di bawah ini.
FRONTAL_YAW = 0.15
# Wajah minimal selebar ini dibanding lebar frame (kalau lebih kecil = terlalu jauh).
MIN_FACE_WIDTH_RATIO = 0.15
# Kalau ada wajah kedua sebesar ini (rasio luas) dibanding wajah utama -> ambigu.
SECOND_FACE_AREA_RATIO = 0.5

MAX_FRAMES = 16
MIN_VALID_VERIFY = 5
MIN_VALID_ENROLL = 6
MAX_TEMPLATES = 14
# Frame pendaftaran dibuang kalau kemiripannya ke "pusat" wajah di bawah ini.
ENROLL_OUTLIER_SIM = 0.30
# Kemiripan minimum antar dua frame menghadap lurus saat pendaftaran.
ENROLL_PAIR_MIN_SIM = 0.25


# =========================================
# KONFIGURASI (dibaca dari .env saat dipanggil)
# =========================================

def _env_float(name, default):
    try:
        return float(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def _env_int(name, default):
    try:
        return int(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def match_threshold():
    return _env_float("FACE_MATCH_THRESHOLD", 0.42)


def liveness_enabled():
    return os.getenv("FACE_LIVENESS", "true").strip().lower() not in {
        "0", "false", "no", "off"
    }


def liveness_min_yaw():
    return _env_float("FACE_LIVENESS_MIN_YAW", 0.15)


def max_fails():
    return max(1, _env_int("FACE_MAX_FAILS", 5))


# =========================================
# ERROR & HASIL
# =========================================

class FaceAuthError(Exception):
    """Masalah teknis (model tidak ada, OpenCV belum terpasang, data rusak)."""


@dataclass
class Result:
    ok: bool
    code: str
    message: str
    retry_after: int = 0
    detail: dict = field(default_factory=dict)  # hanya untuk log, tidak dikirim ke browser


@dataclass
class FrameResult:
    ok: bool
    code: str = "ok"
    embedding: "np.ndarray | None" = None
    yaw: float = 0.0


# =========================================
# UNDUH & VERIFIKASI MODEL
# =========================================

def _sha256_of(path):
    digest = hashlib.sha256()

    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def _model_is_valid(path, spec):
    if not os.path.isfile(path):
        return False

    if os.path.getsize(path) != spec["size"]:
        return False

    return _sha256_of(path) == spec["sha256"]


def _manual_download_hint():
    lines = [
        "Unduh manual kedua berkas ini lalu taruh di folder:",
        f"  {MODEL_DIR}",
    ]

    for spec in MODEL_SPECS.values():
        lines.append(f"  - {spec['file']}  <-  {spec['url']}")

    return "\n".join(lines)


def ensure_models(log=print):
    """
    Memastikan kedua model ada di models/face/ dan hash-nya benar.
    Kalau belum ada, diunduh otomatis (butuh internet sekali saja).

    Return: (path_detector, path_recognizer)
    """

    os.makedirs(MODEL_DIR, exist_ok=True)

    paths = {}

    for key, spec in MODEL_SPECS.items():
        path = os.path.join(MODEL_DIR, spec["file"])

        if _model_is_valid(path, spec):
            paths[key] = path
            continue

        log(f"[Face ID] Mengunduh model {spec['file']} ...")

        temp_path = path + ".part"

        try:
            request = urllib.request.Request(
                spec["url"],
                headers={"User-Agent": "CLAY-FaceID/1.0"},
            )

            with urllib.request.urlopen(request, timeout=90) as response, \
                    open(temp_path, "wb") as out_file:

                while True:
                    chunk = response.read(1024 * 256)

                    if not chunk:
                        break

                    out_file.write(chunk)

        except Exception as error:
            _silent_remove(temp_path)
            raise FaceAuthError(
                f"Gagal mengunduh model wajah ({spec['file']}): {error}\n"
                + _manual_download_hint()
            )

        if not _model_is_valid(temp_path, spec):
            _silent_remove(temp_path)
            raise FaceAuthError(
                f"Berkas {spec['file']} yang terunduh tidak lolos "
                "pemeriksaan hash/ukuran (rusak atau sudah berubah di server).\n"
                + _manual_download_hint()
            )

        os.replace(temp_path, path)
        paths[key] = path
        log(f"[Face ID] {spec['file']} siap.")

    return paths["detector"], paths["recognizer"]


def _silent_remove(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


# =========================================
# GEOMETRI (fungsi murni, mudah diuji)
# =========================================

def yaw_ratio(landmarks):
    """
    Perkiraan seberapa menoleh sebuah wajah, dari 5 landmark YuNet:
    [mata kanan, mata kiri, hidung, sudut mulut kanan, sudut mulut kiri],
    masing-masing (x, y).

    Nilainya = (posisi-x hidung - titik tengah kedua mata) / jarak antar mata.
    Menghadap lurus ~ 0. Menengok ke satu sisi -> bergeser ke +/-.
    Tandanya bergantung arah menoleh dan sengaja TIDAK dipakai; yang
    dipakai hanya selisih antar frame, jadi tidak peduli kamera
    di-mirror atau tidak.
    """

    pts = np.asarray(landmarks, dtype=np.float32).reshape(5, 2)

    right_eye, left_eye, nose = pts[0], pts[1], pts[2]

    eye_distance = abs(float(left_eye[0] - right_eye[0]))

    if eye_distance < 1e-3:
        return 0.0

    eye_mid_x = float(right_eye[0] + left_eye[0]) / 2.0

    return (float(nose[0]) - eye_mid_x) / eye_distance


def cosine(a, b):
    """Kemiripan cosine dua vektor yang sudah ter-normalisasi."""
    return float(np.dot(a, b))


def _normalize(vector):
    vector = np.asarray(vector, dtype=np.float32).flatten()
    norm = float(np.linalg.norm(vector))

    if norm < 1e-9:
        return vector

    return vector / norm


# =========================================
# ENGINE (OpenCV YuNet + SFace)
# =========================================

class OpenCVFaceEngine:
    """
    Membungkus detektor + pengenal wajah OpenCV. Satu instance dipakai
    bersama oleh semua request; objek cv2 tidak aman dipakai paralel,
    jadi setiap pemakaian dikunci dengan lock.
    """

    def __init__(self, log=print):
        try:
            import cv2
        except ImportError as error:
            raise FaceAuthError(
                "OpenCV belum terpasang. Jalankan: "
                "pip install -r requirements.txt"
            ) from error

        if not (hasattr(cv2, "FaceDetectorYN") and hasattr(cv2, "FaceRecognizerSF")):
            raise FaceAuthError(
                "Versi OpenCV terlalu lama (butuh 4.8 ke atas). "
                "Jalankan: pip install -U opencv-python-headless"
            )

        self._cv2 = cv2
        self._lock = threading.Lock()

        detector_path, recognizer_path = ensure_models(log=log)

        try:
            self._detector = cv2.FaceDetectorYN.create(
                detector_path, "", (320, 320), 0.85, 0.3, 5000
            )
            self._recognizer = cv2.FaceRecognizerSF.create(recognizer_path, "")
        except Exception as error:
            raise FaceAuthError(f"Gagal memuat model wajah: {error}") from error

    def analyse(self, image_bytes):
        cv2 = self._cv2

        array = np.frombuffer(image_bytes, dtype=np.uint8)
        image = cv2.imdecode(array, cv2.IMREAD_COLOR) if array.size else None

        if image is None:
            return FrameResult(False, "bad_image")

        height, width = image.shape[:2]
        longest = max(height, width)

        if longest > 960:
            scale = 960.0 / longest
            image = cv2.resize(
                image,
                (int(width * scale), int(height * scale)),
                interpolation=cv2.INTER_AREA,
            )
            height, width = image.shape[:2]

        with self._lock:
            self._detector.setInputSize((width, height))
            _, faces = self._detector.detect(image)

            if faces is None or len(faces) == 0:
                return FrameResult(False, "no_face")

            faces = sorted(faces, key=lambda f: float(f[2]) * float(f[3]), reverse=True)
            main = faces[0]

            if len(faces) > 1:
                main_area = float(main[2]) * float(main[3])
                second_area = float(faces[1][2]) * float(faces[1][3])

                if main_area > 0 and second_area / main_area >= SECOND_FACE_AREA_RATIO:
                    return FrameResult(False, "multiple_faces")

            if float(main[2]) / float(width) < MIN_FACE_WIDTH_RATIO:
                return FrameResult(False, "too_far")

            face_row = np.ascontiguousarray(main[:15], dtype=np.float32)

            aligned = self._recognizer.alignCrop(image, face_row)
            feature = self._recognizer.feature(aligned)

        return FrameResult(
            ok=True,
            embedding=_normalize(feature),
            yaw=yaw_ratio(face_row[4:14]),
        )

    def locate(self, image_bytes):
        """
        Hanya mencari posisi wajah (kotak + 5 landmark) untuk animasi
        visual di layar scan. TIDAK membuat embedding, tidak menyentuh
        data wajah terdaftar, dan tidak dihitung sebagai percobaan.

        Mengembalikan dict dengan koordinat ter-normalisasi 0..1, atau None.
        """

        cv2 = self._cv2

        array = np.frombuffer(image_bytes, dtype=np.uint8)
        image = cv2.imdecode(array, cv2.IMREAD_COLOR) if array.size else None

        if image is None:
            return None

        height, width = image.shape[:2]

        if height < 16 or width < 16:
            return None

        with self._lock:
            self._detector.setInputSize((width, height))
            _, faces = self._detector.detect(image)

        if faces is None or len(faces) == 0:
            return None

        main = sorted(faces, key=lambda f: float(f[2]) * float(f[3]), reverse=True)[0]

        x, y, w, h = (float(v) for v in main[:4])
        points = np.asarray(main[4:14], dtype=np.float32).reshape(5, 2)

        return {
            "box": [x / width, y / height, w / width, h / height],
            "points": [[float(px) / width, float(py) / height] for px, py in points],
            "yaw": round(yaw_ratio(points), 3),
            "score": round(float(main[14]), 3) if len(main) > 14 else 1.0,
        }


_engine = None
_engine_lock = threading.Lock()


def get_engine():
    global _engine

    with _engine_lock:
        if _engine is None:
            _engine = OpenCVFaceEngine()

        return _engine


def locate_face(image_bytes):
    """Posisi wajah untuk animasi visual (lihat OpenCVFaceEngine.locate)."""

    return get_engine().locate(image_bytes)


def set_engine(engine):
    """Dipakai test untuk menyuntik engine palsu (atau reset dengan None)."""
    global _engine

    with _engine_lock:
        _engine = engine


# =========================================
# PENYIMPANAN TEMPLATE WAJAH
# =========================================

def is_enrolled():
    return os.path.isfile(FACE_STORE_PATH)


def load_templates():
    """
    Return: np.ndarray bentuk (n, 128), ter-normalisasi.

    PENTING: kalau berkas ada tetapi rusak, ini MELEMPAR error -- bukan
    dianggap "belum terdaftar". Kalau tidak, berkas yang dirusak bisa
    dipakai orang lain untuk membuka halaman pendaftaran dan
    mendaftarkan wajahnya sendiri.
    """

    try:
        with open(FACE_STORE_PATH, "r", encoding="utf-8") as handle:
            data = json.load(handle)

        vectors = [_normalize(item["v"]) for item in data["templates"]]
        matrix = np.vstack(vectors).astype(np.float32)

    except (OSError, ValueError, KeyError, TypeError) as error:
        raise FaceAuthError(
            "Data wajah rusak atau tidak terbaca. Kalau memang mau daftar "
            f"ulang, hapus manual berkas ini lalu buka CLAY lagi:\n  {FACE_STORE_PATH}"
        ) from error

    if matrix.ndim != 2 or matrix.shape[0] == 0 or matrix.shape[1] != 128:
        raise FaceAuthError(
            "Format data wajah tidak valid. Hapus manual berkas ini untuk "
            f"daftar ulang:\n  {FACE_STORE_PATH}"
        )

    return matrix


def _save_templates(embeddings, yaws):
    os.makedirs(FACE_DATA_DIR, exist_ok=True)

    payload = {
        "version": STORE_VERSION,
        "model": MODEL_TAG,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "templates": [
            {"v": [round(float(x), 6) for x in emb], "yaw": round(float(y), 4)}
            for emb, y in zip(embeddings, yaws)
        ],
    }

    temp_path = FACE_STORE_PATH + ".tmp"

    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)

    os.replace(temp_path, FACE_STORE_PATH)

    try:
        os.chmod(FACE_STORE_PATH, 0o600)
    except OSError:
        pass


def delete_enrollment():
    _silent_remove(FACE_STORE_PATH)


# =========================================
# LOG AKSES
# =========================================

def log_access(status, code, detail=""):
    """Catat setiap percobaan buka CLAY (tanpa menyimpan gambar)."""

    try:
        os.makedirs(os.path.dirname(ACCESS_LOG_PATH), exist_ok=True)

        line = f"{datetime.now().isoformat(timespec='seconds')} | {status} | {code}"

        if detail:
            line += f" | {detail}"

        with open(ACCESS_LOG_PATH, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    except OSError:
        pass


# =========================================
# LOCKOUT (anti tebak-tebakan)
# =========================================

_attempt_lock = threading.Lock()
_attempts = {"fails": 0, "level": 0, "locked_until": 0.0}


def lockout_remaining():
    """Sisa detik terkunci sementara (0 = tidak terkunci)."""

    with _attempt_lock:
        return max(0, int(round(_attempts["locked_until"] - time.monotonic())))


def _register_failure():
    with _attempt_lock:
        _attempts["fails"] += 1

        if _attempts["fails"] >= max_fails():
            _attempts["level"] += 1
            _attempts["fails"] = 0

            duration = min(60 * (2 ** (_attempts["level"] - 1)), 900)
            _attempts["locked_until"] = time.monotonic() + duration

            return duration

    return 0


def _register_success():
    with _attempt_lock:
        _attempts.update({"fails": 0, "level": 0, "locked_until": 0.0})


def reset_lockout():
    _register_success()


# =========================================
# PESAN UNTUK PENGGUNA
# =========================================

_FRAME_MESSAGES = {
    "no_face": "Wajah tidak terdeteksi. Pastikan wajahmu terlihat jelas dan cahaya cukup.",
    "multiple_faces": "Terdeteksi lebih dari satu wajah. Pastikan hanya kamu yang ada di depan kamera.",
    "too_far": "Wajah terlalu jauh. Dekatkan wajahmu ke kamera.",
    "bad_image": "Gambar dari kamera tidak terbaca. Coba lagi.",
}


def _dominant_frame_problem(results):
    """Masalah paling sering di antara frame yang gagal (untuk pesan ke user)."""

    counts = {}

    for item in results:
        if not item.ok:
            counts[item.code] = counts.get(item.code, 0) + 1

    if not counts:
        return "no_face"

    return max(counts, key=counts.get)


def _analyse_all(frames):
    engine = get_engine()

    return [engine.analyse(data) for data in frames[:MAX_FRAMES]]


# =========================================
# ENROLL (DAFTAR WAJAH)
# =========================================

def enroll(frames):
    """
    Mendaftarkan wajah pemilik dari beberapa frame (idealnya sambil
    menghadap lurus lalu menengok pelan ke kiri/kanan, supaya template
    mencakup beberapa sudut).
    """

    if not frames:
        return Result(False, "no_frames", "Tidak ada gambar yang diterima.")

    results = _analyse_all(frames)
    valid = [r for r in results if r.ok]

    if len(valid) < MIN_VALID_ENROLL:
        code = _dominant_frame_problem(results)

        return Result(
            False,
            code,
            _FRAME_MESSAGES.get(code, _FRAME_MESSAGES["no_face"])
            + f" (wajah terbaca di {len(valid)} dari {len(results)} gambar, "
              f"butuh minimal {MIN_VALID_ENROLL})",
        )

    frontal = [r for r in valid if abs(r.yaw) <= FRONTAL_YAW]

    if len(frontal) < 3:
        return Result(
            False,
            "not_frontal",
            "Kurang gambar saat kamu menghadap lurus ke kamera. "
            "Mulai dengan menghadap lurus beberapa detik.",
        )

    # Semua frame menghadap lurus HARUS saling mirip (orang yang sama).
    # Memeriksa pasangan, bukan hanya jarak ke "pusat": kalau dua orang
    # berbeda ikut terekam, pusatnya jatuh di antara keduanya dan
    # pemeriksaan pusat saja akan meloloskan mereka berdua.
    front_matrix = np.vstack([r.embedding for r in frontal])
    pair_sims = front_matrix @ front_matrix.T

    if float(pair_sims.min()) < ENROLL_PAIR_MIN_SIM:
        return Result(
            False,
            "inconsistent",
            "Wajah yang terbaca tidak konsisten. Pastikan hanya kamu yang "
            "ada di depan kamera selama pendaftaran, lalu coba lagi.",
        )

    # Pusat wajah dihitung dari frame yang menghadap lurus, lalu frame
    # menoleh yang terlalu jauh dari pusat dibuang.
    centroid = _normalize(np.mean([r.embedding for r in frontal], axis=0))

    kept = [r for r in valid if cosine(r.embedding, centroid) >= ENROLL_OUTLIER_SIM]

    if len(kept) < MIN_VALID_ENROLL or len(kept) < 0.5 * len(valid):
        return Result(
            False,
            "inconsistent",
            "Wajah yang terbaca tidak konsisten. Pastikan hanya kamu yang "
            "ada di depan kamera selama pendaftaran, lalu coba lagi.",
        )

    kept = kept[:MAX_TEMPLATES]

    _save_templates([r.embedding for r in kept], [r.yaw for r in kept])
    _register_success()
    log_access("ENROLL", "ok", f"templates={len(kept)}")

    return Result(
        True,
        "enrolled",
        "Wajah berhasil didaftarkan.",
        detail={"templates": len(kept)},
    )


# =========================================
# VERIFY (BUKA CLAY)
# =========================================

def verify(frames):
    remaining = lockout_remaining()

    if remaining > 0:
        return Result(
            False,
            "locked",
            f"Terlalu banyak percobaan gagal. Coba lagi dalam {remaining} detik.",
            retry_after=remaining,
        )

    if not is_enrolled():
        return Result(False, "not_enrolled", "Wajah belum didaftarkan.")

    templates = load_templates()

    if not frames:
        return Result(False, "no_frames", "Tidak ada gambar yang diterima.")

    results = _analyse_all(frames)
    valid = [r for r in results if r.ok]

    # --- Masalah kamera/pencahayaan: TIDAK dihitung sebagai percobaan gagal ---

    if len(valid) < MIN_VALID_VERIFY:
        code = _dominant_frame_problem(results)
        log_access("RETRY", code, f"valid={len(valid)}/{len(results)}")

        return Result(False, code, _FRAME_MESSAGES.get(code, _FRAME_MESSAGES["no_face"]))

    frontal = [r for r in valid if abs(r.yaw) <= FRONTAL_YAW]

    if len(frontal) < 2:
        log_access("RETRY", "not_frontal", f"valid={len(valid)}")

        return Result(
            False,
            "not_frontal",
            "Mulai dengan menghadap lurus ke kamera, lalu tengok pelan dan kembali lurus.",
        )

    # --- Identitas ---

    threshold = match_threshold()

    sims = [float(np.max(templates @ r.embedding)) for r in frontal]
    matched = sum(1 for s in sims if s >= threshold)
    median_sim = float(np.median(sims))

    identity_ok = (
        matched >= 2
        and matched / len(frontal) >= 0.6
        and median_sim >= threshold
    )

    # --- Liveness ---

    yaws = [r.yaw for r in valid]
    yaw_range = max(yaws) - min(yaws)

    liveness_ok = (not liveness_enabled()) or yaw_range >= liveness_min_yaw()

    detail = {
        "frontal": len(frontal),
        "matched": matched,
        "median_sim": round(median_sim, 3),
        "yaw_range": round(yaw_range, 3),
    }
    detail_text = " ".join(f"{k}={v}" for k, v in detail.items())

    if not identity_ok:
        locked_for = _register_failure()
        log_access("FAIL", "mismatch", detail_text)

        message = "Wajah tidak cocok."

        if locked_for:
            message = (
                "Terlalu banyak percobaan gagal. "
                f"Dikunci sementara selama {locked_for} detik."
            )

        return Result(False, "mismatch", message, retry_after=locked_for, detail=detail)

    if not liveness_ok:
        locked_for = _register_failure()
        log_access("FAIL", "liveness", detail_text)

        message = (
            "Gerakan kepala tidak terdeteksi. Tengok kepalamu pelan ke satu "
            "sisi (sekitar 30 derajat) lalu kembali lurus, jangan menunjukkan foto."
        )

        if locked_for:
            message = (
                "Terlalu banyak percobaan gagal. "
                f"Dikunci sementara selama {locked_for} detik."
            )

        return Result(False, "liveness", message, retry_after=locked_for, detail=detail)

    _register_success()
    log_access("OK", "verified", detail_text)

    return Result(True, "verified", "Wajah cocok.", detail=detail)