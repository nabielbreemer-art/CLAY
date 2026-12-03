"""
CLAY -- ACTION TOOLS (TOOL YANG BISA "BERTINDAK")
====================================================

Beda dengan src/tools.py (calculate, read_file, web_search --
semuanya cuma MEMBACA informasi), modul ini berisi tool yang
benar-benar MELAKUKAN sesuatu: menulis file, menjalankan kode
Python, dan mengirim email.

KENAPA DIPISAH DARI src/tools.py, DAN KENAPA ADA SAKLAR ON/OFF:
-----------------------------------------------------------------
CLAY ditujukan untuk dipakai banyak user publik (multi-user).
Tool yang bisa "bertindak" -- terutama menjalankan kode -- punya
risiko keamanan nyata kalau diaktifkan begitu saja untuk semua
orang: potensi menjalankan kode berbahaya di server, membaca
data user lain, atau memakai tool email untuk spam/phishing.

Karena itu:

  1. Seluruh action tools di modul ini TIDAK AKAN diaktifkan
     sama sekali kecuali kamu (pemilik) mengisi eksplisit di
     .env:
         ENABLE_ACTION_TOOLS=true

  2. run_python() dijalankan di SUBPROCESS terpisah (bukan di
     proses Flask utama), dengan environment yang di-strip
     (TIDAK mewarisi GROQ_API_KEY, TAVILY_API_KEY, SECRET_KEY,
     dll dari proses utama), working directory dikunci ke
     folder workspace/, dan timeout keras. ==> Ini BUKAN
     sandbox sempurna (masih Python biasa di OS yang sama),
     jadi tetap disarankan hanya nyalakan ini kalau CLAY
     dipakai untuk kalangan terbatas/terpercaya, bukan publik
     anonim sepenuhnya.

  3. send_email() TIDAK menerima alamat tujuan dari model sama
     sekali -- selalu terkirim ke email milik user yang sedang
     login (diset lewat set_current_user_email() dari brain.py
     di awal setiap giliran chat). Ini mencegah tool ini
     disalahgunakan untuk mengirim email ke pihak ketiga lewat
     prompt injection.
"""

import os
import smtplib
import subprocess
import sys
from email.mime.text import MIMEText


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKSPACE_DIR = os.path.join(PROJECT_ROOT, "workspace")

MAX_WRITE_CHARS = 20000
MAX_PYTHON_OUTPUT_CHARS = 4000
PYTHON_TIMEOUT_SECONDS = 10


def _ensure_workspace():
    os.makedirs(WORKSPACE_DIR, exist_ok=True)


def actions_enabled():
    """
    True kalau pemilik CLAY sudah eksplisit mengaktifkan action
    tools lewat .env. Dicek di runtime (bukan sekali saat import)
    supaya perubahan .env + restart server langsung berlaku.
    """

    return os.getenv("ENABLE_ACTION_TOOLS", "false").strip().lower() in (
        "1", "true", "yes", "on"
    )


# =========================================
# KONTEKS USER YANG SEDANG CHAT
# =========================================
#
# Diset oleh brain.py (lewat set_current_user_email) SEBELUM
# tool-calling loop untuk giliran chat ini dimulai. send_email()
# membaca dari sini, BUKAN dari argumen yang dikirim model --
# supaya model tidak bisa "memilih sendiri" alamat tujuan email.
#

_current_user_email = {"value": None}


def set_current_user_email(email):
    _current_user_email["value"] = email


def _resolve_target_path(filename):
    """Sama seperti di tools.py: kunci path ke dalam WORKSPACE_DIR."""

    if not filename or ".." in filename:
        return None

    target_path = os.path.abspath(os.path.join(WORKSPACE_DIR, filename))

    if not target_path.startswith(os.path.abspath(WORKSPACE_DIR)):
        return None

    return target_path


# =========================================
# ACTION TOOL 1: WRITE FILE
# =========================================

