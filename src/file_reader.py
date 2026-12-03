"""
CLAY FILE READER
================================================
Modul untuk mengekstrak teks dari file yang
dilampirkan user di chat (PDF, Word, TXT, ZIP), supaya
isinya bisa dibaca dan dipahami oleh CLAY lewat
pipeline teks biasa (src/brain.py -> think()).

Catatan penting:
CLAY (Groq / gpt-oss-120b) TIDAK membaca file secara
langsung. Yang terjadi di sini murni ekstraksi teks di
sisi server, lalu teks itu disisipkan ke pesan user
sebelum dikirim ke AI Engine.

Untuk GAMBAR, lihat src/vision.py -- itu jalur terpisah
karena gambar butuh model multimodal (bukan ekstraksi
teks).
"""

import os

# Ekstensi yang didukung untuk ekstraksi teks dokumen.
# (BARU) .zip ditambahkan: isinya dibaca di memori, TIDAK
# pernah di-extract ke disk.
DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".zip"}

# Ekstensi yang dianggap gambar (ditangani src/vision.py).
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

# Batas ukuran file yang diterima (bytes). 15 MB.
MAX_FILE_SIZE = 15 * 1024 * 1024


def _env_int(nama, bawaan):
    """BARU: baca angka dari .env; kalau kosong/salah pakai bawaan."""

    try:
        return int(os.getenv(nama, "").strip() or bawaan)
    except ValueError:
        return bawaan


# Batas panjang teks hasil ekstraksi yang disisipkan ke
# prompt. (BARU) Dinaikkan dari 12000: prompt besar kini otomatis
# diarahkan ke Gemini (lihat AMBANG_PROMPT_BESAR di src/brain.py).
# Bisa diubah lewat .env: CLAY_MAKS_KARAKTER_DOKUMEN=40000
MAX_EXTRACTED_CHARS = _env_int("CLAY_MAKS_KARAKTER_DOKUMEN", 40000)


# =========================================
# PENGATURAN KHUSUS ZIP (BARU)
# =========================================

# Batas panjang teks hasil baca ZIP (struktur + isi file).
# Bisa diubah lewat .env: CLAY_MAKS_KARAKTER_ZIP=60000
MAX_ZIP_CHARS = _env_int("CLAY_MAKS_KARAKTER_ZIP", 60000)

# Batas total ukuran file yang BERPOTENSI dibaca setelah di-unzip
# (folder sampah seperti .venv/models tidak dihitung).
MAX_ZIP_UNCOMPRESSED = 200 * 1024 * 1024

# Batas keras jumlah entri di dalam ZIP (sebelum disaring).
MAX_ZIP_ENTRIES = 100000

# Batas karakter per file yang dicuplik ke prompt.
MAX_CHARS_PER_ZIP_FILE = 6000

# Batas byte yang dibaca per file (cukup untuk 1 cuplikan).
MAX_BYTES_PER_ZIP_FILE = 200 * 1024

# Batas baris struktur yang ditampilkan.
MAX_ZIP_TREE_LINES = 80

# Folder yang dilewati (sampah build / dependensi / sistem).
ZIP_SKIP_DIRS = {
    ".git", ".svn", ".hg", ".idea", ".vscode", ".venv", "venv", "env",
    "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache",
    "dist", "build", ".next", ".cache", "__macosx", "site-packages",
}

# Ekstensi yang dianggap file teks/kode (hanya ini yang dibaca).
ZIP_TEXT_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".htm", ".css", ".scss",
    ".json", ".md", ".txt", ".lua", ".luau", ".cs", ".java", ".kt", ".c",
    ".cpp", ".h", ".hpp", ".go", ".rs", ".php", ".rb", ".sh", ".bat",
    ".ps1", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".sql", ".xml",
    ".vue", ".svelte", ".csv", ".env.example",
}

# Nama file tanpa ekstensi yang tetap dianggap teks.
ZIP_TEXT_NAMES = {"readme", "dockerfile", "makefile", "requirements.txt"}

