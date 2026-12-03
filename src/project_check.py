"""
CLAY -- PEMERIKSA SINTAKS PROYEK (BARU)
=======================================

Dipakai mode proyek (src/project.py) supaya CLAY bisa memeriksa hasil
tulisannya sendiri, lalu memperbaikinya kalau ada kesalahan (siklus
tulis -> periksa -> perbaiki).

Yang diperiksa (HANYA sintaks, kode TIDAK PERNAH dijalankan):

  - Python (.py)       : compile() bawaan Python (tidak mengeksekusi apa pun)
  - JSON (.json)       : json.loads()
  - Lua / Luau (.lua, .luau, termasuk .server.luau dsb.) :
        pemeriksa heuristik buatan sendiri (tanpa program luar):
          * keseimbangan blok function/if/do/while/for/repeat vs end/until
          * keseimbangan kurung ( ) [ ] { }
          * string, komentar panjang, dan string interpolasi yang tidak ditutup
          * kesalahan bahasa lain yang sering terbawa: !=, &&, ||, !, ++,
            serta tanda kutip "pintar" dan karakter asing di luar string

Catatan jujur: pemeriksa Luau ini heuristik. Lolos pemeriksaan berarti
sintaksnya tampak wajar, BUKAN berarti logika atau game-nya sudah teruji.
"""

import json
import re
import warnings

MAX_MASALAH = 8                    # maksimal masalah yang dilaporkan per file

EKSTENSI_LUA = (".lua", ".luau")
EKSTENSI_DIDUKUNG = (".py", ".json") + EKSTENSI_LUA

# File JSON yang lazim berisi komentar (bukan JSON murni) tidak diperiksa.
_JSON_LONGGAR = ("tsconfig", "jsconfig", ".eslintrc", ".babelrc")


# ---------------------------------------------------------------- umum

def jenis_didukung(path):
    """True kalau ekstensi file ini bisa diperiksa."""

    return str(path or "").lower().endswith(EKSTENSI_DIDUKUNG)


def _nama_dasar(path):
    return str(path or "").replace("\\", "/").rsplit("/", 1)[-1].lower()


def periksa_teks(path, teks):
    """
    Periksa isi sebuah file.

    Return None kalau jenis file belum didukung. Selain itu dict:
        {"status": "ok" | "ada_masalah", "jenis": "...",
         "masalah": [{"baris": n, "pesan": "..."}]}   # "masalah" hanya bila ada
    """

    nama = _nama_dasar(path)
    teks = "" if teks is None else str(teks)

    if nama.endswith(".py"):
        jenis, daftar = "Python", _periksa_python(teks, nama)
    elif nama.endswith(".json"):
        if nama.startswith(_JSON_LONGGAR):
            return None
        jenis, daftar = "JSON", _periksa_json(teks)
    elif nama.endswith(EKSTENSI_LUA):
        jenis, daftar = "Luau", _periksa_luau(teks)
    else:
        return None

    if not daftar:
        return {"status": "ok", "jenis": jenis}

    daftar = sorted(daftar, key=lambda x: x[0])
    hasil = {
        "status": "ada_masalah",
        "jenis": jenis,
        "masalah": [
            {"baris": baris, "pesan": pesan}
            for baris, pesan in daftar[:MAX_MASALAH]
        ],
    }
    if len(daftar) > MAX_MASALAH:
        hasil["total_masalah"] = len(daftar)
    return hasil


# ---------------------------------------------------------------- Python & JSON

def _periksa_python(teks, nama):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            compile(teks, nama, "exec", dont_inherit=True)
    except SyntaxError as e:
        pesan = f"{type(e).__name__}: {e.msg}"
        potongan = (e.text or "").strip()
        if potongan:
            pesan += f" -> {potongan[:80]}"
        return [(e.lineno or 1, pesan)]
    except (ValueError, RecursionError, MemoryError) as e:
        return [(1, f"Kode tidak bisa diperiksa: {e}")]
    return []


def _periksa_json(teks):
    try:
        json.loads(teks.lstrip("\ufeff"))
    except json.JSONDecodeError as e:
        return [(e.lineno, f"JSON tidak valid: {e.msg} (kolom {e.colno})")]
    except RecursionError:
        return [(1, "JSON terlalu dalam untuk diperiksa.")]
    return []


