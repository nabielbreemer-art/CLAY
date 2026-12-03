"""
CLAY -- MODE PROYEK (chat khusus satu proyek, terisolasi)
==========================================================

Sebuah percakapan bisa dijadikan "proyek" (Conversation.is_project).
Di mode ini:

  1. Percakapan itu punya folder proyek sendiri:
         workspace/projects/u<user_id>/c<conversation_id>/
     Isinya hasil unggahan ZIP/RAR/7Z/TAR (maks. 200 MB) dan file yang
     dibuat/diubah CLAY lewat tool project_write / project_edit.

  2. CLAY HANYA memakai konteks dari percakapan itu sendiri + isi folder
     proyeknya. Memori jangka panjang, memori jangka pendek global, dan
     percakapan/proyek lain TIDAK diambil (lihat think() di brain.py),
     dan isi chat proyek ini juga TIDAK ditulis ke memori global.

  3. Semua tool project_* terkunci ke folder proyek itu saja. CLAY tidak
     menyentuh laptop/komputer pengguna di luar folder tersebut dan tidak
     menjalankan kode apa pun. (BARU) CLAY hanya MEMERIKSA SINTAKS file
     (Python/JSON/Lua/Luau) lewat src/project_check.py; kode tidak dijalankan.

Keamanan ekstraksi arsip: path traversal ("../"), path absolut, symlink,
zip-bomb (batas total byte & jumlah file), dan folder sampah
(node_modules, .git, dst.) ditangani di sini.
"""

import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter

from src.intent import analyze_delivery

# (BARU) Pemeriksa sintaks untuk siklus tulis -> periksa -> perbaiki
from src.project_check import jenis_didukung, periksa_teks

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS_ROOT = os.path.join(PROJECT_ROOT, "workspace", "projects")   # lokasi LAMA: proyek yang sudah ada tetap di sini

# ---------------------------------------------------------------- batas

MAX_ARCHIVE_BYTES = 200 * 1024 * 1024          # batas unggahan: 200 MB
MAX_EXTRACTED_BYTES = 1024 * 1024 * 1024       # total setelah diekstrak (anti zip-bomb)
MAX_SINGLE_FILE_BYTES = 100 * 1024 * 1024
MAX_FILES = 40000

MAX_READ_CHARS = 30000                         # per panggilan project_read
MAX_WRITE_CHARS = 400000
MAX_SEARCH_FILE_BYTES = 2 * 1024 * 1024
MAX_VIEW_CHARS = 400000                        # isi file di jendela pratinjau
MAX_SEND_FILES = 12                            # kartu file per jawaban
MAX_CHECK_FILES = 300                          # (BARU) file per panggilan project_check

META_NAME = ".clay_project.json"
META_PREFIX = ".clay_"

# (BARU) Rencana kerja tersimpan per proyek (disimpan di folder proyek,
# tersembunyi seperti file meta lain karena diawali ".clay_").
PLAN_NAME = ".clay_plan.json"
MAX_PLAN_STEPS = 12                            # langkah per rencana
MAX_PLAN_TEXT = 200                            # panjang teks langkah/catatan
_PLAN_STATUS = ("belum", "sedang", "selesai", "batal")
_PLAN_TANDA = {"belum": "[ ]", "sedang": "[~]", "selesai": "[x]", "batal": "[-]"}

SKIP_DIRS = {
    "node_modules", ".git", ".svn", ".hg", "__pycache__", ".venv", "venv",
    ".idea", ".vs", "__macosx", ".gradle", ".pytest_cache", ".mypy_cache",
    ".cache",
}

BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".psd", ".mp3",
    ".wav", ".ogg", ".mp4", ".mov", ".avi", ".mkv", ".zip", ".rar", ".7z",
    ".gz", ".tar", ".pdf", ".exe", ".dll", ".so", ".dylib", ".bin", ".onnx",
    ".ttf", ".otf", ".woff", ".woff2", ".fbx", ".obj", ".blend", ".rbxl",
    ".rbxm", ".pyc", ".class", ".jar", ".unity3d", ".sqlite", ".db",
}

ARCHIVE_HELP = "ZIP, RAR, 7Z, TAR, TAR.GZ"


class ProjectError(Exception):
    """Error yang pesannya aman ditampilkan ke pengguna."""


# ---------------------------------------------------------------- path

def projects_root_baru():
    """
    Lokasi untuk proyek BARU: di luar folder CLAY, supaya workspace/ tidak penuh.

    Bawaan: folder sementara sistem (...\\Temp\\CLAY_proyek), dibersihkan otomatis
    (lihat bersihkan_proyek_lama). Ubah lewat CLAY_WORKSPACE_DIR di .env kalau
    mau folder tetap pilihanmu sendiri (tidak dibersihkan otomatis).
    """

    dasar = os.getenv("CLAY_WORKSPACE_DIR", "").strip()
    if dasar:
        return os.path.abspath(os.path.expanduser(dasar))
    return os.path.join(tempfile.gettempdir(), "CLAY_proyek")


def project_dir(user_id, conversation_id):
    sub = (f"u{int(user_id)}", f"c{int(conversation_id)}")

    # Proyek yang sudah ada di workspace/ lama tetap dipakai (kartu file lama tidak putus).
    lama = os.path.join(PROJECTS_ROOT, *sub)
    if os.path.isdir(lama):
        return lama

    return os.path.join(projects_root_baru(), *sub)


def _mtime_terbaru(path):
    """Waktu ubah terbaru di antara folder dan semua isinya."""

    terbaru = 0.0
    try:
        terbaru = os.path.getmtime(path)
    except OSError:
        return terbaru
    for akar, _dirs, files in os.walk(path):
        for nama in files:
            try:
                terbaru = max(terbaru, os.path.getmtime(os.path.join(akar, nama)))
            except OSError:
                pass
    return terbaru


def bersihkan_proyek_lama(hari=None):
    """
    Hapus folder proyek di lokasi sementara yang tidak berubah > `hari` hari
    (bawaan 14; CLAY_PROYEK_HARI di .env; 0 = jangan hapus).

    Aturan aman: hanya folder bernama u<angka>/c<angka> di dalam lokasi sementara
    bawaan. Folder workspace/ lama dan folder pilihanmu sendiri
    (CLAY_WORKSPACE_DIR) TIDAK PERNAH disentuh. Return jumlah folder yang dihapus.
    """

    if os.getenv("CLAY_WORKSPACE_DIR", "").strip():
        return 0

    if hari is None:
        try:
            hari = float(os.getenv("CLAY_PROYEK_HARI", "14"))
        except ValueError:
            hari = 14.0
    if hari <= 0:
        return 0

    akar = projects_root_baru()
    if not os.path.isdir(akar):
        return 0

    batas = time.time() - hari * 86400
    terhapus = 0

    for u in os.listdir(akar):
        pu = os.path.join(akar, u)
        if not (re.fullmatch(r"u\d+", u) and os.path.isdir(pu)):
            continue
        for c in os.listdir(pu):
            pc = os.path.join(pu, c)
            if not (re.fullmatch(r"c\d+", c) and os.path.isdir(pc)):
                continue
            if _mtime_terbaru(pc) < batas:
                _rmtree(pc)
                terhapus += 1

    return terhapus


def _rmtree(path):
    def _onerror(func, p, exc_info):
        try:
            os.chmod(p, 0o700)
            func(p)
        except OSError:
            pass
    shutil.rmtree(path, onerror=_onerror)


def delete_project(user_id, conversation_id):
    path = project_dir(user_id, conversation_id)
    if os.path.isdir(path):
        _rmtree(path)


def project_exists(root):
    return bool(root) and os.path.isdir(root)


def _safe_path(root, rel):
    """
    Gabungkan root + path relatif dari model/pengguna, dan pastikan hasilnya
    tetap di dalam root (tanpa '..', tanpa path absolut, tanpa symlink keluar).
    Return None kalau tidak aman.
    """

    rel = str(rel or "").replace("\\", "/").strip()
    if "\x00" in rel:
        return None
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        return None
    if parts and (":" in parts[0] or rel.startswith("/")):
        return None

    root_real = os.path.realpath(root)
    full = os.path.join(root_real, *parts) if parts else root_real
    full_real = os.path.realpath(full)

    try:
        if os.path.commonpath([root_real, full_real]) != root_real:
            return None
    except ValueError:
        return None

    return full


def _rel_ok_for_write(rel):
    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts:
        return False
    if parts[-1].startswith(META_PREFIX) or parts[0].startswith(META_PREFIX):
        return False
    if any(p.lower() in SKIP_DIRS for p in parts):
        return False
    return True