def write_file(filename, content):
    """
    Membuat atau menimpa file teks di dalam folder workspace/.
    Dibatasi ukuran (MAX_WRITE_CHARS) supaya tidak dipakai untuk
    membanjiri disk server.
    """

    _ensure_workspace()

    target_path = _resolve_target_path(filename)

    if target_path is None:
        return {
            "success": False,
            "error": (
                "Nama file tidak valid. Hanya boleh menulis file "
                "di dalam folder workspace/."
            ),
        }

    content = content or ""

    truncated = False
    if len(content) > MAX_WRITE_CHARS:
        content = content[:MAX_WRITE_CHARS]
        truncated = True

    try:
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as file:
            file.write(content)
    except OSError as error:
        return {"success": False, "error": f"Gagal menulis file: {error}"}

    return {
        "success": True,
        "filename": filename,
        "bytes_written": len(content),
        "truncated": truncated,
    }


# =========================================
# ACTION TOOL 2: RUN PYTHON (SANDBOXED)
# =========================================

_BLOCKED_MODULE_NAMES = (
    "os", "sys", "subprocess", "socket", "shutil", "ctypes",
    "importlib", "multiprocessing", "threading", "signal",
    "pathlib", "pty", "pickle", "requests", "urllib",
)


def _looks_dangerous(code):
    """
    Pengecekan tambahan lapis pertama (bukan satu-satunya lapis
    keamanan -- lihat juga env stripping & cwd lock di run_python)
    untuk menolak kode yang JELAS mencoba mengakses modul
    berbahaya, sebelum kode itu sempat dijalankan sama sekali.
    """

    lowered = code.lower()

    for module_name in _BLOCKED_MODULE_NAMES:
        if f"import {module_name}" in lowered or f"from {module_name}" in lowered:
            return module_name

    return None


def run_python(code):
    """
    Menjalankan potongan kode Python di SUBPROCESS terpisah yang:
      - working directory-nya dikunci ke folder workspace/
      - TIDAK mewarisi environment variable proses utama (jadi
        tidak bisa membaca GROQ_API_KEY dkk lewat os.environ,
        SEANDAINYA modul os berhasil lolos pengecekan di atas)
      - dibatasi waktu (PYTHON_TIMEOUT_SECONDS)
      - output (stdout/stderr) dibatasi panjangnya

    CATATAN JUJUR: ini bukan sandbox tingkat container/VM. Kalau
    CLAY akan dipakai publik luas, disarankan tool ini tetap
    OFF (default), atau jalankan CLAY di dalam container
    terisolasi (mis. Docker) supaya proses Python di sini benar-
    benar terkurung.
    """

    if not actions_enabled():
        return {
            "success": False,
            "error": "Tool run_python tidak aktif (ENABLE_ACTION_TOOLS belum diaktifkan).",
        }

    _ensure_workspace()

    blocked = _looks_dangerous(code)
    if blocked:
        return {
            "success": False,
            "error": (
                f"Kode ditolak: mengimpor modul '{blocked}' tidak "
                "diizinkan di tool run_python demi keamanan."
            ),
        }

    minimal_env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
    }

    try:
        result = subprocess.run(
            [sys.executable, "-I", "-c", code],
            cwd=WORKSPACE_DIR,
            env=minimal_env,
            capture_output=True,
            text=True,
            timeout=PYTHON_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": f"Kode dihentikan: melebihi batas waktu {PYTHON_TIMEOUT_SECONDS} detik.",
        }
    except Exception as error:
        return {"success": False, "error": f"Gagal menjalankan kode: {error}"}

    stdout = (result.stdout or "")[:MAX_PYTHON_OUTPUT_CHARS]
    stderr = (result.stderr or "")[:MAX_PYTHON_OUTPUT_CHARS]

    return {
        "success": result.returncode == 0,
        "exit_code": result.returncode,
        "stdout": stdout,
        "stderr": stderr,
    }