# ---------------------------------------------------------------- Luau: tokenisasi

_KATA_KUNCI = {
    "and", "break", "do", "else", "elseif", "end", "false", "for", "function",
    "if", "in", "local", "nil", "not", "or", "repeat", "return", "then",
    "true", "until", "while",
}

_RE_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_RE_ANGKA = re.compile(
    r"0[xX][0-9a-fA-F_]+|0[bB][01_]+|(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d+)?"
)
_RE_LONG_BUKA = re.compile(r"\[(=*)\[")

# Operator lebih dari satu karakter (yang terpanjang dicoba lebih dulu).
_OP_PANJANG = (
    "...", "..=", "//=",
    "==", "~=", "<=", ">=", "..", "::", "->", "+=", "-=", "*=", "/=", "%=",
    "^=", "//",
    "!=", "&&", "||", "++",          # bukan Luau: dilaporkan sebagai kesalahan
)
_OP_TUNGGAL = set("+-*/%^#&<>=~(){}[];:,.|?@!")

_PESAN_OP_SALAH = {
    "!=": "Luau tidak punya '!='. Pakai '~=' untuk 'tidak sama dengan'.",
    "&&": "Luau tidak punya '&&'. Pakai 'and'.",
    "||": "Luau tidak punya '||'. Pakai 'or'.",
    "++": "Luau tidak punya '++'. Pakai 'x += 1'.",
    "!": "Luau tidak punya '!'. Pakai 'not'.",
}


def _lewati_interpolasi(teks, i):
    """
    Lewati string interpolasi Luau (`teks {ekspresi} teks`) yang dimulai
    di indeks i (karakter backtick). Return indeks SETELAH backtick penutup,
    atau None kalau tidak ditutup.
    """

    n = len(teks)
    j = i + 1
    dalam = 0

    while j < n:
        ch = teks[j]

        if ch == "\\":
            j += 2
            continue

        if dalam == 0:
            if ch == "`":
                return j + 1
            if ch == "{":
                dalam = 1
            j += 1
            continue

        if ch == "{":
            dalam += 1
        elif ch == "}":
            dalam -= 1
        elif ch == "`":
            k = _lewati_interpolasi(teks, j)
            if k is None:
                return None
            j = k
            continue
        elif ch in "\"'":
            k = j + 1
            while k < n and teks[k] != ch and teks[k] != "\n":
                if teks[k] == "\\":
                    k += 1
                k += 1
            j = k
        j += 1

    return None