# File yang dibaca lebih dulu (paling menjelaskan isi proyek).
ZIP_PRIORITAS_UTAMA = (
    "readme", "requirements.txt", "package.json", "pyproject.toml",
)
ZIP_PRIORITAS_KEDUA = (
    "main.py", "app.py", "web.py", "index.html", "index.js", "settings.py",
)


class FileReadError(Exception):
    """Dilempar kalau file gagal dibaca/di-extract."""
    pass


def get_extension(filename):
    return os.path.splitext(filename or "")[1].lower()


def is_image(filename):
    return get_extension(filename) in IMAGE_EXTENSIONS


def is_supported_document(filename):
    return get_extension(filename) in DOCUMENT_EXTENSIONS


def _extract_pdf(file_bytes):
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise FileReadError(
            "Library 'pypdf' belum terpasang. "
            "Jalankan: pip install pypdf"
        ) from error

    import io

    reader = PdfReader(io.BytesIO(file_bytes))

    pages_text = []
    for page in reader.pages:
        pages_text.append(page.extract_text() or "")

    text = "\n".join(pages_text).strip()

    if not text:
        raise FileReadError(
            "Tidak ada teks yang bisa diambil dari PDF ini "
            "(kemungkinan hasil scan/gambar tanpa OCR)."
        )

    return text


def _extract_docx(file_bytes):
    try:
        import docx
    except ImportError as error:
        raise FileReadError(
            "Library 'python-docx' belum terpasang. "
            "Jalankan: pip install python-docx"
        ) from error

    import io

    document = docx.Document(io.BytesIO(file_bytes))

    paragraphs = [p.text for p in document.paragraphs if p.text.strip()]

    # Ambil juga teks dari tabel, karena banyak dokumen
    # penting (invoice, laporan) isinya tabel.
    for table in document.tables:
        for row in table.rows:
            cells_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells_text:
                paragraphs.append(" | ".join(cells_text))

    text = "\n".join(paragraphs).strip()

    if not text:
        raise FileReadError("Dokumen Word ini kosong atau tidak berisi teks.")

    return text


def _extract_txt(file_bytes):
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return file_bytes.decode(encoding).strip()
        except UnicodeDecodeError:
            continue

    raise FileReadError("Gagal membaca encoding file teks ini.")


# =========================================
# PEMBACA ZIP (BARU)
# =========================================

def _zip_is_secret(path):
    """
    True kalau file ini kemungkinan berisi rahasia (API key,
    password, kunci privat). Isinya TIDAK PERNAH dibaca/dikirim
    ke AI Engine; hanya namanya yang muncul di struktur.
    """

    name = os.path.basename(path).lower()

    if name == ".env":
        return True

    if name.startswith(".env.") and not name.endswith((".example", ".sample")):
        return True

    if name.endswith((".pem", ".key", ".p12", ".pfx", ".keystore")):
        return True

    if name in ("id_rsa", "id_ed25519"):
        return True

    return "secret" in name or "credential" in name


def _zip_is_skipped_dir(path):
    """True kalau file berada di dalam folder yang dilewati."""

    parts = [p.lower() for p in path.replace("\\", "/").split("/")[:-1]]

    return any(p in ZIP_SKIP_DIRS for p in parts)


def _zip_is_text_file(path):
    """True kalau file dianggap teks/kode yang layak dibaca."""

    name = os.path.basename(path).lower()

    if name in ZIP_TEXT_NAMES or name.startswith("readme"):
        return True

    return get_extension(name) in ZIP_TEXT_EXTENSIONS


def _zip_priority(path, size):
    """Kunci urut: file penting dulu, lalu yang dangkal, lalu yang kecil."""

    name = os.path.basename(path).lower()
    depth = path.count("/")

    if name.startswith(ZIP_PRIORITAS_UTAMA):
        rank = 0
    elif name in ZIP_PRIORITAS_KEDUA:
        rank = 1
    else:
        rank = 2

    return (rank, depth, size, path)


