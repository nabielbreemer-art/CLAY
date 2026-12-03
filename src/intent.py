"""
CLAY -- PEMAHAMAN PERINTAH PENGIRIMAN (ZIP vs per file), multi-bahasa
=====================================================================

Dipakai oleh mode PROYEK untuk memutuskan, DARI KALIMAT PENGGUNA SENDIRI
(tidak bergantung pada model), apakah hasil kerja harus dikirim sebagai:

  * ZIP        ("kirim dalam bentuk zip", "send it as a zip", "envíalo en zip")
  * per file   ("kirim per file", "satu per satu", "send each file separately")

dan apakah sebuah chat biasa perlu otomatis menjadi chat PROYEK
(supaya CLAY punya folder dan tool untuk benar-benar membuat file).

Prinsip:
  - Kata kunci banyak bahasa (Indonesia, Inggris, Melayu, Spanyol, Prancis,
    Jerman, Portugis, Italia, Turki, Mandarin, Jepang, Korea, Rusia, Arab).
  - NEGASI dipahami: "jangan zip", "bukan zip, per file saja", "without zip",
    "sin zip", "不要zip" tidak dianggap meminta ZIP.
  - Hanya pustaka standar, tanpa panggilan model.
"""

import re
import unicodedata

# Batas kata untuk token Latin/Sirilik (CJK/Arab/Hangul/Kana dicocokkan tanpa batas).
_B_L = r"(?<![A-Za-zÀ-ÿ0-9_\u0400-\u04FF])"
_B_R = r"(?![A-Za-zÀ-ÿ0-9_\u0400-\u04FF])"

_NOBOUND = re.compile(r"[\u0600-\u06FF\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF]")


def _alt(words, raw=False):
    """Gabungkan daftar kata jadi satu regex alternatif dengan batas kata yang tepat."""

    parts = []
    for w in words:
        if raw:
            body = w
            bound = not _NOBOUND.search(re.sub(r"\\.", "", w))
        else:
            body = re.escape(w).replace(r"\ ", r"\s+")
            bound = not _NOBOUND.search(w)
        parts.append((_B_L + body + _B_R) if bound else body)
    return re.compile("(?:" + "|".join(parts) + ")", re.IGNORECASE)


def _norm(text):
    t = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.sub(r"[ \t]+", " ", t)


# ---------------------------------------------------------------- kamus

_SEND = _alt([
    # id / ms
    "kirim", "kirimkan", "kirimin", "kirimi", "mengirim", "ngirim", "ngirimin", "kasih", "kasihkan",
    "kasi", "berikan", "beri", "memberi", "serahkan", "sertakan", "lampirkan", "tunjukkan", "tunjukin",
    "tampilkan", "perlihatkan", "unduhkan", "ambilkan", "minta", "hantar", "hantarkan", "bagi", "tunjuk",
    # en
    "send", "sending", "give", "provide", "share", "show", "deliver", "attach", "export", "download", "hand over",
    # es
    "envía", "envia", "enviar", "envíame", "enviame", "envíalo", "enviamelo", "mándame", "mandame", "manda",
    "mandar", "dame", "muestra", "muéstrame", "muestrame", "entrega", "entrégame", "pásame", "pasame",
    # fr
    "envoie", "envoyer", "envoyez", "envoie-moi", "donne", "donne-moi", "donnez", "montre", "montrez", "fournis",
    # de
    "sende", "senden", "schick", "schicke", "schicken", "gib", "gebe", "geben", "zeig", "zeige", "zeigen", "liefere",
    # pt / it
    "envie", "mande", "mandar", "me dá", "me da", "mostra", "mostre", "forneça", "invia", "inviami", "mandami", "dammi",
    # tr
    "gönder", "gonder", "göster",
    # zh / ja / ko
    "发送", "发给", "给我", "提供", "展示", "导出", "下载", "送って", "送信", "見せて", "ダウンロード", "出して",
    "보내", "보내줘", "보내주세요", "줘", "주세요", "보여", "다운로드",
    # ru / ar
    "отправь", "отправьте", "пришли", "пришлите", "дай", "дайте", "покажи", "скинь",
    "أرسل", "ارسل", "أعطني", "اعطني", "اعرض", "أظهر",
])

# kata "发" / "传" (satu aksara) dipisah supaya tidak memicu di kata lain
_SEND_CJK1 = re.compile(r"(?:发|传|送)(?=.{0,6}(?:文件|压缩|zip|代码|给))", re.IGNORECASE)

_FILE = _alt([
    "file", "files", "filenya", "file-file", "berkas", "fail",
    "archivo", "archivos", "fichier", "fichiers", "datei", "dateien", "arquivo", "arquivos", "dosya", "dosyalar",
    "文件", "ファイル", "파일", "ملف", "ملفات",
])
_FILE_RU = re.compile(r"(?<![а-яё])файл\w*", re.IGNORECASE)