def _tokenisasi(teks):
    """
    Pecah kode Luau jadi token (jenis, nilai, baris).
    Return (token, masalah, fatal). fatal=True kalau tokenisasi harus
    berhenti (mis. string/komentar tidak ditutup) sehingga sisa file
    tidak bisa dianalisis dengan benar.
    """

    token = []
    masalah = []
    n = len(teks)
    i = 0
    baris = 1

    while i < n:
        c = teks[i]

        if c == "\n":
            baris += 1
            i += 1
            continue

        if c in " \t\r":
            i += 1
            continue

        # ---- komentar
        if c == "-" and teks.startswith("--", i):
            m = _RE_LONG_BUKA.match(teks, i + 2)
            if m:
                tutup = "]" + m.group(1) + "]"
                j = teks.find(tutup, m.end())
                if j == -1:
                    masalah.append((baris, "Komentar panjang '--[[' tidak ditutup (penutup ']]' tidak ada)."))
                    return token, masalah, True
                baris += teks.count("\n", i, j)
                i = j + len(tutup)
            else:
                j = teks.find("\n", i)
                i = n if j == -1 else j
            continue

        # ---- string biasa
        if c in "\"'":
            awal = baris
            j = i + 1
            while True:
                if j >= n or teks[j] == "\n":
                    masalah.append((awal, f"String yang dibuka dengan {c} tidak ditutup di baris yang sama."))
                    return token, masalah, True
                ch = teks[j]
                if ch == "\\":
                    nxt = teks[j + 1:j + 2]
                    if nxt == "\r" and teks[j + 2:j + 3] == "\n":
                        j += 3
                        baris += 1
                        continue
                    if nxt == "\n":
                        baris += 1
                    j += 2
                    continue
                if ch == c:
                    break
                j += 1
            token.append(("str", "", awal))
            i = j + 1
            continue

        # ---- string panjang [[ ... ]]
        if c == "[":
            m = _RE_LONG_BUKA.match(teks, i)
            if m:
                tutup = "]" + m.group(1) + "]"
                j = teks.find(tutup, m.end())
                if j == -1:
                    masalah.append((baris, "String panjang '[[' tidak ditutup (penutup ']]' tidak ada)."))
                    return token, masalah, True
                token.append(("str", "", baris))
                baris += teks.count("\n", i, j)
                i = j + len(tutup)
                continue

        # ---- string interpolasi `...`
        if c == "`":
            akhir = _lewati_interpolasi(teks, i)
            if akhir is None:
                masalah.append((baris, "String interpolasi (backtick) tidak ditutup."))
                return token, masalah, True
            token.append(("str", "", baris))
            baris += teks.count("\n", i, akhir)
            i = akhir
            continue

        # ---- angka
        if c.isdigit() or (c == "." and teks[i + 1:i + 2].isdigit()):
            m = _RE_ANGKA.match(teks, i)
            if m:
                token.append(("num", "", baris))
                i = m.end()
                continue

        # ---- identifier / kata kunci
        m = _RE_ID.match(teks, i)
        if m:
            kata = m.group(0)
            token.append(("kw" if kata in _KATA_KUNCI else "id", kata, baris))
            i = m.end()
            continue

        # ---- operator / tanda baca
        op = None
        for kandidat in _OP_PANJANG:
            if teks.startswith(kandidat, i):
                op = kandidat
                break
        if op is None and c in _OP_TUNGGAL:
            op = c

        if op is not None:
            if op in _PESAN_OP_SALAH:
                masalah.append((baris, _PESAN_OP_SALAH[op]))
            token.append(("op", op, baris))
            i += len(op)
            continue

        # ---- karakter yang tidak dikenal di luar string/komentar
        if c in "\u201c\u201d\u2018\u2019":
            masalah.append((baris, f"Tanda kutip 'pintar' {c} di luar string. Pakai kutip lurus \" atau '."))
        else:
            masalah.append((baris, f"Karakter tidak valid di luar string/komentar: {c!r}."))
        i += 1

    return token, masalah, False


# ---------------------------------------------------------------- Luau: struktur blok

# Token sebelum 'if' yang berarti 'if' itu awal PERNYATAAN (butuh 'end').
_KW_AKHIR_PERNYATAAN = {"then", "do", "else", "repeat", "end", "break", "nil", "true", "false"}
_OP_AKHIR_PERNYATAAN = {")", "]", "}", ";", "...", "?", ">"}

_PASANGAN = {")": "(", "]": "[", "}": "{"}


def _jenis_if(token, idx, blok):
    """
    Bedakan 'if' pernyataan (butuh 'end') dari 'if' ekspresi Luau
    (`x = if a then b else c`, tidak pakai 'end').
    Return "pernyataan", "ekspresi", atau "lanjut" (rantai 'else if' di
    dalam if-ekspresi).
    """

    sebelum = token[idx - 1] if idx else None

    if blok and blok[-1][0] == "ekspresi":
        if sebelum and sebelum[0] == "kw" and sebelum[1] == "else":
            return "lanjut"
        return "ekspresi"

    if sebelum is None:
        return "pernyataan"

    jenis, nilai, _ = sebelum

    if jenis in ("id", "num", "str"):
        return "pernyataan"
    if jenis == "kw":
        return "pernyataan" if nilai in _KW_AKHIR_PERNYATAAN else "ekspresi"
    if nilai in _OP_AKHIR_PERNYATAAN:
        return "pernyataan"
    return "ekspresi"


def _buang_ekspresi(blok):
    while blok and blok[-1][0] == "ekspresi":
        blok.pop()