def _zip_common_root(paths):
    """Kalau semua file ada di 1 folder induk yang sama, kembalikan nama foldernya."""

    pertama = {p.split("/")[0] for p in paths if "/" in p}

    if len(pertama) == 1 and all("/" in p for p in paths):
        return next(iter(pertama)) + "/"

    return ""


def _zip_format_size(size):
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _zip_decode(data):
    """Decode byte jadi teks; kembalikan None kalau terlihat biner."""

    if b"\x00" in data[:2048]:
        return None

    for encoding in ("utf-8", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue

    return None


def _extract_zip(file_bytes, filename="file.zip"):
    """
    Baca ZIP di memori (TIDAK di-extract ke disk) lalu susun ringkasan:
    1) struktur file/folder, 2) cuplikan isi file teks/kode terpenting.
    Rahasia (.env, kunci) dan folder sampah dilewati.
    """

    import io
    import zipfile

    try:
        zf = zipfile.ZipFile(io.BytesIO(file_bytes))
    except zipfile.BadZipFile as error:
        raise FileReadError(
            "File ZIP ini rusak atau bukan ZIP yang valid."
        ) from error

    with zf:

        entri = [i for i in zf.infolist() if not i.is_dir()]

        if not entri:
            raise FileReadError("ZIP ini kosong.")

        if len(entri) > MAX_ZIP_ENTRIES:
            raise FileReadError(
                f"ZIP berisi terlalu banyak file ({len(entri)}; "
                f"maks {MAX_ZIP_ENTRIES})."
            )

        if all(i.flag_bits & 0x1 for i in entri):
            raise FileReadError(
                "ZIP ini dikunci password, CLAY tidak bisa membukanya."
            )

        # --- pilah file: dilewati / rahasia / terbaca ---
        jalur = [i.filename.replace("\\", "/") for i in entri]
        akar = _zip_common_root(jalur)

        dilewati_folder = {}
        rahasia = []
        tampil = []

        for info, path in zip(entri, jalur):

            if _zip_is_skipped_dir(path):
                nama_folder = next(
                    (p for p in path.split("/")[:-1]
                     if p.lower() in ZIP_SKIP_DIRS),
                    "?"
                )
                dilewati_folder[nama_folder] = (
                    dilewati_folder.get(nama_folder, 0) + 1
                )
                continue

            if _zip_is_secret(path):
                rahasia.append(path)
                continue

            tampil.append((info, path))

        # anti zip-bomb: hanya file yang berpotensi dibaca yang dihitung
        total_asli = sum(info.file_size for info, _ in tampil)

        if total_asli > MAX_ZIP_UNCOMPRESSED:
            raise FileReadError(
                "Ukuran isi ZIP setelah dibuka terlalu besar "
                f"(maks {MAX_ZIP_UNCOMPRESSED // (1024 * 1024)} MB, "
                "tidak termasuk folder seperti .venv/node_modules)."
            )

        if not tampil:
            raise FileReadError(
                "ZIP ini hanya berisi file yang dilewati "
                "(folder sampah atau file rahasia)."
            )

        # --- bagian 1: header + struktur ---
        baris = [
            f"[ZIP '{filename}': {len(entri)} file total, "
            f"{len(tampil)} file relevan, "
            f"{_zip_format_size(total_asli)} setelah dibuka]",
            "",
            "STRUKTUR:",
        ]

        if len(tampil) <= MAX_ZIP_TREE_LINES:

            for info, path in sorted(tampil, key=lambda x: x[1]):
                rel = path[len(akar):] if akar and path.startswith(akar) else path
                baris.append(f"- {rel} ({_zip_format_size(info.file_size)})")

        else:

            # proyek besar: ringkas per folder (2 tingkat teratas)
            hitung = {}

            for info, path in tampil:
                rel = path[len(akar):] if akar and path.startswith(akar) else path
                bagian = rel.split("/")[:-1][:2]
                kunci = "/".join(bagian) + "/" if bagian else "(root)"
                hitung[kunci] = hitung.get(kunci, 0) + 1

            for kunci in sorted(hitung)[:MAX_ZIP_TREE_LINES]:
                baris.append(f"- {kunci} ({hitung[kunci]} file)")

            if len(hitung) > MAX_ZIP_TREE_LINES:
                baris.append(
                    f"- ... dan {len(hitung) - MAX_ZIP_TREE_LINES} folder lain"
                )

        if dilewati_folder:
            daftar = ", ".join(
                f"{n} ({c} file)" for n, c in sorted(dilewati_folder.items())
            )
            baris.append(f"(Folder dilewati: {daftar})")

        if rahasia:
            baris.append(
                f"(File rahasia TIDAK dibaca demi keamanan: "
                f"{', '.join(os.path.basename(r) for r in rahasia[:10])})"
            )

        teks = "\n".join(baris) + "\n"

        # --- bagian 2: cuplikan isi file penting ---
        kandidat = [
            (info, path) for info, path in tampil
            if _zip_is_text_file(path)
        ]
        kandidat.sort(key=lambda x: _zip_priority(x[1], x[0].file_size))

        sisa = MAX_ZIP_CHARS - len(teks) - 80
        dibaca = 0
        bagian_isi = []

        for info, path in kandidat:

            if sisa < 300:
                break

            try:
                with zf.open(info) as f:
                    data = f.read(MAX_BYTES_PER_ZIP_FILE)
            except Exception:
                continue

            isi = _zip_decode(data)

            if not isi or not isi.strip():
                continue

            rel = path[len(akar):] if akar and path.startswith(akar) else path
            judul = f"=== {rel} ===\n"

            batas = min(MAX_CHARS_PER_ZIP_FILE, sisa - len(judul) - 40)

            isi = isi.strip()

            if len(isi) > batas:
                isi = isi[:batas] + "\n[...file dipotong...]"

            blok = judul + isi + "\n"
            bagian_isi.append(blok)
            sisa -= len(blok)
            dibaca += 1

        if not bagian_isi:
            raise FileReadError(
                "ZIP ini tidak berisi file teks/kode yang bisa dibaca."
            )

        teks += "\nISI FILE PENTING:\n" + "\n".join(bagian_isi)

        belum = len(kandidat) - dibaca

        if belum > 0:
            teks += (
                f"\n[{belum} file teks lain tidak ikut disertakan "
                "karena batas panjang.]"
            )

        return teks


def extract_text(filename, file_bytes):
    """
    Dispatcher utama: pilih extractor sesuai ekstensi file,
    lalu kembalikan teks polos (dipotong ke MAX_EXTRACTED_CHARS
    kalau perlu).

    Melempar FileReadError kalau tipe file tidak didukung atau
    ekstraksi gagal.
    """

    if len(file_bytes) > MAX_FILE_SIZE:
        raise FileReadError(
            f"File terlalu besar (maks {MAX_FILE_SIZE // (1024 * 1024)} MB)."
        )

    ext = get_extension(filename)

    if ext == ".pdf":
        text = _extract_pdf(file_bytes)
    elif ext == ".docx":
        text = _extract_docx(file_bytes)
    elif ext in (".txt", ".md"):
        text = _extract_txt(file_bytes)
    elif ext == ".zip":
        # BARU: ZIP punya batas panjang sendiri
        text = _extract_zip(file_bytes, filename)
    else:
        raise FileReadError(
            f"Tipe file '{ext}' belum didukung. "
            "Format yang didukung: PDF, DOCX, TXT, MD, ZIP."
        )

    batas = MAX_ZIP_CHARS if ext == ".zip" else MAX_EXTRACTED_CHARS

    if len(text) > batas:
        text = (
            text[:batas]
            + "\n\n[...dipotong, dokumen terlalu panjang...]"
        )

    return text