_ZIP = _alt([
    r"zip(?:ped|kan|pen|file)?", r"\.zip", "rar", "7z", "tgz", r"tar\.gz", "arsip", r"archives?",
    r"compress\w*", r"kompres\w*", r"comprim\w+", r"komprimiert\w*",
    "压缩", "圧縮", "압축", "アーカイブ", "아카이브", "ملف مضغوط", "مضغوط", "أرشيف",
], raw=True)
_ZIP_RU = re.compile(r"(?<![а-яё])архив\w*", re.IGNORECASE)

_PER_FILE = _alt([
    r"per[\s-]?file", "perfile", r"file[\s-]?(?:per|by)[\s-]?file", r"file[\s-]demi[\s-]file",
    r"satu[\s-]?per[\s-]?satu", r"satu[\s-]?persatu", "persatu", r"satu[\s-]satu",
    r"per[\s-]?(?:skrip|script)", r"(?:tiap|setiap|masing[\s-]?masing|each|every)\s+(?:file|fail|script|skrip|berkas)",
    r"one[\s-]by[\s-]one", r"one\s+at\s+a\s+time", r"individual(?:ly)?(?:\s+files)?", r"separate(?:ly)?(?:\s+files)?",
    "terpisah", r"sendiri[\s-]sendiri", r"as\s+(?:separate\s+)?files", "berasingan", r"fail\s+demi\s+fail",
    r"uno\s+por\s+uno", r"archivo\s+por\s+archivo", r"cada\s+archivo", r"por\s+separado", r"archivos\s+separados",
    "individualmente", r"un\s+par\s+un", r"fichier\s+par\s+fichier", r"chaque\s+fichier", r"s[ée]par[ée]ment",
    r"fichiers\s+s[ée]par[ée]s", r"einzeln\w*", r"datei\s+f[üu]r\s+datei", r"jede\s+datei", "getrennt",
    r"um\s+por\s+um", r"arquivo\s+por\s+arquivo", r"cada\s+arquivo", "separadamente", r"arquivos\s+separados",
    r"tek\s+tek", r"dosya\s+dosya", r"her\s+dosya",
    "逐个", "一个一个", "每个文件", "分别", "单独", "逐一", "分开",
    "一つずつ", "1つずつ", "個別", "ファイルごと", "別々",
    "하나씩", "각각", "개별", "파일별", "따로",
    "واحدا تلو الآخر", "كل ملف", "منفصل", "على حدة",
], raw=True)
_PER_FILE_RU = re.compile(r"по\s+одному|каждый\s+файл|по\s+отдельности|отдельно|файл\s+за\s+файлом", re.IGNORECASE)

_ALL = _alt([
    "semua", "seluruh", "semuanya", "all", "every", "everything", "todos", "todo", "tous", "alle", "tudo", "todo el",
    "所有", "全部", "すべて", "全て", "모든", "전부", "كل",
])
_ALL_RU = re.compile(r"(?<![а-яё])(?:все|всё|весь)(?![а-яё])", re.IGNORECASE)

_BUILD_VERB = _alt([
    "buat", "buatkan", "buatin", "bikin", "bikinkan", "bikinin", "membuat", "membikin", "rancang", "kembangkan",
    "bangun", "buatlah", "create", "build", "make", "generate", "write", "code", "develop", "implement", "craft",
    "crea", "crear", "haz", "hacer", "genera", "escribe", "crée", "créer", "fais", "faire", "génère", "écris",
    "erstelle", "erstellen", "baue", "bauen", "mach", "schreibe", "crie", "criar", "faça", "gere", "escreva",
    "做", "制作", "创建", "生成", "开发", "建立", "作って", "作成", "作る", "書いて", "開発",
    "만들어", "만들", "작성", "생성", "개발", "создай", "сделай", "напиши", "разработай",
    "اصنع", "أنشئ", "انشئ", "اكتب",
])
_BUILD_NOUN = _alt([
    "website", "web", "situs", "aplikasi", "app", "apps", "game", "bot", "script", "skrip", "program",
    "landing page", "halaman", "api", "backend", "frontend", "plugin", "modul", "module", "library", "tool",
    "sitio web", "página", "pagina", "aplicación", "aplicacion", "juego", "jeu", "site", "application",
    "webseite", "spiel", "anwendung", "网站", "网页", "应用", "游戏", "程序", "脚本",
    "ウェブサイト", "アプリ", "ゲーム", "サイト", "웹사이트", "앱", "게임", "프로그램", "موقع", "تطبيق", "لعبة",
])
_BUILD_NOUN_RU = re.compile(r"(?<![а-яё])(?:сайт|приложени\w*|игр\w*|программ\w*)", re.IGNORECASE)
_BUILD_SYSTEM = re.compile(
    r"(?<![a-z])sistem(?![a-z])", re.IGNORECASE)
_CODE_CTX = _alt(["roblox", "luau", "lua", "kode", "code", "script", "skrip", "game", "html", "css", "js", "python", "javascript"])