def _analisis_struktur(token):
    """
    Periksa keseimbangan blok dan kurung. Berhenti di kesalahan struktur
    pertama (kesalahan berikutnya biasanya hanya akibat berantai).
    """

    masalah = []
    blok = []        # [jenis, baris, sudah_do]
    kurung = []      # [simbol, baris, jumlah_blok_saat_dibuka]
    n = len(token)

    for idx in range(n):
        jenis, nilai, baris = token[idx]

        if jenis == "op":
            if nilai in "([{":
                kurung.append([nilai, baris, len(blok)])
            elif nilai in _PASANGAN:
                if not kurung:
                    masalah.append((baris, f"Tanda '{nilai}' berlebih: tidak ada '{_PASANGAN[nilai]}' pembukanya."))
                    return masalah
                atas = kurung[-1]
                if atas[0] != _PASANGAN[nilai]:
                    masalah.append((
                        baris,
                        f"Tanda '{nilai}' tidak cocok dengan '{atas[0]}' yang dibuka di baris {atas[1]}."
                    ))
                    return masalah
                if len(blok) > atas[2]:
                    b = blok[-1]
                    masalah.append((
                        baris,
                        f"Blok '{_nama_blok(b[0])}' (baris {b[1]}) belum ditutup sebelum '{nilai}' "
                        f"yang menutup '{atas[0]}' dari baris {atas[1]}."
                    ))
                    return masalah
                kurung.pop()
            continue

        if jenis != "kw":
            continue

        if nilai == "function":
            blok.append(["function", baris, True])

        elif nilai == "if":
            klas = _jenis_if(token, idx, blok)
            if klas == "pernyataan":
                blok.append(["if", baris, True])
            elif klas == "ekspresi":
                blok.append(["ekspresi", baris, True])

        elif nilai in ("while", "for"):
            blok.append([nilai, baris, False])

        elif nilai == "do":
            if blok and blok[-1][0] in ("while", "for") and not blok[-1][2]:
                blok[-1][2] = True
            else:
                blok.append(["do", baris, True])

        elif nilai == "repeat":
            blok.append(["repeat", baris, True])

        elif nilai == "else":
            if blok and blok[-1][0] == "ekspresi":
                lanjutan = token[idx + 1] if idx + 1 < n else None
                if not (lanjutan and lanjutan[0] == "kw" and lanjutan[1] == "if"):
                    blok.pop()

        elif nilai in ("end", "until"):
            _buang_ekspresi(blok)

            if not blok:
                masalah.append((baris, f"'{nilai}' berlebih: tidak ada blok yang sedang terbuka."))
                return masalah

            b = blok[-1]

            if nilai == "end" and b[0] == "repeat":
                masalah.append((baris, f"'end' tidak bisa menutup 'repeat' (baris {b[1]}); repeat harus ditutup 'until'."))
                return masalah
            if nilai == "until" and b[0] != "repeat":
                masalah.append((
                    baris,
                    f"'until' tidak punya 'repeat' pasangannya; blok terbuka terakhir adalah "
                    f"'{_nama_blok(b[0])}' (baris {b[1]})."
                ))
                return masalah
            if b[0] in ("while", "for") and not b[2]:
                masalah.append((b[1], f"'{b[0]}' tidak punya 'do' sebelum 'end' di baris {baris}."))
                return masalah
            if kurung and kurung[-1][2] > len(blok) - 1:
                masalah.append((
                    baris,
                    f"Tanda '{kurung[-1][0]}' (baris {kurung[-1][1]}) belum ditutup sebelum '{nilai}' di baris {baris}."
                ))
                return masalah

            blok.pop()

    # ---- akhir file: apa yang masih terbuka?
    _buang_ekspresi_akhir = [b for b in blok if b[0] != "ekspresi"]
    for b in reversed(_buang_ekspresi_akhir[-3:]):
        penutup = "until" if b[0] == "repeat" else "end"
        masalah.append((b[1], f"Blok '{_nama_blok(b[0])}' dibuka di baris {b[1]} tetapi tidak pernah ditutup (kurang '{penutup}')."))

    for b in blok:
        if b[0] == "ekspresi":
            masalah.append((b[1], f"'if' ekspresi di baris {b[1]} tidak punya 'else'."))
            break

    for k in kurung[-3:]:
        masalah.append((k[1], f"Tanda '{k[0]}' dibuka di baris {k[1]} tetapi tidak pernah ditutup."))

    return masalah


def _nama_blok(jenis):
    return {"ekspresi": "if (ekspresi)"}.get(jenis, jenis)


def _periksa_luau(teks):
    token, masalah, fatal = _tokenisasi(teks)
    if fatal:
        return masalah
    return masalah + _analisis_struktur(token)