# =========================================
# ACTION TOOL 3: SEND EMAIL (KE DIRI SENDIRI)
# =========================================

def send_email(subject, body):
    """
    Mengirim email HANYA ke alamat email milik user yang sedang
    chat (diset lewat set_current_user_email di brain.py) --
    model TIDAK bisa memilih alamat tujuan lain, untuk mencegah
    penyalahgunaan sebagai alat spam/phishing lewat prompt
    injection dari konten pihak ketiga (mis. hasil web_search).

    Butuh konfigurasi SMTP di .env:
        SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM
    """

    if not actions_enabled():
        return {
            "success": False,
            "error": "Tool send_email tidak aktif (ENABLE_ACTION_TOOLS belum diaktifkan).",
        }

    target_email = _current_user_email["value"]

    if not target_email:
        return {
            "success": False,
            "error": "Tidak diketahui email user yang sedang chat.",
        }

    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = os.getenv("SMTP_PORT", "587").strip()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from = os.getenv("SMTP_FROM", smtp_user).strip()

    if not (smtp_host and smtp_user and smtp_password):
        return {
            "success": False,
            "error": (
                "Fitur kirim email belum dikonfigurasi. Isi "
                "SMTP_HOST, SMTP_USER, SMTP_PASSWORD (dan opsional "
                "SMTP_PORT, SMTP_FROM) di .env."
            ),
        }

    message = MIMEText(body or "", _charset="utf-8")
    message["Subject"] = subject or "(Tanpa subjek)"
    message["From"] = smtp_from
    message["To"] = target_email

    try:
        with smtplib.SMTP(smtp_host, int(smtp_port), timeout=10) as server:
            server.starttls()
            server.login(smtp_user, smtp_password)
            server.sendmail(smtp_from, [target_email], message.as_string())
    except Exception as error:
        return {"success": False, "error": f"Gagal mengirim email: {error}"}

    return {
        "success": True,
        "sent_to": target_email,
        "subject": subject,
    }


# =========================================
# TOOL SCHEMAS (FORMAT GROQ / OPENAI)
# =========================================
#
# Fungsi ini dipanggil dari src/tools.py untuk digabung ke
# TOOL_SCHEMAS/TOOL_FUNCTIONS utama, TAPI HANYA kalau
# actions_enabled() True.
#

ACTION_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Membuat atau menimpa file teks di dalam folder "
                "workspace/ milik CLAY. Gunakan ketika pengguna "
                "minta dibuatkan file, catatan, kode, atau hasil "
                "kerja disimpan ke file."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {
                        "type": "string",
                        "description": "Nama file tujuan, contoh: 'hasil.txt'",
                    },
                    "content": {
                        "type": "string",
                        "description": "Isi lengkap yang akan ditulis ke file.",
                    },
                },
                "required": ["filename", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_python",
            "description": (
                "Menjalankan potongan kode Python singkat untuk "
                "membantu menghitung, mengolah data, atau membuat "
                "prototipe logika. Kode berjalan di lingkungan "
                "terbatas (tanpa akses jaringan/modul sistem), "
                "cocok untuk perhitungan/analisis, BUKAN untuk "
                "akses sistem file di luar workspace/."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Kode Python yang akan dijalankan.",
                    }
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_email",
            "description": (
                "Mengirim email ke alamat email AKUN PENGGUNA YANG "
                "SEDANG CHAT (bukan ke alamat lain). Gunakan kalau "
                "pengguna minta dikirimi ringkasan, hasil kerja, "
                "atau catatan lewat email ke dirinya sendiri."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Subjek email."},
                    "body": {"type": "string", "description": "Isi email."},
                },
                "required": ["subject", "body"],
            },
        },
    },
]


ACTION_TOOL_FUNCTIONS = {
    "write_file": write_file,
    "run_python": run_python,
    "send_email": send_email,
}