_NEG = _alt([
    "jangan", "janganlah", "tanpa", "bukan", "bkn", "gausah", "gak usah", "ga usah", "g usah", "ngga usah",
    "nggak usah", "enggak usah", "tidak usah", "tak usah", "ndak usah", "tidak perlu", "nggak perlu", "gak perlu",
    "ga perlu", "enggak perlu", "tak perlu", "no", "not", "don't", "dont", "do not", "without", "never",
    "instead of", "rather than", "no need", "sin", "sans", "ohne", "nicht", "kein", "keine", "nao", "não", "sem",
    "nunca", "jamais", "不要", "不用", "别", "말고", "하지 마", "하지마", "без", "не", "بدون", "ليس",
])
_NEG_AR = re.compile(r"(?<![\u0600-\u06FF])لا(?![\u0600-\u06FF])")
# Pertanyaan INFORMASI tentang zip ("cara membuat file zip", "what is a zip") bukan permintaan pengiriman.
_HOWTO = _alt([
    "cara", "bagaimana", "gimana", "apa itu", "tutorial", "jelaskan", "how to", "how do i", "how can i", "what is",
    "what's", "explain", "cómo", "como hacer", "comment faire", "wie kann", "什么是", "怎么", "如何", "とは", "어떻게",
])
_CLAUSE_CUT = re.compile(r"[,.;!?\n]|\b(?:tapi|namun|but|however|sedangkan|melainkan)\b|[，。；！？]")


def _negated(t, start):
    """Apakah kata di posisi `start` dinegasikan dalam klausa yang sama?"""

    window = t[max(0, start - 30):start]
    cuts = list(_CLAUSE_CUT.finditer(window))
    if cuts:
        window = window[cuts[-1].end():]
    return (bool(_NEG.search(window)) or bool(_NEG_AR.search(window))
            or bool(re.search(r"(?:不要|不用|别|不)\s*$", window)))


def _howto_before(t, start):
    window = t[max(0, start - 40):start]
    cuts = list(_CLAUSE_CUT.finditer(window))
    if cuts:
        window = window[cuts[-1].end():]
    return bool(_HOWTO.search(window))


def _hits(regex_list, t):
    out = []
    for rx in regex_list:
        out.extend(rx.finditer(t))
    return out


def analyze_delivery(text):
    """
    Analisis satu pesan pengguna. Mengembalikan dict:

      zip          : minta ZIP (dan tidak dinegasikan, ada kata kirim/buat)
      no_zip       : menolak ZIP secara eksplisit ("jangan zip", "tanpa zip")
      per_file     : minta dikirim per file (frasa "per file" ATAU "kirim file ..." tanpa ZIP)
      per_explicit : minta per file dengan frasa eksplisit ("satu per satu", "each file")
      send         : ada kata kerja kirim/berikan/tunjukkan
      file_send    : kirim + kata "file"
      all          : ada kata "semua/all/todos/..."
      build        : minta membuat sesuatu (buat/bikin/create + website/app/game/...)
    """

    t = _norm(text)
    if not t.strip():
        return dict(zip=False, no_zip=False, per_file=False, per_explicit=False,
                    send=False, file_send=False, all=False, build=False)

    send = bool(_SEND.search(t) or _SEND_CJK1.search(t))
    has_file = bool(_FILE.search(t) or _FILE_RU.search(t))

    build_verb = bool(_BUILD_VERB.search(t))
    build_noun = bool(_BUILD_NOUN.search(t) or _BUILD_NOUN_RU.search(t) or
                      (_BUILD_SYSTEM.search(t) and _CODE_CTX.search(t)))
    build = build_verb and build_noun

    zip_hits = _hits([_ZIP, _ZIP_RU], t)
    zip_pos = [m for m in zip_hits if not _negated(t, m.start()) and not _howto_before(t, m.start())]
    zip_neg = [m for m in zip_hits if _negated(t, m.start())]
    ctx = send or build
    zip_yes = bool(zip_pos) and ctx

    per_hits = _hits([_PER_FILE, _PER_FILE_RU], t)
    per_pos = [m for m in per_hits if not _negated(t, m.start())]
    per_explicit = bool(per_pos)

    file_send = send and has_file
    # "tanpa zip, filenya aja" -> menolak ZIP + menyebut file = minta per file
    per_file = per_explicit or (file_send and not zip_yes) or (bool(zip_neg) and has_file and not zip_yes)

    return dict(
        zip=zip_yes,
        no_zip=bool(zip_neg) and not zip_yes,
        per_file=per_file,
        per_explicit=per_explicit,
        send=send,
        file_send=file_send,
        all=bool(_ALL.search(t) or _ALL_RU.search(t)),
        build=build,
    )


def wants_project_mode(text):
    """
    Perlu otomatis menjadikan chat biasa sebagai chat PROYEK?
    Ya kalau pengguna meminta ZIP, meminta per file (dengan kata kirim/buat),
    atau meminta dibuatkan sesuatu sekaligus dikirim sebagai file.
    """

    d = analyze_delivery(text)
    if d["zip"]:
        return True
    if d["per_explicit"] and (d["send"] or d["build"]):
        return True
    if d["file_send"] and d["build"]:
        return True
    return False