def _fmt_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def _is_binary_file(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in BINARY_EXTS:
        return True
    try:
        with open(path, "rb") as f:
            return b"\x00" in f.read(8192)
    except OSError:
        return True


# ---------------------------------------------------------------- ekstraksi

class _Budget:
    def __init__(self):
        self.files = 0
        self.bytes = 0
        self.skipped = 0

    def add_file(self):
        self.files += 1
        if self.files > MAX_FILES:
            raise ProjectError(
                f"Proyek berisi lebih dari {MAX_FILES:,} file (di luar folder "
                "sampah seperti node_modules). Hapus bagian yang tidak perlu "
                "lalu kirim ulang."
            )

    def add_bytes(self, n):
        self.bytes += n
        if self.bytes > MAX_EXTRACTED_BYTES:
            raise ProjectError(
                "Isi arsip setelah diekstrak lebih dari "
                f"{_fmt_size(MAX_EXTRACTED_BYTES)}. Arsip ditolak untuk "
                "melindungi penyimpanan."
            )


def _archive_kind(name):
    n = str(name or "").lower()
    if n.endswith(".zip"):
        return "zip"
    if n.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
        return "tar"
    if n.endswith((".rar", ".7z")):
        return "external"
    return None


def is_archive_name(name):
    return _archive_kind(name) is not None


def _member_parts(name):
    """
    Pecah nama anggota arsip jadi bagian path yang aman.
    Return (parts, status) -- status: "ok" | "skip" (folder sampah) | "unsafe".
    """

    n = str(name or "").replace("\\", "/")
    if "\x00" in n:
        return None, "unsafe"
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if not parts:
        return None, "skip"
    if any(p == ".." for p in parts) or ":" in parts[0]:
        return None, "unsafe"
    if any(p.lower() in SKIP_DIRS for p in parts):
        return None, "skip"
    if len(os.path.join(*parts)) > 240:
        return None, "skip"
    return parts, "ok"


def _copy_stream(src, dst_path, budget):
    os.makedirs(os.path.dirname(dst_path), exist_ok=True)
    written = 0
    with open(dst_path, "wb") as out:
        while True:
            chunk = src.read(1024 * 1024)
            if not chunk:
                break
            written += len(chunk)
            if written > MAX_SINGLE_FILE_BYTES:
                raise ProjectError(
                    f"Ada file di dalam arsip yang lebih besar dari "
                    f"{_fmt_size(MAX_SINGLE_FILE_BYTES)}."
                )
            budget.add_bytes(len(chunk))
            out.write(chunk)


def _extract_zip(archive_path, dest, budget):
    try:
        zf = zipfile.ZipFile(archive_path)
    except zipfile.BadZipFile:
        raise ProjectError("File ZIP rusak atau bukan ZIP yang valid.")

    with zf:
        infos = zf.infolist()
        declared = sum(i.file_size for i in infos if not i.is_dir())
        if declared > MAX_EXTRACTED_BYTES:
            raise ProjectError(
                f"Isi ZIP setelah diekstrak ({_fmt_size(declared)}) melebihi batas "
                f"{_fmt_size(MAX_EXTRACTED_BYTES)}."
            )

        for info in infos:
            if info.is_dir():
                continue

            # lewati symlink
            if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                budget.skipped += 1
                continue

            parts, status = _member_parts(info.filename)
            if status != "ok":
                budget.skipped += 1
                continue

            budget.add_file()
            target = os.path.join(dest, *parts)

            try:
                with zf.open(info) as src:
                    _copy_stream(src, target, budget)
            except ProjectError:
                raise
            except RuntimeError:
                raise ProjectError("ZIP ini diberi password/terenkripsi. Buka dulu lalu kirim ulang tanpa password.")
            except (OSError, zipfile.BadZipFile):
                budget.skipped += 1          # mis. nama file tidak valid di Windows


def _extract_tar(archive_path, dest, budget):
    try:
        tf = tarfile.open(archive_path, "r:*")
    except (tarfile.TarError, OSError):
        raise ProjectError("File TAR rusak atau formatnya tidak dikenali.")

    with tf:
        for member in tf:
            if not member.isfile():
                if not member.isdir():
                    budget.skipped += 1          # symlink, device, dll
                continue

            parts, status = _member_parts(member.name)
            if status != "ok":
                budget.skipped += 1
                continue

            budget.add_file()
            target = os.path.join(dest, *parts)
            try:
                src = tf.extractfile(member)
                if src is None:
                    budget.skipped += 1
                    continue
                with src:
                    _copy_stream(src, target, budget)
            except ProjectError:
                raise
            except OSError:
                budget.skipped += 1


def _external_candidates(archive_path, dest):
    """Daftar perintah untuk membuka RAR/7Z, urut dari yang paling mungkin."""

    win_paths = [
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
    ]
    win_rar = [
        r"C:\Program Files\WinRAR\UnRAR.exe",
        r"C:\Program Files (x86)\WinRAR\UnRAR.exe",
    ]

    out = []

    for exe in ("7z", "7za", "7zz"):
        found = shutil.which(exe)
        if found:
            out.append([found, "x", "-y", "-o" + dest, archive_path])
    for p in win_paths:
        if os.path.isfile(p):
            out.append([p, "x", "-y", "-o" + dest, archive_path])

    found = shutil.which("unrar")
    if found:
        out.append([found, "x", "-o+", "-y", archive_path, dest + os.sep])
    for p in win_rar:
        if os.path.isfile(p):
            out.append([p, "x", "-o+", "-y", archive_path, dest + os.sep])

    # bsdtar / tar bawaan Windows 10+ (libarchive) bisa membuka RAR & 7Z
    for exe in ("bsdtar", "tar"):
        found = shutil.which(exe)
        if found:
            out.append([found, "-xf", archive_path, "-C", dest])

    return out


def _sanitize_tree(dest, budget):
    """Bersihkan hasil ekstraksi tool eksternal: buang symlink, folder sampah, hitung batas."""

    dest_real = os.path.realpath(dest)
    for dp, dns, fns in os.walk(dest, topdown=True):
        keep = []
        for d in dns:
            full = os.path.join(dp, d)
            if os.path.islink(full):
                os.unlink(full)
                budget.skipped += 1
            elif d.lower() in SKIP_DIRS:
                _rmtree(full)
                budget.skipped += 1
            else:
                keep.append(d)
        dns[:] = keep

        for fn in fns:
            full = os.path.join(dp, fn)
            if os.path.islink(full):
                os.unlink(full)
                budget.skipped += 1
                continue
            real = os.path.realpath(full)
            if os.path.commonpath([dest_real, real]) != dest_real:
                os.unlink(full)
                budget.skipped += 1
                continue
            budget.add_file()
            size = os.path.getsize(full)
            if size > MAX_SINGLE_FILE_BYTES:
                raise ProjectError(
                    f"Ada file di dalam arsip yang lebih besar dari {_fmt_size(MAX_SINGLE_FILE_BYTES)}."
                )
            budget.add_bytes(size)


def _extract_external(archive_path, dest, budget, original_name):
    candidates = _external_candidates(archive_path, dest)
    last_err = ""

    for cmd in candidates:
        # bersihkan sisa percobaan sebelumnya
        for entry in os.listdir(dest):
            p = os.path.join(dest, entry)
            if os.path.isdir(p) and not os.path.islink(p):
                _rmtree(p)
            else:
                os.unlink(p)
        try:
            res = subprocess.run(
                cmd, capture_output=True, text=True, timeout=900,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            last_err = str(error)
            continue

        if res.returncode == 0 and os.listdir(dest):
            _sanitize_tree(dest, budget)
            return
        last_err = (res.stderr or res.stdout or "").strip()[:200]

    ext = os.path.splitext(original_name)[1].lower()
    raise ProjectError(
        f"CLAY belum bisa membuka file {ext} ini karena tidak ada program ekstraksi yang cocok "
        "di komputer server. Pasang 7-Zip (7-zip.org) atau WinRAR lalu restart CLAY, "
        "atau cukup kirim proyeknya sebagai .zip."
        + (f" (Detail: {last_err})" if last_err else "")
    )


def _flatten_single_root(dest):
    """Kalau arsip berisi satu folder induk saja ("MyGame/..."), naikkan isinya."""

    entries = os.listdir(dest)
    if len(entries) != 1:
        return
    inner = os.path.join(dest, entries[0])
    if not os.path.isdir(inner) or os.path.islink(inner):
        return
    holder = dest + ".flat"
    if os.path.exists(holder):
        _rmtree(holder)
    os.replace(inner, holder)
    os.rmdir(dest)
    os.replace(holder, dest)


# ---------------------------------------------------------------- Roblox (.rbxlx / .rbxmx)

_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _clean_name(name):
    n = _BAD_NAME.sub("_", str(name or "").strip()).strip(". ")
    return (n or "_")[:80]


def _script_ext(cls):
    if cls == "LocalScript":
        return ".client.luau"
    if cls == "Script":
        return ".server.luau"
    return ".luau"


_SCRIPT_CLASSES = {"Script", "LocalScript", "ModuleScript"}


def _parse_rbx_xml(xml_path, out_dir):
    """
    Ekstrak semua script dari file Roblox XML (.rbxlx / .rbxmx) ke folder
    biasa + tulis daftar hirarki instance (_STRUKTUR.txt). Return jumlah script.
    """

    os.makedirs(out_dir, exist_ok=True)
    stack = []
    tree_lines = []
    scripts = 0
    used = set()
    MAX_TREE_LINES = 20000
    MAX_SCRIPTS = 5000

    try:
        for event, el in ET.iterparse(xml_path, events=("start", "end")):
            tag = el.tag

            if event == "start":
                if tag == "Item":
                    stack.append({"cls": el.get("class") or "?", "name": None, "source": None, "listed": False})
                continue

            if tag in ("string", "ProtectedString") and stack:
                prop = el.get("name")
                if prop == "Name":
                    stack[-1]["name"] = el.text or ""
                elif prop == "Source":
                    stack[-1]["source"] = el.text or ""
                el.clear()

            elif tag == "Properties" and stack:
                cur = stack[-1]
                if not cur["listed"] and len(tree_lines) < MAX_TREE_LINES and len(stack) <= 10:
                    tree_lines.append("  " * (len(stack) - 1) + f"{cur['cls']} {cur['name'] or '?'}")
                cur["listed"] = True

            elif tag == "Item" and stack:
                cur = stack.pop()
                if cur["cls"] in _SCRIPT_CLASSES and cur["source"] is not None and scripts < MAX_SCRIPTS:
                    chain = [_clean_name(a["name"]) for a in stack] + [_clean_name(cur["name"])]
                    rel = os.path.join(*chain[:-1], chain[-1] + _script_ext(cur["cls"])) if len(chain) > 1 \
                        else chain[0] + _script_ext(cur["cls"])
                    base = rel
                    n = 2
                    while rel.lower() in used:
                        rel = base[: -len(_script_ext(cur["cls"]))] + f" ({n})" + _script_ext(cur["cls"])
                        n += 1
                    used.add(rel.lower())
                    target = os.path.join(out_dir, rel)
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with open(target, "w", encoding="utf-8", newline="") as f:
                        f.write(cur["source"][:1_000_000])
                    scripts += 1
                el.clear()
    except ET.ParseError:
        tree_lines.append("[peringatan] file XML tidak bisa dibaca sampai habis (rusak/terpotong)")

    if len(tree_lines) >= MAX_TREE_LINES:
        tree_lines.append("... (daftar dipotong)")

    with open(os.path.join(out_dir, "_STRUKTUR.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(tree_lines))

    return scripts


def _convert_roblox(dest):
    """Cari file place/model Roblox. Return (jumlah_script, [file_biner_yang_tidak_terbaca])."""

    total_scripts = 0
    binary = []
    xml_files = []

    for dp, dns, fns in os.walk(dest):
        dns[:] = [d for d in dns if d.lower() not in SKIP_DIRS and d != "_roblox_scripts"]
        for fn in fns:
            low = fn.lower()
            if low.endswith((".rbxl", ".rbxm", ".rbxlx", ".rbxmx")):
                full = os.path.join(dp, fn)
                try:
                    with open(full, "rb") as f:
                        head = f.read(16)
                except OSError:
                    continue
                if head.startswith(b"<roblox!"):
                    binary.append(os.path.relpath(full, dest).replace(os.sep, "/"))
                elif low.endswith((".rbxlx", ".rbxmx")) or head.lstrip().startswith(b"<roblox"):
                    xml_files.append(full)

    for full in xml_files[:5]:
        stem = _clean_name(os.path.splitext(os.path.basename(full))[0])
        out_dir = os.path.join(dest, "_roblox_scripts", stem)
        total_scripts += _parse_rbx_xml(full, out_dir)

    return total_scripts, binary


# ---------------------------------------------------------------- impor

def import_archive(archive_path, original_name, root):
    """
    Ekstrak arsip ke folder proyek `root` (MENGGANTI isi proyek sebelumnya).
    Return dict ringkasan. Raise ProjectError kalau gagal.
    """

    size = os.path.getsize(archive_path)
    if size > MAX_ARCHIVE_BYTES:
        raise ProjectError(
            f"Ukuran arsip {_fmt_size(size)} melebihi batas {_fmt_size(MAX_ARCHIVE_BYTES)}."
        )

    kind = _archive_kind(original_name)
    if not kind:
        raise ProjectError(f"Format arsip tidak didukung. Gunakan: {ARCHIVE_HELP}.")

    os.makedirs(os.path.dirname(root), exist_ok=True)
    tmp = root + ".new"
    if os.path.exists(tmp):
        _rmtree(tmp)
    os.makedirs(tmp)

    budget = _Budget()

    try:
        if kind == "zip":
            _extract_zip(archive_path, tmp, budget)
        elif kind == "tar":
            _extract_tar(archive_path, tmp, budget)
        else:
            _extract_external(archive_path, tmp, budget, original_name)

        if not os.listdir(tmp):
            raise ProjectError("Arsip kosong, atau semua isinya berupa folder yang dilewati (node_modules, .git, dll).")

        _flatten_single_root(tmp)
        scripts, binary_rbx = _convert_roblox(tmp)

        meta = {
            "archive_name": os.path.basename(str(original_name)),
            "imported_at": int(time.time()),
            "skipped": budget.skipped,
            "roblox_scripts": scripts,
            "binary_rbx": binary_rbx,
        }
        with open(os.path.join(tmp, META_NAME), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
    except BaseException:
        _rmtree(tmp)
        raise

    if os.path.exists(root):
        _rmtree(root)
    os.replace(tmp, root)

    return project_info(root)


# ---------------------------------------------------------------- ringkasan

def _load_meta(root):
    try:
        with open(os.path.join(root, META_NAME), "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _load_plan(root):
    """(BARU) Baca rencana kerja tersimpan. Return {} kalau belum ada/rusak."""

    try:
        with open(os.path.join(root, PLAN_NAME), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("langkah"), list):
        return {}
    return data


def _save_plan(root, plan):
    """(BARU) Simpan rencana secara atomik (tulis file sementara lalu ganti)."""

    os.makedirs(root, exist_ok=True)
    tmp = os.path.join(root, PLAN_NAME + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(root, PLAN_NAME))


def _render_plan(plan):
    """(BARU) Rencana jadi teks daftar centang: [ ] belum, [~] sedang, [x] selesai, [-] batal."""

    baris = []
    tujuan = str(plan.get("tujuan") or "").strip()
    if tujuan:
        baris.append(f"Tujuan: {tujuan}")
    for s in plan.get("langkah", []):
        tanda = _PLAN_TANDA.get(s.get("status"), "[ ]")
        teks = f"{tanda} {s.get('nomor')}. {s.get('teks', '')}"
        if s.get("catatan"):
            teks += f"  (catatan: {s['catatan']})"
        baris.append(teks)
    return "\n".join(baris)


def _plan_prompt(root):
    """(BARU) Teks rencana tersimpan untuk disuntikkan ke system prompt tiap giliran."""

    plan = _load_plan(root)
    langkah = plan.get("langkah") or []
    if not langkah:
        return ""

    if all(s.get("status") in ("selesai", "batal") for s in langkah):
        tujuan = str(plan.get("tujuan") or "").strip()
        sebut = f" \"{tujuan}\"" if tujuan else ""
        return (
            f"RENCANA KERJA terakhir{sebut} sudah selesai semua ({len(langkah)} langkah). "
            "Untuk tugas besar berikutnya, buat rencana baru dengan project_plan(action=\"buat\")."
        )

    return (
        "RENCANA KERJA (tersimpan; LANJUTKAN dari langkah pertama yang belum selesai, "
        "jangan membuat rencana baru kecuali pengguna mengganti tujuan):\n"
        + _render_plan(plan)
    )


def ringkasan_kegagalan(root, file_ditulis=None, putaran=0, kendala=""):
    """
    (BARU) Pesan pemulihan untuk giliran yang kehabisan putaran tool.

    Dipanggil brain.think() saat MAX_TOOL_ROUNDS habis tanpa jawaban akhir.
    Alih-alih hanya "belum berhasil, coba lebih spesifik", pesan ini memuat:
    kemajuan rencana tersimpan, file yang sudah ditulis giliran ini, kendala
    terakhir (kalau tool terakhir gagal), dan ajakan untuk melanjutkan.

    file_ditulis : dict {path: True kalau pemeriksaan sintaks masih bermasalah}
    putaran      : jumlah putaran yang sudah terpakai
    kendala      : teks error tool terakhir ("" kalau tool terakhir berhasil)
    """

    try:
        plan = _load_plan(root) if root else {}
    except Exception:
        plan = {}
    langkah = plan.get("langkah") or []
    file_ditulis = file_ditulis or {}

    baris = [
        f"CLAY sudah bekerja {putaran} putaran" if putaran else "CLAY sudah bekerja beberapa putaran",
    ]
    baris[0] += " tetapi belum sampai ke jawaban akhir, jadi dihentikan dulu supaya tidak berputar tanpa hasil. Pekerjaan yang sudah jadi tidak hilang."

    berikut = None
    semua_selesai = False
    if langkah:
        selesai = sum(1 for s in langkah if s.get("status") == "selesai")
        semua_selesai = all(s.get("status") in ("selesai", "batal") for s in langkah)
        berikut = (
            next((s for s in langkah if s.get("status") == "sedang"), None)
            or next((s for s in langkah if s.get("status") == "belum"), None)
        )
        if semua_selesai:
            baris.append(
                f"\nSemua {len(langkah)} langkah rencana sudah ditandai selesai; "
                "hanya ringkasan akhirnya yang belum sempat ditulis."
            )
        else:
            baris.append(f"\nKemajuan rencana: {selesai}/{len(langkah)} langkah selesai.")
        baris.append(_render_plan(plan))

    if file_ditulis:
        daftar = list(file_ditulis.items())
        baris.append("\nFile yang ditulis atau diubah pada giliran ini:")
        for path, bermasalah in daftar[:10]:
            catatan = "  (pemeriksaan sintaks terakhir masih menemukan masalah)" if bermasalah else ""
            baris.append(f"- {path}{catatan}")
        if len(daftar) > 10:
            baris.append(f"- ...dan {len(daftar) - 10} file lain")

    kendala = " ".join(str(kendala or "").split())[:200]
    if kendala:
        baris.append(f"\nKendala terakhir: {kendala}")

    if berikut:
        if file_ditulis:
            baris.append(
                "\nCatatan: rencana belum diperbarui, jadi sebagian langkah "
                "mungkin sudah dikerjakan lewat file di atas."
            )
        baris.append(
            f"\nLangkah berikutnya: nomor {berikut.get('nomor')} - {berikut.get('teks', '')}"
        )
        baris.append(
            'Ketik "lanjutkan" dan CLAY meneruskan dari langkah itu. '
            "Kalau mau mengubah arah, tulis saja arahan barunya."
        )
    elif semua_selesai:
        baris.append(
            '\nKetik "ringkas hasilnya" untuk laporan akhir, '
            "atau minta CLAY memeriksa ulang file-filenya."
        )
    elif file_ditulis:
        baris.append(
            '\nKetik "lanjutkan" untuk meneruskan, atau sebutkan bagian mana '
            "yang paling penting dulu."
        )
    else:
        baris.append(
            "\nBelum ada file yang berhasil ditulis dan belum ada rencana tersimpan. "
            "Coba pecah permintaan menjadi bagian yang lebih kecil dan spesifik."
        )

    return "\n".join(baris)


# ---------------------------------------------------------------- jawaban cepat

# (BARU) Permintaan sederhana seperti "tampilkan rencana" tidak perlu model:
# rencananya sudah tersimpan di .clay_plan.json. Dijawab langsung (0 detik)
# daripada memanggil model dua kali (~50 detik) hanya untuk membacakannya.
# Pengenalnya sengaja sempit: pesan pendek, ada kata rencana/progres, ada kata
# "tampilkan/lihat/sampai mana", dan TIDAK ada kata yang meminta perubahan
# atau pekerjaan. Kalau ragu, kembalikan None supaya model yang menjawab.

_CEPAT_NOUN = re.compile(r"\b(rencana|rencananya|plan|progres|progress|kemajuan)\b", re.I)
_CEPAT_LIHAT = re.compile(
    r"\b(tampilkan|tunjukkan|perlihatkan|tampilin|lihat|lihatkan|show|cek|kasih\s+lihat)\b"
    r"|sampai\s+mana|sejauh\s+mana",
    re.I,
)
_CEPAT_UBAH = re.compile(
    r"\b(buat|buatkan|ubah|ganti|hapus|tambah|tambahkan|batal|batalkan|perbarui|update|"
    r"revisi|lanjut|lanjutkan|kerjakan|selesaikan|mulai|jalankan|baru|perbaiki|sempurnakan|"
    r"lalu|kemudian|terus|dan)\b",
    re.I,
)
MAX_CEPAT_CHARS = 80


def jawab_cepat_proyek(root, teks):
    """
    (BARU) Jawaban tanpa model untuk "tampilkan/lihat rencana". Return str kalau
    pesan itu cocok, None kalau bukan (lanjut ke model seperti biasa).
    """

    t = " ".join(str(teks or "").split())

    if not root or not t or len(t) > MAX_CEPAT_CHARS:
        return None

    # menyebut file/path -> mungkin maksudnya hal lain, serahkan ke model
    if "/" in t or "\\" in t or re.search(r"\w\.\w{1,5}\b", t):
        return None

    if not _CEPAT_NOUN.search(t) or not _CEPAT_LIHAT.search(t) or _CEPAT_UBAH.search(t):
        return None

    plan = _load_plan(root)
    langkah = plan.get("langkah") or []

    if not langkah:
        return (
            "Belum ada rencana kerja tersimpan di proyek ini. "
            "Rencana dibuat otomatis saat kamu meminta tugas besar "
            "(tiga langkah atau lebih)."
        )

    selesai = sum(1 for s in langkah if s.get("status") == "selesai")
    semua = all(s.get("status") in ("selesai", "batal") for s in langkah)

    baris = [f"Rencana kerja: {selesai}/{len(langkah)} langkah selesai.", "", _render_plan(plan)]

    if semua:
        baris.append("\nSemua langkah sudah selesai. Minta tugas baru kalau mau lanjut.")
    else:
        berikut = (
            next((s for s in langkah if s.get("status") == "sedang"), None)
            or next((s for s in langkah if s.get("status") == "belum"), None)
        )
        if berikut:
            baris.append(
                f"\nLangkah berikutnya: nomor {berikut.get('nomor')} - {berikut.get('teks', '')}"
            )
            baris.append('Ketik "lanjutkan" dan CLAY meneruskan dari langkah itu.')

    return "\n".join(baris)


def _walk_files(root):
    files = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d.lower() not in SKIP_DIRS]
        rel_dir = os.path.relpath(dp, root)
        for fn in fns:
            if fn.startswith(META_PREFIX) and rel_dir == ".":
                continue
            full = os.path.join(dp, fn)
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            rel = fn if rel_dir == "." else rel_dir.replace(os.sep, "/") + "/" + fn
            files.append((rel, size))
    return files


def _build_nested(files):
    top = {"dirs": {}, "files": [], "count": 0}
    for rel, size in files:
        parts = rel.split("/")
        node = top
        node["count"] += 1
        for p in parts[:-1]:
            node = node["dirs"].setdefault(p, {"dirs": {}, "files": [], "count": 0})
            node["count"] += 1
        node["files"].append((parts[-1], size))
    return top


def _render(node, prefix, depth, max_depth, lines, max_lines, per_dir=40):
    entries = [("d", k, v) for k, v in sorted(node["dirs"].items(), key=lambda kv: kv[0].lower())]
    entries += [("f", n, s) for n, s in sorted(node["files"], key=lambda f: f[0].lower())]
    shown = 0

    for kind, name, val in entries:
        if len(lines) >= max_lines:
            lines.append(f"{prefix}... (daftar dipotong)")
            return
        if shown >= per_dir:
            lines.append(f"{prefix}... (+{len(entries) - shown} item lain)")
            return
        shown += 1

        if kind == "d":
            lines.append(f"{prefix}{name}/  ({val['count']} file)")
            if depth < max_depth:
                _render(val, prefix + "  ", depth + 1, max_depth, lines, max_lines, per_dir)
        else:
            lines.append(f"{prefix}{name}  ({_fmt_size(val)})")


def render_tree(root, sub="", depth=3, max_lines=200):
    files = _walk_files(root)
    nested = _build_nested(files)

    node = nested
    sub = str(sub or "").replace("\\", "/").strip("/ ")
    if sub:
        for part in [p for p in sub.split("/") if p]:
            if part in node["dirs"]:
                node = node["dirs"][part]
            else:
                return None
    lines = []
    _render(node, "", 1, max(1, min(int(depth), 8)), lines, max_lines)
    return "\n".join(lines) if lines else "(kosong)"


def detect_kinds(files, meta=None):
    meta = meta or {}
    rels = [r.lower() for r, _ in files]
    base = {r.rsplit("/", 1)[-1] for r in rels}
    kinds = []

    roblox = (
        "default.project.json" in base
        or any(r.endswith((".rbxlx", ".rbxmx")) for r in rels)
        or bool(meta.get("binary_rbx"))
        or any("serverscriptservice" in r or r.endswith((".server.lua", ".client.lua", ".server.luau", ".client.luau")) for r in rels)
    )
    if roblox:
        kinds.append("Roblox (Luau)")
    if "package.json" in base:
        kinds.append("Node.js / JavaScript")
    if any(b.startswith("next.config") for b in base):
        kinds.append("Next.js")
    if any(b.startswith("vite.config") for b in base):
        kinds.append("Vite")
    if "index.html" in base:
        kinds.append("Web (HTML/CSS/JS)")
    if base & {"requirements.txt", "pyproject.toml", "setup.py"} or "manage.py" in base:
        kinds.append("Django" if "manage.py" in base else "Python")
    if "composer.json" in base:
        kinds.append("PHP")
    if base & {"pom.xml", "build.gradle", "build.gradle.kts"}:
        kinds.append("Java/Kotlin")
    if any(b.endswith((".csproj", ".sln")) for b in base):
        kinds.append(".NET")
    if "project.godot" in base:
        kinds.append("Godot")
    if any(r.endswith("projectsettings/projectversion.txt") for r in rels):
        kinds.append("Unity")
    if "cargo.toml" in base:
        kinds.append("Rust")
    if "go.mod" in base:
        kinds.append("Go")
    return kinds


_KEY_FILES = (
    "readme.md", "readme.txt", "package.json", "default.project.json", "wally.toml",
    "aftman.toml", "requirements.txt", "pyproject.toml", "index.html", "main.py",
    "app.py", "manage.py", "tsconfig.json", "vite.config.js", "vite.config.ts",
    "project.godot", "composer.json", "pom.xml", "cargo.toml", "go.mod",
)


def project_info(root, with_tree=False):
    files = _walk_files(root)
    meta = _load_meta(root)
    total = sum(s for _, s in files)
    exts = Counter(os.path.splitext(r)[1].lower() or "(tanpa ekstensi)" for r, _ in files)

    key = [r for r, _ in files if r.rsplit("/", 1)[-1].lower() in _KEY_FILES and r.count("/") <= 2][:14]

    info = {
        "files": len(files),
        "size": total,
        "size_text": _fmt_size(total),
        "kinds": detect_kinds(files, meta),
        "top_extensions": exts.most_common(10),
        "key_files": key,
        "archive_name": meta.get("archive_name"),
        "roblox_scripts": meta.get("roblox_scripts", 0),
        "binary_rbx": meta.get("binary_rbx", []),
        "skipped": meta.get("skipped", 0),
    }
    if with_tree:
        info["tree"] = render_tree(root, "", 4, 250)
    return info


def project_prompt_block(root, title):
    """Ringkasan proyek yang disuntikkan ke system prompt SETIAP giliran."""

    if not project_exists(root):
        return (
            f"PROYEK: \"{title}\"\n"
            "Folder proyek ini masih kosong (belum ada file). Kamu bisa membuat file baru "
            "dengan project_write, atau pengguna bisa mengunggah ZIP/RAR proyeknya lewat "
            "tombol lampiran."
        )

    info = project_info(root)
    lines = [f"PROYEK: \"{title}\""]
    if info["archive_name"]:
        lines.append(f"Diunggah dari: {info['archive_name']}")
    lines.append(f"Total: {info['files']} file, {info['size_text']}")
    if info["kinds"]:
        lines.append("Terdeteksi: " + ", ".join(info["kinds"]))
    if info["top_extensions"]:
        lines.append("Ekstensi terbanyak: " + ", ".join(f"{e} ({n})" for e, n in info["top_extensions"]))
    if info["key_files"]:
        lines.append("File kunci: " + ", ".join(info["key_files"]))
    if info["roblox_scripts"]:
        lines.append(
            f"{info['roblox_scripts']} script Roblox sudah diekstrak dari file place/model XML ke folder "
            "_roblox_scripts/<nama file>/ (daftar semua instance ada di _STRUKTUR.txt di folder itu)."
        )
    if info["binary_rbx"]:
        lines.append(
            "PERHATIAN: file Roblox biner tidak bisa dibaca CLAY: " + ", ".join(info["binary_rbx"][:5])
            + ". Beri tahu pengguna untuk menyimpannya sebagai .rbxlx (Roblox XML) atau memakai Rojo "
            "agar isinya terbaca."
        )
    if info["files"]:
        lines.append("")
        lines.append("STRUKTUR (kedalaman 3):")
        lines.append(render_tree(root, "", 3, 120) or "(kosong)")

    # (BARU) rencana kerja tersimpan ikut disuntikkan setiap giliran
    rencana = _plan_prompt(root)
    if rencana:
        lines.append("")
        lines.append(rencana)
    return "\n".join(lines)


# ---------------------------------------------------------------- riwayat chat

def _env_int(nama, bawaan):
    try:
        return max(1, int(os.environ.get(nama, "").strip() or bawaan))
    except ValueError:
        return bawaan


def build_history(rows, max_messages=None, per_message=None, total_chars=None):
    """
    Ubah baris Message milik SATU percakapan jadi pesan role/content untuk model.
    Hanya dari percakapan ini -- tidak ada percakapan lain yang ikut.

    (BARU) Riwayat ini ikut terkirim ulang di SETIAP putaran tool, jadi ukurannya
    langsung memengaruhi kecepatan. Bawaan dikecilkan (dulu 20 pesan / 5000 /
    45000 karakter); bisa diubah lewat .env: CLAY_RIWAYAT_PESAN,
    CLAY_RIWAYAT_PER_PESAN, CLAY_RIWAYAT_TOTAL.
    """

    max_messages = max_messages or _env_int("CLAY_RIWAYAT_PESAN", 14)
    per_message = per_message or _env_int("CLAY_RIWAYAT_PER_PESAN", 3000)
    total_chars = total_chars or _env_int("CLAY_RIWAYAT_TOTAL", 24000)

    out = []
    used = 0
    for m in reversed(list(rows)[-max_messages:]):
        if m.role not in ("user", "assistant"):
            continue
        text = m.content or ""
        if len(text) > per_message:
            text = text[:per_message] + "\n...[dipotong]"
        if used + len(text) > total_chars:
            break
        used += len(text)
        out.append({"role": m.role, "content": text})
    out.reverse()
    return out


# ---------------------------------------------------------------- ekspor

def zip_folder_name(title):
    """Nama folder induk di dalam ZIP (dan nama file ZIP-nya), dari judul proyek."""

    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(title or "")).strip(" .")
    name = re.sub(r"\s+", " ", name)
    return (name or "proyek")[:60].strip(" .") or "proyek"


def make_zip(root, dest_zip_path, folder_name=None):
    """
    Buat ZIP seluruh proyek. Kalau folder_name diberikan, semua file ditaruh
    DI DALAM satu folder induk itu, jadi saat di-extract hasilnya rapi satu
    folder (tidak berserakan di tempat extract).
    """

    prefix = (folder_name.strip("/") + "/") if folder_name else ""
    with zipfile.ZipFile(dest_zip_path, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for rel, _size in _walk_files(root):
            zf.write(os.path.join(root, *rel.split("/")), prefix + rel)


# ---------------------------------------------------------------- TOOL PROYEK

_local = threading.local()


def set_project_root(root):
    """Dipanggil think() di awal tiap giliran (None = bukan chat proyek)."""

    _local.root = root
    _local.sent = []                 # kartu file/zip untuk jawaban giliran ini
    _local.created = 0               # jumlah file BARU yang dibuat di giliran ini
    _local.overflow = 0              # file berubah yang kartunya tidak muat (> MAX_SEND_FILES)


def pop_sent_files():
    """Ambil (dan kosongkan) daftar kartu file yang dikirim CLAY di giliran ini."""

    items = list(getattr(_local, "sent", []) or [])
    _local.sent = []
    return items


def _root():
    root = getattr(_local, "root", None)
    if not root:
        raise ProjectError("Tidak ada proyek aktif di percakapan ini.")
    os.makedirs(root, exist_ok=True)
    return root


def _fail(msg):
    return {"success": False, "error": msg}


def _norm_rel(path):
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p not in ("", ".")]
    return "/".join(parts)


def _sent_list():
    sent = getattr(_local, "sent", None)
    if sent is None:
        sent = _local.sent = []
    return sent


def _file_entry(rel, full):
    binary = _is_binary_file(full)
    entry = {
        "kind": "file",
        "path": rel,
        "name": os.path.basename(full),
        "size": os.path.getsize(full),
        "binary": binary,
    }
    if not binary:
        entry["lines"] = _count_lines(full)
    return entry


def _auto_card(rel, full):
    """
    Setiap file yang dibuat/diubah CLAY otomatis dikirim ke chat sebagai
    kartu (satu kartu per file, ukuran/baris diperbarui kalau diubah lagi).
    """

    try:
        sent = _sent_list()
        for i, x in enumerate(sent):
            if x.get("kind") == "file" and x.get("path") == rel:
                sent[i] = _file_entry(rel, full)
                return True
        if len([x for x in sent if x.get("kind") == "file"]) >= MAX_SEND_FILES:
            _local.overflow = getattr(_local, "overflow", 0) + 1
            return False
        sent.append(_file_entry(rel, full))
        return True
    except OSError:
        return False


def project_tree(path="", depth=3):
    try:
        root = _root()
        full = _safe_path(root, path)
        if full is None:
            return _fail("Path tidak valid.")
        if os.path.isfile(full):
            return {"success": True, "type": "file", "path": path, "size": os.path.getsize(full)}
        text = render_tree(root, path, depth, 300)
        if text is None:
            return _fail(f"Folder '{path}' tidak ditemukan di proyek.")
        return {"success": True, "type": "dir", "path": path or ".", "tree": text}
    except ProjectError as e:
        return _fail(str(e))


def project_read(path, start_line=1, end_line=None):
    try:
        root = _root()
        full = _safe_path(root, path)
        if full is None or not os.path.isfile(full) or os.path.basename(full).startswith(META_PREFIX):
            return _fail(f"File '{path}' tidak ditemukan di proyek. Cek namanya dengan project_tree.")
        if _is_binary_file(full):
            return _fail("File ini biner (gambar/audio/model/dll), tidak bisa dibaca sebagai teks.")

        try:
            start = max(1, int(start_line or 1))
        except (TypeError, ValueError):
            start = 1
        try:
            end = int(end_line) if end_line not in (None, "", 0) else None
        except (TypeError, ValueError):
            end = None

        picked = []
        used = 0
        total = 0
        last_included = start - 1
        truncated = False

        with open(full, "r", encoding="utf-8", errors="replace", newline="") as f:
            for i, line in enumerate(f, 1):
                total = i
                if i < start:
                    continue
                if end is not None and i > end:
                    continue
                if truncated:
                    continue
                if used + len(line) > MAX_READ_CHARS and picked:
                    truncated = True
                    continue
                picked.append(line)
                used += len(line)
                last_included = i

        result = {
            "success": True,
            "path": path,
            "start_line": start,
            "end_line": last_included,
            "total_lines": total,
            "content": "".join(picked),
        }
        if truncated:
            result["truncated"] = True
            result["next_start_line"] = last_included + 1
        return result
    except ProjectError as e:
        return _fail(str(e))
    except OSError as e:
        return _fail(f"Gagal membaca file: {e}")


def project_search(query, path="", max_results=30, regex=False):
    try:
        root = _root()
        base = _safe_path(root, path)
        if base is None or not os.path.exists(base):
            return _fail("Path pencarian tidak ditemukan.")
        query = str(query or "")
        if not query:
            return _fail("Kata kunci pencarian kosong.")
        try:
            limit = max(1, min(int(max_results or 30), 100))
        except (TypeError, ValueError):
            limit = 30

        if regex:
            try:
                pat = re.compile(query, re.IGNORECASE)
            except re.error as e:
                return _fail(f"Regex tidak valid: {e}")
            match = lambda s: pat.search(s) is not None  # noqa: E731
        else:
            q = query.lower()
            match = lambda s: q in s.lower()  # noqa: E731

        results = []
        scanned = 0
        targets = [base] if os.path.isfile(base) else None

        def iter_files():
            if targets:
                yield from targets
                return
            for dp, dns, fns in os.walk(base):
                dns[:] = [d for d in dns if d.lower() not in SKIP_DIRS]
                for fn in fns:
                    if fn.startswith(META_PREFIX):
                        continue
                    yield os.path.join(dp, fn)

        for full in iter_files():
            try:
                if os.path.getsize(full) > MAX_SEARCH_FILE_BYTES or _is_binary_file(full):
                    continue
                scanned += 1
                with open(full, "r", encoding="utf-8", errors="replace") as f:
                    for i, line in enumerate(f, 1):
                        if match(line):
                            rel = os.path.relpath(full, root).replace(os.sep, "/")
                            results.append({"file": rel, "line": i, "text": line.strip()[:200]})
                            if len(results) >= limit:
                                break
            except OSError:
                continue
            if len(results) >= limit:
                break

        return {
            "success": True,
            "query": query,
            "files_scanned": scanned,
            "matches": results,
            "limit_reached": len(results) >= limit,
        }
    except ProjectError as e:
        return _fail(str(e))


def _pemeriksaan(rel, teks):
    """
    (BARU) Periksa sintaks isi file yang baru ditulis. Return dict hasil
    pemeriksaan, atau None kalau jenis file belum didukung / pemeriksa error
    (pemeriksa tidak boleh menggagalkan penulisan file).
    """

    try:
        return periksa_teks(rel, teks)
    except Exception:
        return None


def project_write(path, content):
    try:
        root = _root()
        if not _rel_ok_for_write(path):
            return _fail("Nama/path file tidak valid untuk ditulis di proyek.")
        full = _safe_path(root, path)
        if full is None:
            return _fail("Path tidak valid. Hanya boleh menulis di dalam folder proyek.")
        if os.path.isdir(full):
            return _fail("Path itu adalah folder, bukan file.")

        content = "" if content is None else str(content)
        if len(content) > MAX_WRITE_CHARS:
            return _fail(
                f"Isi terlalu besar ({len(content):,} karakter; batas {MAX_WRITE_CHARS:,}). "
                "Pecah menjadi beberapa file."
            )

        existed = os.path.isfile(full)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="") as f:
            f.write(content)

        rel = _norm_rel(path)
        if not existed:
            _local.created = getattr(_local, "created", 0) + 1
        _auto_card(rel, full)

        hasil = {
            "success": True,
            "path": rel,
            "auto_sent": True,
            "created": not existed,
            "lines": content.count("\n") + (1 if content and not content.endswith("\n") else 0),
            "bytes": len(content.encode("utf-8")),
        }
        # (BARU) hasil pemeriksaan sintaks ikut dikembalikan ke model
        pemeriksaan = _pemeriksaan(rel, content)
        if pemeriksaan:
            hasil["pemeriksaan"] = pemeriksaan
        return hasil
    except ProjectError as e:
        return _fail(str(e))
    except OSError as e:
        return _fail(f"Gagal menulis file: {e}")


def project_edit(path, old_str, new_str, replace_all=False):
    try:
        root = _root()
        if not _rel_ok_for_write(path):
            return _fail("Nama/path file tidak valid.")
        full = _safe_path(root, path)
        if full is None or not os.path.isfile(full):
            return _fail(f"File '{path}' tidak ditemukan. Untuk membuat file baru pakai project_write.")
        if _is_binary_file(full):
            return _fail("File biner tidak bisa diedit sebagai teks.")

        old_str = "" if old_str is None else str(old_str)
        new_str = "" if new_str is None else str(new_str)
        if not old_str:
            return _fail("old_str kosong.")

        with open(full, "r", encoding="utf-8", newline="") as f:
            text = f.read()

        if "\r\n" in text and "\r\n" not in old_str:
            old_str = old_str.replace("\n", "\r\n")
            new_str = new_str.replace("\n", "\r\n")

        count = text.count(old_str)
        if count == 0:
            return _fail("Teks old_str tidak ditemukan di file (harus persis sama, termasuk spasi/indentasi). Baca ulang file dengan project_read.")
        if count > 1 and not replace_all:
            return _fail(f"old_str muncul {count} kali. Tambahkan konteks di sekitarnya agar unik, atau set replace_all=true.")

        new_text = text.replace(old_str, new_str) if replace_all else text.replace(old_str, new_str, 1)
        if len(new_text) > MAX_WRITE_CHARS * 5:
            return _fail("Hasil edit terlalu besar.")

        with open(full, "w", encoding="utf-8", newline="") as f:
            f.write(new_text)

        _auto_card(_norm_rel(path), full)

        hasil = {"success": True, "path": path, "auto_sent": True, "replaced": count if replace_all else 1}
        # (BARU) periksa sintaks SELURUH isi file setelah diedit
        pemeriksaan = _pemeriksaan(_norm_rel(path), new_text)
        if pemeriksaan:
            hasil["pemeriksaan"] = pemeriksaan
        return hasil
    except ProjectError as e:
        return _fail(str(e))
    except (OSError, UnicodeDecodeError) as e:
        return _fail(f"Gagal mengedit file: {e}")


def project_check(path=""):
    """
    (BARU) Periksa SINTAKS satu file, atau semua file yang didukung di satu
    folder (path kosong = seluruh proyek). Kode tidak dijalankan.
    """

    try:
        root = _root()
        full = _safe_path(root, path)
        if full is None:
            return _fail("Path tidak valid.")

        if os.path.isfile(full):
            if os.path.basename(full).startswith(META_PREFIX):
                return _fail(f"File '{path}' tidak ditemukan di proyek.")
            if not jenis_didukung(full):
                return {
                    "success": True,
                    "diperiksa": 0,
                    "catatan": "Jenis file ini belum didukung pemeriksa (didukung: .py, .json, .lua, .luau).",
                }
            daftar = [_norm_rel(path)]
        elif os.path.isdir(full):
            awalan = _norm_rel(path)
            daftar = [
                rel for rel, _size in _walk_files(root)
                if jenis_didukung(rel) and (not awalan or rel.startswith(awalan + "/"))
            ]
        else:
            return _fail(f"'{path}' tidak ditemukan di proyek. Cek namanya dengan project_tree.")

        dilewati = max(0, len(daftar) - MAX_CHECK_FILES)
        daftar = sorted(daftar)[:MAX_CHECK_FILES]

        diperiksa = 0
        bermasalah = []
        for rel in daftar:
            file_full = _safe_path(root, rel)
            if file_full is None or not os.path.isfile(file_full):
                continue
            try:
                if os.path.getsize(file_full) > MAX_SEARCH_FILE_BYTES:
                    continue
                with open(file_full, "r", encoding="utf-8", errors="replace", newline="") as f:
                    teks = f.read()
            except OSError:
                continue

            hasil = _pemeriksaan(rel, teks)
            if hasil is None:
                continue
            diperiksa += 1
            if hasil.get("status") != "ok":
                bermasalah.append({"path": rel, **{k: v for k, v in hasil.items() if k != "status"}})

        keluar = {
            "success": True,
            "diperiksa": diperiksa,
            "bermasalah": len(bermasalah),
            "hasil": bermasalah[:15],
        }
        if len(bermasalah) > 15:
            keluar["catatan"] = f"Hanya 15 dari {len(bermasalah)} file bermasalah yang ditampilkan; perbaiki dulu lalu periksa lagi."
        if dilewati:
            keluar["dilewati"] = dilewati
        if diperiksa and not bermasalah:
            keluar["status"] = "ok"
        return keluar
    except ProjectError as e:
        return _fail(str(e))


def _plan_int(nilai):
    try:
        return int(str(nilai).strip())
    except (TypeError, ValueError):
        return None


def _plan_teks(nilai, batas=MAX_PLAN_TEXT):
    return " ".join(str(nilai or "").split())[:batas]


def _plan_daftar(langkah):
    """(BARU) Rapikan daftar langkah dari model (boleh list atau teks per baris)."""

    if isinstance(langkah, str):
        langkah = langkah.splitlines()
    if not isinstance(langkah, (list, tuple)):
        return []
    hasil = []
    for item in langkah:
        teks = re.sub(r"^\s*(?:\d+[.)]|[-*])\s*", "", _plan_teks(item, MAX_PLAN_TEXT + 20))
        teks = teks[:MAX_PLAN_TEXT].strip()
        if teks:
            hasil.append(teks)
    return hasil


def _plan_hasil(plan):
    langkah = plan.get("langkah", [])
    selesai = sum(1 for s in langkah if s.get("status") == "selesai")
    berikut = (
        next((s for s in langkah if s.get("status") == "sedang"), None)
        or next((s for s in langkah if s.get("status") == "belum"), None)
    )
    hasil = {
        "success": True,
        "rencana": _render_plan(plan),
        "ringkasan": f"{selesai}/{len(langkah)} selesai",
    }
    if berikut:
        hasil["berikutnya"] = {"nomor": berikut.get("nomor"), "teks": berikut.get("teks")}
    else:
        hasil["semua_selesai"] = True
    return hasil


def project_plan(action="", tujuan="", langkah=None, nomor=None, status="", catatan="", pembaruan=None):
    """
    (BARU) Rencana kerja tersimpan untuk tugas besar. Rencana disimpan di
    folder proyek, jadi tetap ada di giliran/obrolan berikutnya dan
    disuntikkan ke prompt (bagian RENCANA KERJA).

      buat     : tujuan + langkah (daftar teks)  -> mengganti rencana lama
      tambah   : langkah                          -> menambah di akhir
      perbarui : nomor + status (+ catatan), atau pembaruan=[{nomor, status, catatan}]
      lihat    : tampilkan rencana
      hapus    : hapus rencana

    (BARU) action boleh kosong: model kadang lupa mengisinya (API menolak
    panggilan seperti itu kalau action wajib), jadi action ditebak dari
    parameter lain: pembaruan/nomor/status -> perbarui; langkah -> buat
    (belum ada rencana) atau tambah; selain itu -> lihat.
    """

    try:
        root = _root()
        aksi = str(action or "").strip().lower()
        plan = _load_plan(root)

        if not aksi:
            if pembaruan or status or nomor not in (None, ""):
                aksi = "perbarui"
            elif langkah:
                aksi = "tambah" if plan.get("langkah") else "buat"
            else:
                aksi = "lihat"

        if aksi == "lihat":
            if not plan.get("langkah"):
                return {"success": True, "rencana": None, "catatan": "Belum ada rencana kerja."}
            return _plan_hasil(plan)

        if aksi == "hapus":
            try:
                os.remove(os.path.join(root, PLAN_NAME))
            except OSError:
                pass
            return {"success": True, "rencana": None, "catatan": "Rencana kerja dihapus."}

        if aksi in ("buat", "tambah"):
            baru = _plan_daftar(langkah)
            if not baru:
                return _fail("Isi 'langkah' dengan daftar langkah (teks pendek, berurutan).")
            if aksi == "buat":
                plan = {"tujuan": _plan_teks(tujuan), "langkah": []}
            elif tujuan and not plan.get("tujuan"):
                plan["tujuan"] = _plan_teks(tujuan)
            ada = plan.setdefault("langkah", [])
            if len(ada) + len(baru) > MAX_PLAN_STEPS:
                return _fail(f"Maksimal {MAX_PLAN_STEPS} langkah per rencana; gabungkan langkah kecil menjadi satu.")
            mulai = max([int(s.get("nomor") or 0) for s in ada] or [0]) + 1
            for i, teks in enumerate(baru):
                ada.append({"nomor": mulai + i, "teks": teks, "status": "belum"})

        elif aksi == "perbarui":
            if not plan.get("langkah"):
                return _fail("Belum ada rencana kerja. Buat dulu dengan action=\"buat\".")
            daftar = pembaruan if isinstance(pembaruan, list) and pembaruan else [
                {"nomor": nomor, "status": status, "catatan": catatan}
            ]
            peta = {s.get("nomor"): s for s in plan["langkah"]}

            # validasi semuanya dulu; kalau ada yang salah, tidak ada yang diterapkan
            terapkan = []
            for item in daftar:
                if not isinstance(item, dict):
                    return _fail("Isi 'pembaruan' harus daftar objek {nomor, status, catatan}.")
                n = _plan_int(item.get("nomor"))
                st = str(item.get("status") or "").strip().lower()
                if n not in peta:
                    return _fail(
                        f"Langkah nomor {item.get('nomor')} tidak ada. "
                        f"Nomor yang ada: {', '.join(str(k) for k in peta)}."
                    )
                if st not in _PLAN_STATUS:
                    return _fail(f"Status '{st}' tidak valid. Pilih: {', '.join(_PLAN_STATUS)}.")
                terapkan.append((peta[n], st, _plan_teks(item.get("catatan"))))

            for langkah_item, st, cat in terapkan:
                langkah_item["status"] = st
                if cat:
                    langkah_item["catatan"] = cat

        else:
            return _fail("action harus salah satu dari: buat, tambah, perbarui, lihat, hapus.")

        _save_plan(root, plan)
        return _plan_hasil(plan)
    except ProjectError as e:
        return _fail(str(e))
    except OSError as e:
        return _fail(f"Rencana tidak bisa disimpan: {e}")


def _mentioned_files(root, text):
    """File proyek yang disebut pengguna di pesannya (nama persis, atau nama tanpa ekstensi kalau unik)."""

    files = [rel for rel, _ in _walk_files(root)]
    low = str(text or "").lower()
    by_base, by_stem = {}, {}
    for rel in files:
        base = rel.rsplit("/", 1)[-1].lower()
        by_base.setdefault(base, []).append(rel)
        stem = base.rsplit(".", 1)[0] if "." in base else base
        by_stem.setdefault(stem, []).append(rel)

    found = []
    for base, rels in by_base.items():
        if "." in base and len(rels) == 1 and base in low:
            found.append(rels[0])

    if not found:
        for token in re.findall(r"[\w\-]{3,}", low):
            rels = by_stem.get(token)
            if rels and len(rels) == 1 and rels[0] not in found:
                found.append(rels[0])
    return found[:MAX_SEND_FILES]


def _zip_card(root, auto=False):
    files = _walk_files(root)
    if not files:
        return None
    card = {"kind": "zip", "files": len(files), "size": sum(sz for _, sz in files)}
    if auto:
        card["auto"] = True
    return card


def finalize_sent(root, user_text=""):
    """
    Dipanggil web.py setelah think() selesai. Mengembalikan daftar kartu final.
    Keputusan diambil dari KALIMAT PENGGUNA (src/intent.py, multi-bahasa, paham
    negasi) -- tidak bergantung pada model ingat memanggil tool.

      - minta ZIP saja          -> hanya kartu ZIP
      - minta per file / "kirim file X" -> kartu per file (tanpa ZIP otomatis)
      - minta keduanya          -> file + ZIP
      - menolak ZIP ("jangan zip") -> tidak ada kartu ZIP
      - tidak menyebut apa pun  -> kartu untuk setiap file yang dibuat/diubah CLAY;
                                   sistem BARU selain Roblox (>= 2 file baru) ditambah ZIP
    """

    sent = list(getattr(_local, "sent", []) or [])
    created = getattr(_local, "created", 0)
    overflow = getattr(_local, "overflow", 0)
    _local.sent = []
    _local.created = 0
    _local.overflow = 0

    if not project_exists(root):
        return sent

    d = analyze_delivery(user_text)
    want_zip = d["zip"]
    want_files = d["per_file"]
    zip_only = want_zip and not want_files

    if zip_only:
        sent = [x for x in sent if x.get("kind") == "zip"]
        overflow = 0
    if d["no_zip"] and not want_zip:
        sent = [x for x in sent if x.get("kind") != "zip"]

    # jaring pengaman: minta ZIP tapi model tidak memanggil tool-nya
    if want_zip and not any(x.get("kind") == "zip" for x in sent):
        card = _zip_card(root)
        if card:
            sent.append(card)

    # jaring pengaman: minta file tertentu / semua file tapi kartunya belum ada
    if (want_files or d["send"]) and not zip_only:
        have = {x.get("path") for x in sent if x.get("kind") == "file"}
        for rel in _mentioned_files(root, user_text):
            if rel in have or len(have) >= MAX_SEND_FILES:
                continue
            full = _safe_path(root, rel)
            if full and os.path.isfile(full):
                sent.append(_file_entry(rel, full))
                have.add(rel)

        if want_files and not have and (d["all"] or d["per_explicit"]):
            rels = [r for r, _ in sorted(_walk_files(root)) if not r.startswith("_roblox_scripts/")]
            for rel in rels[:MAX_SEND_FILES]:
                full = _safe_path(root, rel)
                if full and os.path.isfile(full):
                    sent.append(_file_entry(rel, full))
                    have.add(rel)
            if len(rels) > MAX_SEND_FILES:
                overflow += len(rels) - MAX_SEND_FILES

    # default (pengguna tidak menyebut ZIP/per file): sistem baru non-Roblox -> ZIP otomatis
    if not want_zip and not want_files and not d["no_zip"] and created >= 2 \
            and not any(x.get("kind") == "zip" for x in sent):
        files = _walk_files(root)
        if files and "Roblox (Luau)" not in detect_kinds(files, _load_meta(root)):
            sent.append(_zip_card(root, auto=True))

    if overflow:
        sent.append({"kind": "more", "count": overflow})

    order = {"file": 0, "more": 1, "zip": 2}
    sent.sort(key=lambda x: order.get(x.get("kind"), 0))
    return sent


def proyek_file_aktif():
    """
    Apakah CLAY boleh membuat proyek sebagai file (kartu file per file, kartu ZIP,
    popup isi file)? Bawaan: YA. Matikan dengan CLAY_PROYEK_FILE=off di .env; kalau
    mati, kode dijawab langsung di chat (tiap file di blok kode sendiri).

    Lokasi penyimpanannya: lihat projects_root_baru().
    """

    return os.getenv("CLAY_PROYEK_FILE", "on").strip().lower() not in {"0", "false", "no", "off", "tidak"}


def delivery_hint(text):
    """Petunjuk untuk model: bagaimana pengguna ingin hasilnya dikirim (dari kalimatnya sendiri)."""

    d = analyze_delivery(text)
    if d["zip"] and d["per_file"]:
        return ("Pengguna meminta hasil dikirim PER FILE dan juga sebagai ZIP. Kerjakan dengan tool project_*; "
                "sistem mengirim kartu file dan kartu ZIP. JANGAN menempel kode/isi file di chat.")
    if d["zip"]:
        return ("Pengguna meminta hasil dikirim sebagai ZIP. Kerjakan dengan tool project_* (buat file sungguhan "
                "di proyek); sistem akan mengirim kartu ZIP. JANGAN menempel kode/isi file di chat.")
    if d["per_file"]:
        return ("Pengguna meminta hasil dikirim PER FILE. Kerjakan dengan tool project_*; sistem mengirim kartu "
                "untuk setiap file yang kamu buat/ubah. JANGAN menempel kode/isi file di chat dan JANGAN mengirim ZIP.")
    if d["no_zip"]:
        return "Pengguna TIDAK mau ZIP. Jangan mengirim ZIP; sistem mengirim kartu per file. JANGAN menempel kode di chat."
    return ""


def _count_lines(full):
    try:
        lines = 0
        last = b""
        with open(full, "rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                lines += chunk.count(b"\n")
                last = chunk[-1:]
        if last and last != b"\n":
            lines += 1
        return lines
    except OSError:
        return 0


def project_send_file(path):
    """Kirim satu file ke chat sebagai kartu (bisa diklik untuk melihat isi, dan diunduh)."""

    try:
        root = _root()
        full = _safe_path(root, path)
        if full is None or not os.path.isfile(full) or os.path.basename(full).startswith(META_PREFIX):
            return _fail(f"File '{path}' tidak ditemukan di proyek. Cek namanya dengan project_tree.")

        parts = [p for p in str(path).replace("\\", "/").split("/") if p not in ("", ".")]
        rel = "/".join(parts)

        sent = getattr(_local, "sent", None)
        if sent is None:
            sent = _local.sent = []

        if any(x.get("kind") == "file" and x.get("path") == rel for x in sent):
            return {"success": True, "sent": rel, "note": "File ini sudah dikirim di jawaban ini."}
        if len([x for x in sent if x.get("kind") == "file"]) >= MAX_SEND_FILES:
            return _fail(
                f"Maksimal {MAX_SEND_FILES} file per jawaban. Tanyakan ke pengguna file mana yang paling "
                "dibutuhkan dulu (jangan kirim ZIP kecuali dia memintanya)."
            )

        binary = _is_binary_file(full)
        entry = {
            "kind": "file",
            "path": rel,
            "name": os.path.basename(full),
            "size": os.path.getsize(full),
            "binary": binary,
        }
        if not binary:
            entry["lines"] = _count_lines(full)
        sent.append(entry)

        return {
            "success": True,
            "sent": rel,
            "note": "Kartu file tampil di chat; pengguna bisa mengkliknya untuk melihat/menyalin isi atau mengunduhnya. Jangan menempel isi file di teks jawaban.",
        }
    except ProjectError as e:
        return _fail(str(e))
    except OSError as e:
        return _fail(f"Gagal membaca file: {e}")


def project_send_zip():
    """Kirim SELURUH proyek sebagai ZIP (hanya kalau pengguna memintanya)."""

    try:
        root = _root()
        files = _walk_files(root)
        if not files:
            return _fail("Proyek masih kosong, tidak ada yang bisa di-ZIP.")

        sent = getattr(_local, "sent", None)
        if sent is None:
            sent = _local.sent = []
        if any(x.get("kind") == "zip" for x in sent):
            return {"success": True, "note": "ZIP sudah dikirim di jawaban ini."}

        sent.append({"kind": "zip", "files": len(files), "size": sum(sz for _, sz in files)})
        return {"success": True, "files": len(files), "note": "Kartu ZIP tampil di chat untuk diunduh."}
    except ProjectError as e:
        return _fail(str(e))


def resolve_file(root, rel):
    """Path absolut file proyek yang aman diunduh, atau None."""

    full = _safe_path(root, rel)
    if full is None or not os.path.isfile(full) or os.path.basename(full).startswith(META_PREFIX):
        return None
    return full


def view_file(root, rel):
    """Isi file untuk jendela pratinjau di layar (dipakai endpoint web)."""

    full = resolve_file(root, rel)
    if full is None:
        raise ProjectError("File tidak ditemukan di proyek ini.")

    size = os.path.getsize(full)
    data = {"path": str(rel).replace("\\", "/").lstrip("/"), "name": os.path.basename(full), "size": size}

    if _is_binary_file(full):
        data["binary"] = True
        return data

    with open(full, "r", encoding="utf-8", errors="replace", newline="") as f:
        text = f.read(MAX_VIEW_CHARS + 1)

    data["binary"] = False
    data["truncated"] = len(text) > MAX_VIEW_CHARS
    data["content"] = text[:MAX_VIEW_CHARS]
    data["lines"] = _count_lines(full)
    return data


PROJECT_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "project_tree",
            "description": (
                "Menampilkan struktur folder/file proyek di percakapan ini. Pakai untuk memahami "
                "isi proyek atau melihat isi satu subfolder sebelum membaca file."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Subfolder relatif terhadap akar proyek. Kosongkan untuk akar."},
                    "depth": {"type": "integer", "description": "Kedalaman 1-8 (default 3)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "project_read",
            "description": (
                "Membaca isi sebuah file teks di proyek. File panjang dibaca per bagian memakai "
                "start_line/end_line; kalau hasilnya truncated, lanjutkan dari next_start_line."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path file relatif terhadap akar proyek, mis. 'src/main.js'."},
                    "start_line": {"type": "integer", "description": "Baris awal (mulai 1)."},
                    "end_line": {"type": "integer", "description": "Baris akhir (opsional)."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "project_search",
            "description": (
                "Mencari teks (tidak peka huruf besar/kecil) di seluruh file teks proyek, mis. nama "
                "fungsi, variabel, RemoteEvent, atau pesan error. Mengembalikan file, nomor baris, dan cuplikan."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Teks yang dicari."},
                    "path": {"type": "string", "description": "Batasi ke subfolder/file (opsional)."},
                    "regex": {"type": "boolean", "description": "True jika query adalah regular expression."},
                    "max_results": {"type": "integer", "description": "Maksimal hasil (default 30, maks 100)."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "project_write",
            "description": (
                "Membuat file baru atau MENULIS ULANG SELURUH isi file di proyek. Untuk perubahan kecil "
                "pada file yang sudah ada, pakai project_edit. Folder dibuat otomatis."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path file relatif, mis. 'src/server/Game.server.luau'."},
                    "content": {"type": "string", "description": "Isi lengkap file."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "project_edit",
            "description": (
                "Mengganti satu potongan teks di file yang sudah ada (old_str harus persis sama dan unik). "
                "Lebih hemat dan aman daripada menulis ulang file besar."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path file relatif."},
                    "old_str": {"type": "string", "description": "Teks lama yang persis ada di file."},
                    "new_str": {"type": "string", "description": "Teks pengganti."},
                    "replace_all": {"type": "boolean", "description": "Ganti semua kemunculan."},
                },
                "required": ["path", "old_str", "new_str"],
            },
        },
    },
]

PROJECT_TOOL_SCHEMAS += [
    {
        "type": "function",
        "function": {
            "name": "project_send_file",
            "description": (
                "Mengirim ulang SATU file proyek ke chat sebagai kartu file (bisa diklik untuk melihat/menyalin "
                "isi, dan diunduh). File yang kamu buat/ubah dengan project_write/project_edit SUDAH otomatis "
                "dikirim, jadi pakai tool ini hanya untuk file yang tidak berubah di giliran ini tetapi diminta "
                "pengguna ('kirim file X', 'tunjukkan script Y')."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path file relatif terhadap akar proyek."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "project_send_zip",
            "description": (
                "Mengirim SELURUH proyek sebagai satu file ZIP ke chat. Panggil HANYA kalau pengguna secara "
                "eksplisit meminta ZIP/arsip (mis. 'kirim semua perbaikan dalam zip'). Untuk sistem baru "
                "non-Roblox, sistem sudah mengirim ZIP otomatis; jangan memanggil tool ini lagi kecuali diminta."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]

# (BARU) tool pemeriksa sintaks
PROJECT_TOOL_SCHEMAS += [
    {
        "type": "function",
        "function": {
            "name": "project_check",
            "description": (
                "Memeriksa SINTAKS (kode TIDAK dijalankan) file Python, JSON, Lua/Luau di proyek: "
                "blok/kurung tidak seimbang, string tidak ditutup, operator salah (!=, &&, ||), dsb. "
                "Path kosong = periksa semua file yang didukung di proyek. File yang kamu tulis/edit "
                "sudah otomatis diperiksa (lihat bidang 'pemeriksaan'); pakai tool ini untuk memeriksa "
                "ulang setelah memperbaiki, atau untuk memeriksa file/proyek yang diunggah pengguna."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File atau folder relatif terhadap akar proyek. Kosongkan untuk seluruh proyek."},
                },
                "required": [],
            },
        },
    },
]

# (BARU) tool rencana kerja tersimpan
_PLAN_ITEM_PROPS = {
    "nomor": {"type": "integer", "description": "Nomor langkah."},
    "status": {"type": "string", "enum": list(_PLAN_STATUS), "description": "belum, sedang, selesai, atau batal."},
    "catatan": {"type": "string", "description": "Catatan singkat (opsional), mis. alasan batal."},
}

PROJECT_TOOL_SCHEMAS += [
    {
        "type": "function",
        "function": {
            "name": "project_plan",
            "description": (
                "Rencana kerja TERSIMPAN untuk tugas besar (3+ langkah atau beberapa file). "
                "action=buat (tujuan + langkah) membuat rencana baru; tambah menambah langkah; "
                "perbarui mengubah status langkah (nomor + status, atau pembaruan untuk beberapa "
                "langkah sekaligus); lihat menampilkan; hapus menghapus. Rencana tetap tersimpan "
                "antar giliran dan muncul di bagian RENCANA KERJA pada prompt."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["buat", "tambah", "perbarui", "lihat", "hapus"], "description": "Isi selalu. Kalau kosong, ditebak dari parameter lain."},
                    "tujuan": {"type": "string", "description": "Tujuan akhir, satu kalimat (untuk action=buat)."},
                    "langkah": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Daftar langkah pendek dan konkret, berurutan (maks 12).",
                    },
                    "nomor": _PLAN_ITEM_PROPS["nomor"],
                    "status": _PLAN_ITEM_PROPS["status"],
                    "catatan": _PLAN_ITEM_PROPS["catatan"],
                    "pembaruan": {
                        "type": "array",
                        "description": "Beberapa pembaruan status sekaligus (hemat putaran).",
                        "items": {
                            "type": "object",
                            "properties": _PLAN_ITEM_PROPS,
                            "required": ["nomor", "status"],
                        },
                    },
                },
            },
        },
    },
]

PROJECT_TOOL_FUNCTIONS = {
    "project_tree": project_tree,
    "project_read": project_read,
    "project_search": project_search,
    "project_write": project_write,
    "project_edit": project_edit,
    "project_send_file": project_send_file,
    "project_send_zip": project_send_zip,
    "project_check": project_check,                  # (BARU)
    "project_plan": project_plan,                    # (BARU)
}