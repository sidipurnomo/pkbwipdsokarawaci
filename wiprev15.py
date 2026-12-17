import hashlib
import io
import json
import re
import time
import urllib.parse
import zipfile
from datetime import datetime

import pandas as pd
import requests
import streamlit as st

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


# ==========================================
# 1. KONFIGURASI CLOUD, CLOUDINARY & API
# ==========================================
SPREADSHEET_ID = "1SJCyPYrFiWSH1IPAD1wNpt1Sv-5UT4d3UneFaq-2HSI"

DEFAULT_APPS_SCRIPT_URL = (
    "https://script.google.com/macros/s/AKfycbymJleUVekj_Yh3wOkZQwTdypE9E58CWlyuKeGAmegMTg03G3ADI6qnrrG-9RKBLKOJ/exec"
)

# Kredensial Cloudinary (dapat juga diubah melalui menu Diagnostik Aplikasi)
DEFAULT_CLOUDINARY_CLOUD_NAME = "ko4njijx"
DEFAULT_CLOUDINARY_UPLOAD_PRESET = "xyok4boe"
DEFAULT_CLOUDINARY_API_KEY = "191483229228329"
DEFAULT_CLOUDINARY_API_SECRET = "wwoU8Ce2qArtVYaaKxw302aqkBY"
DEFAULT_CLOUDINARY_FOLDER = "PKB_WIP_DSO_KARAWACI"

# Konfigurasi WhatsApp Gateway (Green API)
GREEN_API_HOST = "https://7107.api.greenapi.com"
GREEN_API_ID_INSTANCE = "710722681804"
GREEN_API_TOKEN = "1adfea21b7d0429aa3fb6b88463955fbc5ccde8b52234b0792"

WA_SA_MAP = {
    "SAHRIM022761": "6281399211266",
    "MAULAN030509": "6281366664391",
    "BERLIA039884": "6283893470438",
    "MUHAMM086163": "628558825962",
}

SA_BODY_REPAIR = ["SAHRIM022761", "SAHRIM"]

WA_SA_BR_FALLBACK = ["6287774134574"]
WA_SA_GR_FALLBACK = ["6287774134574"]
WA_ADMIN_PART = ["6289630028860", "6285888874700"]

# Nama Asuransi ditambahkan di urutan paling akhir agar tidak menggeser urutan
# kolom lama (A-P) pada Google Sheets saat add_row berbasis array values.
STANDARD_COLUMNS = [
    "No PKB",
    "Tipe Kendaraan",
    "No Polisi",
    "Nama Customer",
    "Kategori",
    "Status Pekerjaan",
    "Nama SA",
    "Tgl PKB",
    "Tanggal Terakhir Diupdate",
    "Keterangan Lanjutan",
    "Foto PKB",
    "Status SPK Asuransi",
    "Status Pembayaran OR",
    "Kelengkapan Dokumen Asuransi",
    "No Telp Customer",
    "Jenis Tamu",
    "Nama Asuransi",
]

# Kolom khusus kendaraan tamu yang disembunyikan pada tabel dashboard utama
# (tetap tersedia di database & menu TAMBAH MOBIL TAMU)
GUEST_ONLY_COLUMNS = ["No Telp Customer", "Jenis Tamu"]

# Urutan kolom tampilan dashboard agar Progress (%) berdampingan dengan Status Pekerjaan
# dan Nama Asuransi berdampingan dengan kolom administrasi asuransi lainnya.
DASHBOARD_COLUMNS_ORDER = [
    "No PKB",
    "Tipe Kendaraan",
    "No Polisi",
    "Nama Customer",
    "Kategori",
    "Status Pekerjaan",
    "Progress (%)",
    "Nama SA",
    "Tgl PKB",
    "Umur PKB (Hari)",
    "Tanggal Terakhir Diupdate",
    "Keterangan Lanjutan",
    "Preview Foto",
    "Foto PKB",
    "Nama Asuransi",
    "Status SPK Asuransi",
    "Status Pembayaran OR",
    "Kelengkapan Dokumen Asuransi",
]

# ==========================================
# SINGLE SOURCE OF TRUTH: STATUS & PROGRESS (%)
# ==========================================
STATUS_PROGRESS_GR = {
    "Menunggu Pekerjaan": 10,
    "Menunggu Part": 50,
    "Sedang Dikerjakan": 60,
    "Quality Control": 90,
    "Selesai": 100,
}

STATUS_PROGRESS_BR = {
    "Antrian Pekerjaan": 10,
    "Bongkar": 20,
    "Ketok / Las": 30,
    "Dempul": 40,
    "Epoxy": 50,
    "Pengecatan / Oven": 60,
    "Poles": 70,
    "Perakitan / Pemasangan": 80,
    "Menunggu Part": 50,
    "Quality Control": 90,
    "Selesai": 100,
}

STATUS_PROGRESS_SAP = {
    "WIP": 30,
    "PCON": 50,
    "CONF": 70,
    "REL": 85,
    "COMP": 90,
    "CLSD": 100,
    "CLOSED": 100,
    "DONE": 100,
}

STATUS_DONE_SET = {
    "selesai",
    "done",
    "closed",
    "clsd",
    "finish",
    "finished",
    "sudah selesai",
    "selesai dikerjakan",
}

DEFAULT_ASURANSI_OPTIONS = [
    "Asuransi Astra (Garda Oto)",
    "Adira / Autocillin (Zurich)",
    "Allianz",
    "Asuransi Sinar Mas",
    "Sompo Insurance",
    "Tokio Marine",
    "BCA Insurance",
    "BRI Insurance",
    "Mandiri AXA",
    "Mega Insurance",
    "Asuransi Central Asia (ACA)",
    "Lippo General Insurance",
    "Asuransi Ramayana",
    "MSIG Indonesia",
    "Tugu Insurance",
    "Malacca Trust",
    "Raksa Pratikara",
    "Asuransi Bintang",
    "Pan Pacific Insurance",
    "Chubb General Insurance",
    "LAINNYA (Ketik Manual)",
]

OPSI_SPK_ASURANSI = ["-", "Menunggu SPK", "SPK Turun", "Revisi SPK"]
OPSI_PEMBAYARAN_OR = ["-", "Belum Bayar OR", "Sudah Bayar OR"]
OPSI_DOKUMEN_ASURANSI = ["-", "Dokumen Belum Lengkap", "Dokumen Lengkap"]

COLUMN_ALIASES = {
    "no pkb": "No PKB",
    "nomor pkb": "No PKB",
    "pkb": "No PKB",
    "no wo": "No PKB",
    "wo": "No PKB",
    "tipe kendaraan": "Tipe Kendaraan",
    "type kendaraan": "Tipe Kendaraan",
    "tipe": "Tipe Kendaraan",
    "type": "Tipe Kendaraan",
    "model": "Tipe Kendaraan",
    "kendaraan": "Tipe Kendaraan",
    "no polisi": "No Polisi",
    "nomor polisi": "No Polisi",
    "nopol kendaraan": "No Polisi",
    "no pol": "No Polisi",
    "nopol": "No Polisi",
    "plat": "No Polisi",
    "plat nomor": "No Polisi",
    "nama customer": "Nama Customer",
    "customer name": "Nama Customer",
    "customer": "Nama Customer",
    "nama pelanggan": "Nama Customer",
    "pelanggan": "Nama Customer",
    "pemilik": "Nama Customer",
    "no telp customer": "No Telp Customer",
    "no telp": "No Telp Customer",
    "nomor telepon": "No Telp Customer",
    "no telepon": "No Telp Customer",
    "telepon": "No Telp Customer",
    "telp": "No Telp Customer",
    "no hp": "No Telp Customer",
    "hp": "No Telp Customer",
    "no wa": "No Telp Customer",
    "whatsapp": "No Telp Customer",
    "kontak": "No Telp Customer",
    "jenis tamu": "Jenis Tamu",
    "tipe tamu": "Jenis Tamu",
    "kategori tamu": "Jenis Tamu",
    "keperluan tamu": "Jenis Tamu",
    "jenis kunjungan": "Jenis Tamu",
    "kategori": "Kategori",
    "kategori pekerjaan": "Kategori",
    "jenis pekerjaan": "Kategori",
    "jenis service": "Kategori",
    "jenis servis": "Kategori",
    "jenis gr br": "Kategori",
    "jenis": "Kategori",
    "tipe pekerjaan": "Kategori",
    "tipe service": "Kategori",
    "category": "Kategori",
    "kat": "Kategori",
    "divisi": "Kategori",
    "bengkel": "Kategori",
    "status pekerjaan": "Status Pekerjaan",
    "status progress": "Status Pekerjaan",
    "status unit": "Status Pekerjaan",
    "status": "Status Pekerjaan",
    "progress": "Status Pekerjaan",
    "nama sa": "Nama SA",
    "sa": "Nama SA",
    "service advisor": "Nama SA",
    "advisor": "Nama SA",
    "tgl pkb": "Tgl PKB",
    "tanggal pkb": "Tgl PKB",
    "tgl masuk": "Tgl PKB",
    "tanggal masuk": "Tgl PKB",
    "tanggal": "Tgl PKB",
    "tgl": "Tgl PKB",
    "tanggal terakhir diupdate": "Tanggal Terakhir Diupdate",
    "last update": "Tanggal Terakhir Diupdate",
    "updated at": "Tanggal Terakhir Diupdate",
    "keterangan lanjutan": "Keterangan Lanjutan",
    "keterangan": "Keterangan Lanjutan",
    "ket": "Keterangan Lanjutan",
    "catatan": "Keterangan Lanjutan",
    "keluhan": "Keterangan Lanjutan",
    "foto pkb": "Foto PKB",
    "foto": "Foto PKB",
    "link foto": "Foto PKB",
    "dokumentasi": "Foto PKB",
    "nama asuransi": "Nama Asuransi",
    "asuransi": "Nama Asuransi",
    "pihak asuransi": "Nama Asuransi",
    "perusahaan asuransi": "Nama Asuransi",
    "nama insurance": "Nama Asuransi",
    "insurance": "Nama Asuransi",
    "status spk asuransi": "Status SPK Asuransi",
    "status spk": "Status SPK Asuransi",
    "status asuransi": "Status SPK Asuransi",
    "spk": "Status SPK Asuransi",
    "status pembayaran or": "Status Pembayaran OR",
    "status pembayaran": "Status Pembayaran OR",
    "pembayaran or": "Status Pembayaran OR",
    "status or": "Status Pembayaran OR",
    "kelengkapan dokumen asuransi": "Kelengkapan Dokumen Asuransi",
    "kelengkapan dokumen": "Kelengkapan Dokumen Asuransi",
    "dokumen asuransi": "Kelengkapan Dokumen Asuransi",
}

DAIHATSU_LOGO_PNG = (
    "https://images.seeklogo.com/logo-png/3/1/"
    "daihatsu-logo-png_seeklogo-38135.png"
)

PAGES = [
    {
        "id": "semua_wip",
        "label": "SEMUA WIP",
        "title": "Database WIP",
        "subtitle": "Monitoring Unit WIP",
    },
    {
        "id": "mobile",
        "label": "📱 TAMPILAN MOBILE",
        "title": "Update Cepat Progress (Mode Mobile)",
        "subtitle": "Pilih atau cari nomor polisi untuk memperbarui status pekerjaan dari perangkat mobile.",
    },
    {
        "id": "antrean_gr",
        "label": "🛠️ ANTREAN GR",
        "title": "Daftar Antrean General Repair (GR)",
        "subtitle": "Monitoring seluruh unit General Repair yang sedang dalam proses pengerjaan.",
    },
    {
        "id": "update_gr",
        "label": "📝 UPDATE GR",
        "title": "Update Progress General Repair (GR)",
        "subtitle": "Perbarui status pekerjaan, catatan teknisi, dan foto progress unit GR.",
    },
    {
        "id": "antrean_br",
        "label": "🔨 ANTREAN BR",
        "title": "Daftar Antrean Body Repair (BR)",
        "subtitle": "Monitoring seluruh unit Body Repair yang sedang dalam tahap perbaikan bodi & cat.",
    },
    {
        "id": "update_br",
        "label": "📝 UPDATE BR",
        "title": "Update Progress Body Repair (BR)",
        "subtitle": "Perbarui tahapan Body Repair beserta foto progress wajib dan status asuransi.",
    },
    {
        "id": "riwayat_selesai",
        "label": "✅ RIWAYAT SELESAI",
        "title": "Riwayat Kendaraan Selesai",
        "subtitle": "Arsip unit kendaraan yang telah menyelesaikan seluruh tahapan pekerjaan.",
    },
    {
        "id": "tambah_tamu",
        "label": "➕ TAMBAH MOBIL TAMU",
        "title": "Input Kendaraan Tamu / Manual",
        "subtitle": "Pencatatan unit tamu GR, BR, Tamu, atau keperluan lainnya secara manual.",
    },
]

PAGE_MAP = {p["id"]: p for p in PAGES}


# ==========================================
# 2. INISIALISASI HALAMAN & SESSION STATE
# ==========================================
st.set_page_config(
    page_title="PKB WIP DSO KARAWACI",
    page_icon=DAIHATSU_LOGO_PNG,
    layout="wide",
    initial_sidebar_state="expanded",
)


def _get_secret_or_default(key_name, default_val):
    try:
        return str(st.secrets.get(key_name, default_val)).strip()
    except Exception:
        return str(default_val).strip()


def _get_initial_page():
    try:
        qp = str(st.query_params.get("page", "")).strip()
        if qp in PAGE_MAP:
            return qp
    except Exception:
        pass
    return "semua_wip"


SESSION_DEFAULTS = {
    "apps_script_url": _get_secret_or_default("APPS_SCRIPT_URL", DEFAULT_APPS_SCRIPT_URL),
    "cloudinary_cloud_name": _get_secret_or_default("CLOUDINARY_CLOUD_NAME", DEFAULT_CLOUDINARY_CLOUD_NAME),
    "cloudinary_upload_preset": _get_secret_or_default("CLOUDINARY_UPLOAD_PRESET", DEFAULT_CLOUDINARY_UPLOAD_PRESET),
    "cloudinary_api_key": _get_secret_or_default("CLOUDINARY_API_KEY", DEFAULT_CLOUDINARY_API_KEY),
    "cloudinary_api_secret": _get_secret_or_default("CLOUDINARY_API_SECRET", DEFAULT_CLOUDINARY_API_SECRET),
    "cloudinary_folder": _get_secret_or_default("CLOUDINARY_FOLDER", DEFAULT_CLOUDINARY_FOLDER),
    "selected_sheet_tab": "DATABASE",
    "logged_in": False,
    "last_activity": time.time(),
    "active_page": _get_initial_page(),
}

for _k, _v in SESSION_DEFAULTS.items():
    if _k not in st.session_state:
        st.session_state[_k] = _v

if st.session_state.get("active_page") not in PAGE_MAP:
    st.session_state["active_page"] = "semua_wip"


def navigate_to(page_id):
    if page_id not in PAGE_MAP:
        page_id = "semua_wip"
    st.session_state["active_page"] = page_id
    st.session_state["last_activity"] = time.time()
    try:
        st.query_params["page"] = page_id
    except Exception:
        pass
    st.rerun()


def get_apps_script_url():
    return str(st.session_state.get("apps_script_url", DEFAULT_APPS_SCRIPT_URL)).strip()


def get_cloudinary_config():
    return {
        "cloud_name": str(st.session_state.get("cloudinary_cloud_name", "")).strip(),
        "upload_preset": str(st.session_state.get("cloudinary_upload_preset", "")).strip(),
        "api_key": str(st.session_state.get("cloudinary_api_key", "")).strip(),
        "api_secret": str(st.session_state.get("cloudinary_api_secret", "")).strip(),
        "folder": str(st.session_state.get("cloudinary_folder", DEFAULT_CLOUDINARY_FOLDER)).strip(),
    }


# ==========================================
# 3. CSS STYLING
# ==========================================
st.markdown(
    """
    <style>
        .stApp { background-color: #f7fdf7 !important; }
        div.stButton > button, div.stDownloadButton > button {
            border-radius: 10px;
            border: 1px solid #4caf50;
            background-color: #ffffff;
            color: #1b5e20;
            font-weight: 700;
            transition: all 0.15s ease-in-out;
        }
        div.stButton > button:hover, div.stDownloadButton > button:hover {
            background-color: #4caf50;
            color: white;
            border-color: #2e7d32;
        }
        div.stButton > button[kind="primary"] {
            background-color: #2e7d32 !important;
            color: #ffffff !important;
            border: 1px solid #1b5e20 !important;
            box-shadow: 0 2px 6px rgba(46, 125, 50, 0.25);
        }
        div[data-testid="metric-container"] {
            background: radial-gradient(circle at top left, #ffffff, #e8f5e9) !important;
            border-radius: 25px !important;
            padding: 15px 10px !important;
            border: 2px solid #aed581 !important;
            text-align: center !important;
        }
        .title-glowing {
            text-align: center;
            color: #2e7d32;
            font-family: 'Arial Black', sans-serif;
            display: flex;
            justify-content: center;
            align-items: center;
        }
        .page-banner {
            background: linear-gradient(135deg, #e8f5e9 0%, #f1f8e9 100%);
            border-left: 6px solid #2e7d32;
            border-radius: 12px;
            padding: 14px 18px;
            margin-bottom: 16px;
        }
        .page-banner h3 {
            margin: 0 0 4px 0;
            color: #1b5e20;
            font-size: 20px;
        }
        .page-banner p {
            margin: 0;
            color: #33691e;
            font-size: 13px;
        }
        .summary-preview-box {
            background-color: #f1f8e9;
            border: 1px solid #c5e1a5;
            border-radius: 8px;
            padding: 10px 14px;
            margin-bottom: 10px;
            font-size: 13px;
            color: #1b5e20;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


# ==========================================
# 4. FUNGSI UTILITAS & NORMALISASI DATA
# ==========================================
def clean_cell_value(val, fallback="-"):
    if val is None:
        return fallback
    s = str(val).strip()
    if s.lower() in {"", "none", "nan", "null"}:
        return fallback
    return s


def extract_html_error_detail(html_text):
    title_m = re.search(r"<title>(.*?)</title>", html_text, re.IGNORECASE | re.DOTALL)
    title = title_m.group(1).strip() if title_m else "Error"
    body_text = re.sub(
        r"<style.*?</style>|<script.*?</script>|<[^>]+>",
        " ",
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    body_clean = re.sub(r"\s+", " ", body_text).strip()
    return f"{title}: {body_clean[:240]}" if body_clean else title


def sanitize_filename_part(val, fallback="DATA"):
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", str(val or "").strip().upper()).strip("_")
    return cleaned if cleaned else fallback


def build_photo_filename_stem(nopol, status, urutan=None, with_timestamp=False):
    nopol_part = sanitize_filename_part(nopol, fallback="UNIT")
    status_part = sanitize_filename_part(status, fallback="PROGRESS")
    parts = [nopol_part, status_part]
    if urutan is not None:
        parts.append(str(urutan))
    if with_timestamp:
        parts.append(datetime.now().strftime("%Y%m%d_%H%M%S"))
    return "_".join(parts)


def extract_photo_urls(foto_val):
    raw = str(foto_val or "").strip()
    if not raw or raw == "-":
        return []
    return [u.strip() for u in raw.split(",") if u.strip().startswith("http")]


def format_cloud_image_url(url):
    u = str(url).strip()
    if "res.cloudinary.com" in u:
        return u
    m = re.search(r"(?:id=|/d/)([a-zA-Z0-9_-]{15,})", u)
    if "drive.google.com" in u and m:
        return f"https://drive.google.com/thumbnail?id={m.group(1)}&sz=w1200"
    return u


def get_direct_download_url(url):
    u = str(url).strip()
    if "res.cloudinary.com" in u and "/image/upload/" in u and "/fl_attachment" not in u:
        return u.replace("/image/upload/", "/image/upload/fl_attachment/", 1)
    m = re.search(r"(?:id=|/d/)([a-zA-Z0-9_-]{15,})", u)
    if "drive.google.com" in u and m:
        return f"https://drive.google.com/uc?export=download&id={m.group(1)}"
    return u


@st.cache_data(ttl=300, show_spinner=False)
def fetch_image_bytes(url):
    try:
        target = format_cloud_image_url(url)
        res = requests.get(target, timeout=15)
        if res.status_code == 200 and res.content:
            ctype = res.headers.get("Content-Type", "image/jpeg").lower()
            ext = "png" if "png" in ctype else "jpg"
            mime = "image/png" if ext == "png" else "image/jpeg"
            return res.content, ext, mime
    except Exception:
        pass
    return None, "jpg", "image/jpeg"


def build_photos_zip(urls, nopol, status):
    zip_buf = io.BytesIO()
    added = 0
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, u in enumerate(urls):
            img_bytes, ext, _ = fetch_image_bytes(u)
            if img_bytes:
                stem = build_photo_filename_stem(nopol, status, urutan=i + 1)
                fname = f"{stem}.{ext}"
                zf.writestr(fname, img_bytes)
                added += 1
    if added == 0:
        return None
    zip_buf.seek(0)
    return zip_buf.getvalue()


def normalize_kategori(row):
    raw_kat = str(row.get("Kategori", "-")).strip().upper()
    sa = str(row.get("Nama SA", "-")).strip().upper()
    pkb = str(row.get("No PKB", "-")).strip().upper()

    if raw_kat not in ["", "-", "NONE", "NAN", "NULL"]:
        if (
            "BODY" in raw_kat
            or raw_kat in ["BR", "BP", "B/R", "B&P"]
            or re.search(r"\b(BR|BP)\b", raw_kat)
        ):
            return "Body Repair"
        if (
            "GENERAL" in raw_kat
            or raw_kat in ["GR", "PM", "G/R"]
            or re.search(r"\b(GR|PM)\b", raw_kat)
        ):
            return "General Repair"

    if any(sa_br in sa for sa_br in SA_BODY_REPAIR):
        return "Body Repair"

    if re.search(r"[-_/]BR[-_/]|^BR\d", pkb):
        return "Body Repair"
    if re.search(r"[-_/]GR[-_/]|^GR\d", pkb):
        return "General Repair"

    return "General Repair"


def clean_status_key(status):
    s = clean_cell_value(status, fallback="").lower()
    if not s or s == "-":
        return ""
    s = re.sub(r"\(\s*\d+\s*%?\s*\)$", "", s).strip()
    s = re.sub(r"\s*[/&]\s*", " / ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def is_status_done(status):
    st_key = clean_status_key(status)
    if not st_key:
        return False
    return st_key in STATUS_DONE_SET or st_key.startswith("selesai ")


def _build_normalized_status_map(progress_dict):
    return {clean_status_key(k): (k, v) for k, v in progress_dict.items()}


_NORM_GR_MAP = _build_normalized_status_map(STATUS_PROGRESS_GR)
_NORM_BR_MAP = _build_normalized_status_map(STATUS_PROGRESS_BR)
_NORM_SAP_MAP = _build_normalized_status_map(STATUS_PROGRESS_SAP)


def find_canonical_status(status, kategori):
    """Mengembalikan nama status baku jika cocok (case & spasi toleran)."""
    st_key = clean_status_key(status)
    if not st_key:
        return "-"

    kat_up = str(kategori or "").strip().lower()
    primary_map = _NORM_BR_MAP if kat_up in ["body repair", "br"] else _NORM_GR_MAP
    other_map = _NORM_GR_MAP if kat_up in ["body repair", "br"] else _NORM_BR_MAP

    if st_key in primary_map:
        return primary_map[st_key][0]
    if is_status_done(st_key):
        return "Selesai"
    if st_key in _NORM_SAP_MAP:
        return _NORM_SAP_MAP[st_key][0]
    if st_key in other_map:
        return other_map[st_key][0]

    # Alias ejaan umum agar sinkron dengan status dropdown
    if "menunggu part" in st_key or "tunggu part" in st_key or "waiting part" in st_key or "indent part" in st_key:
        return "Menunggu Part"
    if "antre" in st_key or "antri" in st_key or "queue" in st_key:
        return "Antrian Pekerjaan" if kat_up in ["body repair", "br"] else "Menunggu Pekerjaan"
    if "menunggu pekerjaan" in st_key:
        return "Antrian Pekerjaan" if kat_up in ["body repair", "br"] else "Menunggu Pekerjaan"
    if "bongkar" in st_key:
        return "Bongkar"
    if "ketok" in st_key or re.search(r"\blas\b", st_key):
        return "Ketok / Las"
    if "dempul" in st_key:
        return "Dempul"
    if "epoxy" in st_key or "epoksi" in st_key:
        return "Epoxy"
    if "pengecatan" in st_key or "oven" in st_key or "paint" in st_key or re.search(r"\bcat\b", st_key):
        return "Pengecatan / Oven"
    if "poles" in st_key or "polish" in st_key:
        return "Poles"
    if "perakitan" in st_key or "rakit" in st_key or "pemasangan" in st_key or "assembly" in st_key:
        return "Perakitan / Pemasangan"
    if "quality control" in st_key or re.search(r"\bqc\b", st_key) or "finishing" in st_key:
        return "Quality Control"
    if "sedang dikerjakan" in st_key or "dikerjakan" in st_key or "on progress" in st_key or "in progress" in st_key:
        return "Sedang Dikerjakan"

    return clean_cell_value(status, fallback="-")


def hitung_progress(kategori, status):
    st_key = clean_status_key(status)
    if not st_key:
        return 0

    if is_status_done(st_key):
        return 100

    # Jika pengguna menuliskan angka persentase eksplisit (mis. "75%")
    m_pct = re.fullmatch(r"(\d{1,3})\s*%", st_key)
    if m_pct:
        return max(0, min(100, int(m_pct.group(1))))

    kat_up = str(kategori or "").strip().lower()
    primary_map = _NORM_BR_MAP if kat_up in ["body repair", "br"] else _NORM_GR_MAP
    other_map = _NORM_GR_MAP if kat_up in ["body repair", "br"] else _NORM_BR_MAP

    if st_key in primary_map:
        return int(primary_map[st_key][1])
    if st_key in _NORM_SAP_MAP:
        return int(_NORM_SAP_MAP[st_key][1])
    if st_key in other_map:
        return int(other_map[st_key][1])

    canonical = find_canonical_status(status, kategori)
    canon_key = clean_status_key(canonical)
    if canon_key in primary_map:
        return int(primary_map[canon_key][1])
    if canon_key in _NORM_SAP_MAP:
        return int(_NORM_SAP_MAP[canon_key][1])
    if canon_key in other_map:
        return int(other_map[canon_key][1])

    # Fallback tahapan umum
    if "menunggu" in st_key or "waiting" in st_key or "open" in st_key or "estimasi" in st_key:
        return 10
    if "proses" in st_key or "kerja" in st_key:
        return 60
    if "cuci" in st_key or "test" in st_key:
        return 90

    return 0


def build_options_and_index(base_options, current_value, insert_before=None):
    """Menyusun opsi selectbox secara toleran huruf besar/kecil tanpa menghilangkan nilai lama di Sheet."""
    options = list(base_options)
    curr_clean = clean_cell_value(current_value, fallback="-")

    if curr_clean == "-":
        return options, 0 if "-" in options else 0

    lower_map = {str(opt).strip().lower(): i for i, opt in enumerate(options)}
    curr_low = curr_clean.lower()
    if curr_low in lower_map:
        return options, lower_map[curr_low]

    if insert_before and insert_before in options:
        pos = options.index(insert_before)
        options.insert(pos, curr_clean)
        return options, pos

    options.append(curr_clean)
    return options, len(options) - 1


def build_status_options(base_options, current_status, kategori):
    """Menjaga kesinkronan opsi status dropdown dengan status yang sudah ada di Google Sheets."""
    options = list(base_options)
    curr_clean = clean_cell_value(current_status, fallback="-")
    if curr_clean == "-":
        return options, 0

    canonical = find_canonical_status(curr_clean, kategori)
    lower_map = {opt.strip().lower(): i for i, opt in enumerate(options)}

    if canonical.strip().lower() in lower_map:
        return options, lower_map[canonical.strip().lower()]
    if curr_clean.lower() in lower_map:
        return options, lower_map[curr_clean.lower()]

    # Pertahankan status lama (mis. kode SAP seperti REL/CONF/WIP) agar tidak ter-reset saat update asuransi saja
    options.insert(0, curr_clean)
    return options, 0


def clean_header_key(col_name):
    return re.sub(r"[\s._\-/()]+", " ", str(col_name).strip().lower()).strip()


def _fuzzy_map_column(key):
    if key in COLUMN_ALIASES:
        return COLUMN_ALIASES[key]
    if "progress" in key and "%" in key:
        return None
    if "persentase" in key or "percent" in key:
        return None
    if "pkb" in key or re.search(r"\bwo\b", key):
        return "No PKB"
    if "polisi" in key or "nopol" in key or "plat" in key:
        return "No Polisi"
    if "telp" in key or "telepon" in key or re.search(r"\b(hp|wa)\b", key) or "whatsapp" in key:
        return "No Telp Customer"
    if "jenis tamu" in key or "tipe tamu" in key or "kunjungan" in key:
        return "Jenis Tamu"
    if "customer" in key or "cust" in key or "pelanggan" in key or "pemilik" in key:
        return "Nama Customer"
    if "tipe" in key or "type" in key or "kendaraan" in key or "model" in key:
        return "Tipe Kendaraan"
    if re.search(r"\bsa\b", key) or "advisor" in key:
        return "Nama SA"
    if "kategori" in key or "jenis" in key or "divisi" in key:
        return "Kategori"
    if "dokumen" in key:
        return "Kelengkapan Dokumen Asuransi"
    if "spk" in key:
        return "Status SPK Asuransi"
    if "pembayaran" in key or ("status" in key and re.search(r"\bor\b", key)):
        return "Status Pembayaran OR"
    if "status" in key and "asuransi" in key:
        return "Status SPK Asuransi"
    if "asuransi" in key or "insurance" in key:
        return "Nama Asuransi"
    if "status" in key or key == "progress" or "status progress" in key:
        return "Status Pekerjaan"
    if "tgl" in key or "tanggal" in key:
        if "update" in key:
            return "Tanggal Terakhir Diupdate"
        return "Tgl PKB"
    if "foto" in key or "gambar" in key or "dokumentasi" in key:
        return "Foto PKB"
    if "keterangan" in key or "catatan" in key or "keluhan" in key:
        return "Keterangan Lanjutan"
    return None


def normalize_columns(df):
    rename_map = {}
    used_targets = set()
    for col in df.columns:
        raw_low = str(col).strip().lower()
        if "%" in raw_low and ("progress" in raw_low or "persen" in raw_low):
            continue
        key = clean_header_key(col)
        target = _fuzzy_map_column(key)
        if target and target not in used_targets:
            rename_map[col] = target
            used_targets.add(target)
    return df.rename(columns=rename_map) if rename_map else df


def _is_table_list(val):
    if not isinstance(val, list) or len(val) == 0:
        return False
    return isinstance(val[0], (list, dict))


def parse_raw_payload_to_df(data, preferred_tab="DATABASE"):
    if not data:
        return pd.DataFrame(), "Respons JSON kosong."

    if isinstance(data, dict):
        if data.get("status") == "error" or (
            "error" in data and not any(_is_table_list(v) for v in data.values())
        ):
            return pd.DataFrame(), f"Error dari Apps Script: {data.get('error', data)}"

        extracted_list = None
        priority_keys = [
            preferred_tab,
            preferred_tab.upper(),
            preferred_tab.lower(),
            "DATABASE",
            "Data_WIP",
            "data",
            "values",
            "records",
            "rows",
            "result",
            "items",
        ]
        for key in priority_keys:
            if key in data and _is_table_list(data[key]):
                extracted_list = data[key]
                break

        if extracted_list is None:
            table_candidates = [v for v in data.values() if _is_table_list(v)]
            if table_candidates:
                extracted_list = max(table_candidates, key=len)

        if extracted_list is None:
            return pd.DataFrame(), "Tidak ditemukan array data tabel di dalam JSON."
        data = extracted_list

    if not isinstance(data, list) or len(data) == 0:
        return pd.DataFrame(), "Data array kosong di Google Sheets."

    if isinstance(data[0], list):
        header_idx = 0
        best_score = -1
        for i in range(min(20, len(data))):
            row_keys = [clean_header_key(cell) for cell in data[i]]
            score = sum(1 for k in row_keys if _fuzzy_map_column(k) is not None)
            if score > best_score:
                best_score = score
                header_idx = i

        raw_headers = data[header_idx]
        seen = {}
        clean_headers = []
        for idx, h in enumerate(raw_headers):
            name = str(h).strip() if str(h).strip() else f"Kolom_{idx + 1}"
            if name in seen:
                seen[name] += 1
                name = f"{name}_{seen[name]}"
            else:
                seen[name] = 1
            clean_headers.append(name)

        rows = data[header_idx + 1 :]
        if not rows:
            return (
                pd.DataFrame(columns=clean_headers),
                f"Header ditemukan di baris {header_idx + 1}, namun belum ada baris data di bawahnya.",
            )
        padded_rows = [
            r[: len(clean_headers)] + [""] * max(0, len(clean_headers) - len(r))
            for r in rows
        ]
        return pd.DataFrame(padded_rows, columns=clean_headers), f"OK (Header baris {header_idx + 1})"

    if isinstance(data[0], dict):
        return pd.DataFrame(data), "OK (Format Object List)"

    return pd.DataFrame(), f"Format data tidak dikenali: {type(data[0])}"


def _parse_tgl_pkb(tgl_series):
    tgl_clean = tgl_series.astype(str).str.replace(".", "/", regex=False).replace("-", pd.NA)
    parsed_tgl = pd.to_datetime(tgl_clean, dayfirst=True, errors="coerce")
    if pd.api.types.is_datetime64_any_dtype(parsed_tgl):
        if getattr(parsed_tgl.dt, "tz", None) is not None:
            parsed_tgl = parsed_tgl.dt.tz_localize(None)
        now = pd.Timestamp.now().normalize()
        umur = (now - parsed_tgl).dt.days.fillna(0).astype(int)
        formatted = parsed_tgl.dt.strftime("%Y-%m-%d").fillna(tgl_series)
        return umur, formatted
    return pd.Series(0, index=tgl_series.index, dtype=int), tgl_series


def prepare_dashboard_df(source_df, include_preview=False):
    """Menyusun kolom tabel dashboard tanpa kolom kendaraan tamu dan dengan urutan rapi."""
    df_out = source_df.copy()
    df_out = df_out.drop(columns=GUEST_ONLY_COLUMNS, errors="ignore")

    if include_preview and not df_out.empty and "Foto PKB" in df_out.columns:
        def _first_thumb(val):
            urls = extract_photo_urls(val)
            return format_cloud_image_url(urls[0]) if urls else None

        df_out["Preview Foto"] = df_out["Foto PKB"].apply(_first_thumb)

    ordered_cols = [c for c in DASHBOARD_COLUMNS_ORDER if c in df_out.columns]
    extra_cols = [c for c in df_out.columns if c not in ordered_cols]
    return df_out[ordered_cols + extra_cols]


# ==========================================
# 5. INTEGRASI GOOGLE SHEETS & APPS SCRIPT
# ==========================================
def post_to_apps_script(payload, timeout=30):
    base_url = get_apps_script_url()
    if not base_url or "/exec" not in base_url:
        return False, "URL Apps Script tidak valid (harus berakhiran /exec).", None

    sheet_tab = str(st.session_state.get("selected_sheet_tab", "DATABASE")).strip() or "DATABASE"
    payload_kirim = dict(payload)
    payload_kirim.setdefault("sheetName", sheet_tab)
    payload_kirim.setdefault("sheet", sheet_tab)
    payload_kirim.setdefault("spreadsheetId", SPREADSHEET_ID)

    for array_key in ("photos", "files", "images", "values", "rows"):
        if payload_kirim.get(array_key) is None:
            payload_kirim[array_key] = []

    query_params = {
        "action": str(payload_kirim.get("action", "")),
        "sheet": sheet_tab,
        "sheetName": sheet_tab,
        "spreadsheetId": SPREADSHEET_ID,
    }
    target_url = f"{base_url}?{urllib.parse.urlencode(query_params)}"

    try:
        res = requests.post(
            target_url,
            data=json.dumps(payload_kirim, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "text/plain;charset=utf-8"},
            timeout=timeout,
            allow_redirects=True,
        )
    except requests.exceptions.RequestException as e:
        return False, f"Error koneksi jaringan: {e}", None

    if "<!DOCTYPE html>" in res.text or "<html" in res.text.lower():
        detail = extract_html_error_detail(res.text)
        if "TypeError" in detail or "line " in detail:
            return (
                False,
                f"Kode.gs di Google Apps Script perlu diperbarui & di-deploy sebagai New Version ({detail})",
                None,
            )
        return False, f"Akses POST Google Sheets ditolak: {detail}", None

    try:
        res_json = res.json()
    except ValueError:
        return False, f"Respons Apps Script bukan JSON valid: {res.text[:200]}", None

    if res.status_code == 200 and (
        res_json.get("success") is True or res_json.get("status") == "success"
    ):
        return True, "OK", res_json
    err_msg = res_json.get("error") or res_json.get("message") or str(res_json)
    return False, err_msg, res_json


def fetch_sheet_csv_fallback(sheet_tab="DATABASE"):
    try:
        sheet_encoded = urllib.parse.quote(str(sheet_tab or "DATABASE"))
        csv_url = (
            f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/"
            f"gviz/tq?tqx=out:csv&sheet={sheet_encoded}"
        )
        res = requests.get(csv_url, timeout=15)
        if res.status_code == 200 and res.text.strip() and "<!DOCTYPE html>" not in res.text:
            df_csv = pd.read_csv(io.StringIO(res.text), dtype=str).fillna("")
            if not df_csv.empty:
                return df_csv, f"OK (Direct Google Sheets CSV - Tab {sheet_tab})"
    except Exception as e:
        return pd.DataFrame(), f"Fallback CSV gagal: {e}"
    return pd.DataFrame(), "Fallback CSV kosong."


@st.cache_data(ttl=15)
def load_data(script_url, sheet_tab="DATABASE"):
    empty_cols = list(STANDARD_COLUMNS) + ["Umur PKB (Hari)", "Progress (%)"]
    empty_df = pd.DataFrame(columns=empty_cols)
    diag = {
        "status": "Belum terhubung",
        "version": "-",
        "sheet_name": sheet_tab or "DATABASE",
        "all_sheets": ["DATABASE", "SELESAI", "UNIT TAMU"],
        "raw_cols": [],
        "raw_count": 0,
        "raw_kat_sample": [],
        "raw_preview": "",
    }
    try:
        params = {
            "action": "get_data",
            "spreadsheetId": SPREADSHEET_ID,
            "sheet": sheet_tab or "DATABASE",
        }
        res = requests.get(
            f"{script_url}?{urllib.parse.urlencode(params)}",
            timeout=15,
            allow_redirects=True,
        )
        diag["raw_preview"] = res.text[:500]

        df_raw = pd.DataFrame()
        parse_msg = "Respons kosong."

        if res.status_code == 200 and "<!DOCTYPE html>" not in res.text and "<html" not in res.text.lower():
            try:
                raw_json = res.json()
                if isinstance(raw_json, dict):
                    diag["version"] = raw_json.get("version", "-")
                    diag["sheet_name"] = raw_json.get("sheetName", sheet_tab or "DATABASE")
                    if isinstance(raw_json.get("allSheets"), list) and raw_json["allSheets"]:
                        diag["all_sheets"] = raw_json["allSheets"]
                df_raw, parse_msg = parse_raw_payload_to_df(raw_json, preferred_tab=sheet_tab or "DATABASE")
            except ValueError:
                parse_msg = f"Bukan JSON: {res.text[:120]}"
        elif "<!DOCTYPE html>" in res.text or "<html" in res.text.lower():
            parse_msg = f"Akses Apps Script Ditolak ({extract_html_error_detail(res.text)})"
        else:
            parse_msg = f"HTTP Error {res.status_code}"

        if df_raw.empty:
            df_fb, fb_msg = fetch_sheet_csv_fallback(sheet_tab or "DATABASE")
            if not df_fb.empty:
                df_raw = df_fb
                parse_msg = f"{fb_msg} [Apps Script: {parse_msg}]"

        diag["status"] = parse_msg
        diag["raw_cols"] = list(df_raw.columns) if not df_raw.empty else []
        diag["raw_count"] = len(df_raw)

        if df_raw.empty:
            return empty_df, diag

        df = normalize_columns(df_raw.copy())
        for col in STANDARD_COLUMNS:
            if col not in df.columns:
                df[col] = "-"

        legacy_action_cols = ["Aksi WA Part 1", "Aksi WA Part 2", "Aksi Email Part", "Aksi WA Part"]
        df = df.drop(columns=legacy_action_cols, errors="ignore")

        for col in df.columns:
            df[col] = df[col].apply(lambda v: clean_cell_value(v, fallback="-"))

        diag["raw_kat_sample"] = df["Kategori"].unique().tolist()[:10]

        df["No Polisi"] = df["No Polisi"].str.upper()
        df["Nama SA"] = df["Nama SA"].str.upper()

        check_cols = ["No PKB", "No Polisi", "Nama Customer", "Tipe Kendaraan", "Nama SA"]
        mask_has_data = df[check_cols].apply(lambda r: any(val != "-" for val in r), axis=1)
        if mask_has_data.any():
            df = df[mask_has_data].reset_index(drop=True)
        else:
            mask_any = df.apply(lambda r: any(val != "-" for val in r), axis=1)
            df = df[mask_any].reset_index(drop=True)

        if df.empty:
            diag["status"] = "Semua baris kosong setelah pembersihan."
            return empty_df, diag

        df["Kategori"] = df.apply(normalize_kategori, axis=1)

        def make_identifier(row):
            pkb = str(row.get("No PKB", "-")).strip().upper()
            nopol = str(row.get("No Polisi", "-")).strip().upper()
            if pkb not in ["", "-", "BELUM ADA", "0"]:
                return f"PKB_{pkb}"
            if nopol not in ["", "-"]:
                return f"NOPOL_{nopol}"
            return f"ROW_{row.name}"

        df["Identifier"] = df.apply(make_identifier, axis=1)
        df = (
            df.drop_duplicates(subset=["Identifier"], keep="last")
            .drop(columns=["Identifier"])
            .reset_index(drop=True)
        )

        extra_cols = [c for c in df.columns if c not in STANDARD_COLUMNS]
        df = df[STANDARD_COLUMNS + extra_cols]

        df["Umur PKB (Hari)"], df["Tgl PKB"] = _parse_tgl_pkb(df["Tgl PKB"])

        # Selalu hitung ulang Progress (%) dari Kategori + Status Pekerjaan agar selalu sinkron
        df["Progress (%)"] = df.apply(
            lambda r: hitung_progress(r["Kategori"], r["Status Pekerjaan"]),
            axis=1,
        ).astype(int)

        cols = list(df.columns)
        cols.remove("Umur PKB (Hari)")
        cols.insert(cols.index("Tgl PKB") + 1, "Umur PKB (Hari)")
        cols.remove("Progress (%)")
        cols.insert(cols.index("Status Pekerjaan") + 1, "Progress (%)")
        df = df[cols]

        return df, diag
    except Exception as e:
        diag["status"] = f"Exception: {e}"
        st.error(f"Kesalahan saat memuat data Cloud: {e}")
        return empty_df, diag


def add_row_to_sheet(row_dict):
    clean_row = {
        col: (str(row_dict.get(col)).strip() if row_dict.get(col) not in [None, ""] else "-")
        for col in STANDARD_COLUMNS
    }
    sukses, msg, _ = post_to_apps_script(
        {
            "action": "add_row",
            "row": clean_row,
            "values": [clean_row[col] for col in STANDARD_COLUMNS],
        },
        timeout=25,
    )
    if sukses:
        load_data.clear()
        return True, "OK"
    return False, msg


def update_row_in_sheet(nopol, updates, no_pkb="-"):
    clean_updates = {
        str(k): (str(v).strip() if v not in [None, ""] else "-")
        for k, v in (updates or {}).items()
    }
    payload = {
        "action": "update_row",
        "nopol": str(nopol or "-").strip().upper(),
        "no_pkb": str(no_pkb or "-").strip().upper(),
        "updates": clean_updates,
    }
    sukses, msg, _ = post_to_apps_script(payload, timeout=25)
    if sukses:
        load_data.clear()
        return True, "OK"
    return False, msg


# ==========================================
# 6. INTEGRASI CLOUDINARY & WHATSAPP (GREEN API)
# ==========================================
def compress_image(img_file, max_dim=1280, max_kb=500, custom_stem=None):
    raw_bytes = img_file.getvalue()
    base_stem = custom_stem or sanitize_filename_part(img_file.name.rsplit(".", 1)[0], "FOTO_WIP")
    if not PIL_AVAILABLE:
        orig_ext = img_file.name.rsplit(".", 1)[-1].lower() if "." in img_file.name else "jpg"
        return raw_bytes, f"{base_stem}.{orig_ext}", img_file.type or "image/jpeg"
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        if img.mode in ("RGBA", "P", "LA"):
            img = img.convert("RGB")
        resample = getattr(Image, "Resampling", Image).LANCZOS
        if max(img.size) > max_dim:
            img.thumbnail((max_dim, max_dim), resample)
        buf = io.BytesIO()
        q = 82
        img.save(buf, format="JPEG", quality=q, optimize=True)
        while buf.tell() > max_kb * 1024 and q > 35:
            q -= 10
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=q, optimize=True)
        buf.seek(0)
        new_name = f"{base_stem}.jpg"
        return buf.getvalue(), new_name, "image/jpeg"
    except Exception:
        orig_ext = img_file.name.rsplit(".", 1)[-1].lower() if "." in img_file.name else "jpg"
        return raw_bytes, f"{base_stem}.{orig_ext}", img_file.type or "image/jpeg"


def upload_bytes_to_cloudinary(img_bytes, img_name, img_type="image/jpeg", public_id=None):
    cfg = get_cloudinary_config()
    cloud_name = cfg["cloud_name"]
    upload_preset = cfg["upload_preset"]
    api_key = cfg["api_key"]
    api_secret = cfg["api_secret"]
    folder = cfg["folder"]

    if not cloud_name:
        return (
            None,
            "Cloud Name Cloudinary belum diisi. Atur pada menu Diagnostik & Pengaturan Cloud di halaman SEMUA WIP.",
        )

    upload_url = f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload"
    form_data = {}
    if folder:
        form_data["folder"] = folder
    if public_id:
        form_data["public_id"] = public_id

    if api_key and api_secret:
        timestamp = str(int(time.time()))
        form_data["timestamp"] = timestamp
        if upload_preset:
            form_data["upload_preset"] = upload_preset

        sign_params = "&".join(f"{k}={form_data[k]}" for k in sorted(form_data.keys()))
        signature = hashlib.sha1(f"{sign_params}{api_secret}".encode("utf-8")).hexdigest()

        form_data["api_key"] = api_key
        form_data["signature"] = signature
    elif upload_preset:
        form_data["upload_preset"] = upload_preset
    else:
        return (
            None,
            "Isi Upload Preset untuk mode Unsigned atau isi API Key dan API Secret Cloudinary di menu Diagnostik.",
        )

    try:
        res = requests.post(
            upload_url,
            data=form_data,
            files={"file": (img_name, img_bytes, img_type)},
            timeout=45,
        )
        res_json = res.json()
        if res.status_code == 200 and res_json.get("secure_url"):
            return res_json["secure_url"], "OK"

        # Fallback jika mode unsigned preset tidak mengizinkan custom public_id
        if public_id and not (api_key and api_secret) and upload_preset:
            fallback_data = {"upload_preset": upload_preset}
            if folder:
                fallback_data["folder"] = folder
            res_fb = requests.post(
                upload_url,
                data=fallback_data,
                files={"file": (img_name, img_bytes, img_type)},
                timeout=45,
            )
            res_fb_json = res_fb.json()
            if res_fb.status_code == 200 and res_fb_json.get("secure_url"):
                return res_fb_json["secure_url"], "OK"

        err_detail = res_json.get("error", {}).get("message", res.text[:200])
        return None, f"Cloudinary menolak unggahan: {err_detail}"
    except Exception as e:
        return None, f"Kesalahan koneksi Cloudinary: {e}"


def upload_foto_cloud(img_file, nopol="", status="", urutan=None):
    display_stem = build_photo_filename_stem(nopol, status, urutan=urutan, with_timestamp=False)
    cloud_public_id = build_photo_filename_stem(nopol, status, urutan=urutan, with_timestamp=True)
    img_bytes, img_name, img_type = compress_image(img_file, custom_stem=display_stem)
    secure_url, msg = upload_bytes_to_cloudinary(
        img_bytes,
        img_name,
        img_type,
        public_id=cloud_public_id,
    )
    if secure_url:
        return secure_url
    st.error(f"Upload Cloudinary Gagal: {msg}")
    return None


def resolve_sa_wa(nama_sa, kategori):
    sa_clean = str(nama_sa).strip().upper()
    if sa_clean and sa_clean != "-":
        if sa_clean in WA_SA_MAP:
            return [WA_SA_MAP[sa_clean]]
        for kode_sa, no_wa in WA_SA_MAP.items():
            prefix = re.sub(r"\d+", "", kode_sa)
            if kode_sa in sa_clean or sa_clean in kode_sa or (prefix and prefix in sa_clean):
                return [no_wa]

    if kategori == "Body Repair":
        return list(WA_SA_BR_FALLBACK)
    return list(WA_SA_GR_FALLBACK)


def build_wa_message(
    nopol,
    status,
    catatan,
    kategori,
    nama_sa,
    spk="-",
    status_or="-",
    dok="-",
    no_pkb="-",
    no_telp="-",
    jenis_tamu="-",
    nama_asuransi="-",
):
    progress_pct = hitung_progress(kategori, status)
    pesan = (
        f"*UPDATE PROGRESS KENDARAAN*\n\n"
        f"No PKB: {no_pkb}\n"
        f"No Polisi: {nopol}\n"
        f"SA: {nama_sa}\n"
        f"Kategori: {kategori}\n"
        f"Status: *{status}* ({progress_pct}%)\n"
        f"Catatan: {catatan}"
    )
    if jenis_tamu != "-" or no_telp != "-":
        pesan += f"\nJenis Tamu: {jenis_tamu}\nNo Telp Customer: {no_telp}"
    if any(str(v).strip() not in ["", "-"] for v in (nama_asuransi, spk, status_or, dok)):
        pesan += (
            f"\n\n*Data Asuransi:*\n"
            f"Nama Asuransi: {nama_asuransi}\n"
            f"SPK: {spk}\n"
            f"Bayar OR: {status_or}\n"
            f"Dokumen: {dok}"
        )
    return pesan


def send_auto_wa(
    nopol,
    status,
    catatan,
    kategori,
    nama_sa,
    foto_urls,
    spk="-",
    status_or="-",
    dok="-",
    no_pkb="-",
    no_telp="-",
    jenis_tamu="-",
    nama_asuransi="-",
):
    target_wa = resolve_sa_wa(nama_sa, kategori)
    if clean_status_key(status) == "menunggu part":
        target_wa.extend(WA_ADMIN_PART)

    target_wa = list(dict.fromkeys([num.strip() for num in target_wa if str(num).strip()]))
    wa_errors = []

    if not target_wa:
        wa_errors.append(f"Tidak ada nomor WA tujuan untuk SA '{nama_sa}'.")
        return wa_errors

    pesan = build_wa_message(
        nopol=nopol,
        status=status,
        catatan=catatan,
        kategori=kategori,
        nama_sa=nama_sa,
        spk=spk,
        status_or=status_or,
        dok=dok,
        no_pkb=no_pkb,
        no_telp=no_telp,
        jenis_tamu=jenis_tamu,
        nama_asuransi=nama_asuransi,
    )

    headers = {"Content-Type": "application/json"}
    base_url = f"{GREEN_API_HOST.rstrip('/')}/waInstance{GREEN_API_ID_INSTANCE}"
    url_text = f"{base_url}/sendMessage/{GREEN_API_TOKEN}"
    url_file = f"{base_url}/sendFileByUrl/{GREEN_API_TOKEN}"

    valid_urls = [u.strip() for u in (foto_urls or []) if str(u).strip().startswith("http")]

    try:
        for clean_num in target_wa:
            chat_id = f"{clean_num}@c.us"
            if valid_urls:
                for i, url in enumerate(valid_urls):
                    cap = pesan if i == 0 else f"Foto Progress ({i + 1}) - {nopol} [{status}]"
                    wa_file_stem = build_photo_filename_stem(nopol, status, urutan=i + 1)
                    body_file = {
                        "chatId": chat_id,
                        "urlFile": url,
                        "fileName": f"{wa_file_stem}.jpg",
                        "caption": cap,
                    }
                    r = requests.post(url_file, headers=headers, json=body_file, timeout=15)
                    if str(r.status_code) != "200":
                        wa_errors.append(f"Gagal kirim foto ke {clean_num}: HTTP {r.status_code}")
            else:
                body_txt = {"chatId": chat_id, "message": pesan}
                r = requests.post(url_text, headers=headers, json=body_txt, timeout=10)
                if str(r.status_code) != "200":
                    wa_errors.append(f"Gagal kirim pesan ke {clean_num}: HTTP {r.status_code}")
    except Exception as e:
        wa_errors.append(f"Error Green API: {e}")

    return wa_errors


def style_umur_pkb(val):
    try:
        if int(val) > 60:
            return "color: #ff4b4b; font-weight: bold;"
    except Exception:
        pass
    return ""


def get_col_configs(target_df):
    cfg = {}
    if "Preview Foto" in target_df.columns:
        cfg["Preview Foto"] = st.column_config.ImageColumn(
            "Preview Foto", help="Thumbnail foto progress utama"
        )
    if "Foto PKB" in target_df.columns:
        cfg["Foto PKB"] = st.column_config.TextColumn("Link Foto Progress")
    if "Progress (%)" in target_df.columns:
        cfg["Progress (%)"] = st.column_config.ProgressColumn(
            "Progress", format="%d%%", min_value=0, max_value=100
        )
    if "Nama Asuransi" in target_df.columns:
        cfg["Nama Asuransi"] = st.column_config.TextColumn("Nama Asuransi")
    if "Status SPK Asuransi" in target_df.columns:
        cfg["Status SPK Asuransi"] = st.column_config.TextColumn("Status SPK Asuransi")
    if "Status Pembayaran OR" in target_df.columns:
        cfg["Status Pembayaran OR"] = st.column_config.TextColumn("Status Pembayaran OR")
    if "Kelengkapan Dokumen Asuransi" in target_df.columns:
        cfg["Kelengkapan Dokumen Asuransi"] = st.column_config.TextColumn(
            "Kelengkapan Dokumen Asuransi"
        )
    return cfg


def render_vehicle_photo_gallery(row, row_idx):
    nopol = str(row.get("No Polisi", "-")).strip()
    no_pkb = str(row.get("No PKB", "-")).strip()
    customer = str(row.get("Nama Customer", "-")).strip()
    kategori = str(row.get("Kategori", "-")).strip()
    status = str(row.get("Status Pekerjaan", "-")).strip()
    nama_sa = str(row.get("Nama SA", "-")).strip()
    last_upd = str(row.get("Tanggal Terakhir Diupdate", "-")).strip()
    urls = extract_photo_urls(row.get("Foto PKB", "-"))

    if not urls:
        st.info(f"Unit **{nopol}** ({customer}) belum memiliki foto progress.")
        return

    zip_stem = build_photo_filename_stem(nopol, status)

    h_col1, h_col2 = st.columns([3, 1])
    with h_col1:
        st.markdown(
            f"**{nopol}** — {customer} | PKB: `{no_pkb}` | **{kategori}** ({status}) | "
            f"SA: `{nama_sa}` | Update: `{last_upd}`"
        )
    with h_col2:
        if len(urls) > 1:
            zip_bytes = build_photos_zip(urls, nopol, status)
            if zip_bytes:
                st.download_button(
                    label=f"📦 Download Semua ({len(urls)} Foto ZIP)",
                    data=zip_bytes,
                    file_name=f"{zip_stem}.zip",
                    mime="application/zip",
                    key=f"dl_zip_wip_{row_idx}",
                    use_container_width=True,
                )

    cols = st.columns(min(len(urls), 4))
    for i, raw_url in enumerate(urls):
        preview_url = format_cloud_image_url(raw_url)
        direct_dl_url = get_direct_download_url(raw_url)
        photo_stem = build_photo_filename_stem(nopol, status, urutan=i + 1)
        with cols[i % 4]:
            st.image(
                preview_url,
                caption=f"{photo_stem}.jpg",
                use_container_width=True,
            )
            img_bytes, ext, mime = fetch_image_bytes(raw_url)
            if img_bytes:
                st.download_button(
                    label=f"⬇️ Download ({photo_stem}.{ext})",
                    data=img_bytes,
                    file_name=f"{photo_stem}.{ext}",
                    mime=mime,
                    key=f"dl_foto_wip_{row_idx}_{i}",
                    use_container_width=True,
                )
            st.markdown(f"[🔗 Buka / Unduh Ukuran Penuh ({i + 1})]({direct_dl_url})")


# ==========================================
# 7. SISTEM LOGIN & AUTO LOGOUT
# ==========================================
if st.session_state["logged_in"]:
    if time.time() - st.session_state["last_activity"] > 1800:
        st.session_state["logged_in"] = False
        st.warning("Sesi berakhir. Silakan login kembali.")
        time.sleep(2)
        st.rerun()


def render_login():
    st.markdown("<br><br>", unsafe_allow_html=True)
    header_html = (
        f"<h1 class='title-glowing'>"
        f"<img src='{DAIHATSU_LOGO_PNG}' style='height:40px;margin-right:15px;'>"
        f"PKB WIP DSO KARAWACI</h1>"
    )
    st.markdown(header_html, unsafe_allow_html=True)
    with st.form("login_form"):
        st.markdown("<h3 style='text-align:center;'>Login Dashboard</h3>", unsafe_allow_html=True)
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("LOGIN", use_container_width=True):
            if username == "dsokarawaci" and password == "adminkarawaci":
                st.session_state["logged_in"] = True
                st.session_state["last_activity"] = time.time()
                st.rerun()
            else:
                st.error("Username atau Password Salah!")


if not st.session_state["logged_in"]:
    render_login()
    st.stop()


# ==========================================
# 8. SIDEBAR MENU NAVIGASI HALAMAN TERSENDIRI
# ==========================================
active_page = st.session_state.get("active_page", "semua_wip")

with st.sidebar:
    logo_html = (
        f"<div style='text-align:center;'>"
        f"<img src='{DAIHATSU_LOGO_PNG}' style='width:110px;'></div>"
    )
    st.markdown(logo_html, unsafe_allow_html=True)
    st.markdown(
        "<h3 style='text-align:center;color:#2e7d32;margin-bottom:8px;'>Astra Daihatsu<br>Karawaci</h3>",
        unsafe_allow_html=True,
    )
    st.caption("Pilih Halaman Menu:")

    for p in PAGES:
        is_current = p["id"] == active_page
        if st.button(
            p["label"],
            key=f"side_nav_{p['id']}",
            use_container_width=True,
            type="primary" if is_current else "secondary",
        ):
            if not is_current:
                navigate_to(p["id"])

    st.markdown("---")
    if st.button("🔄 REFRESH DATA DARI CLOUD", use_container_width=True):
        load_data.clear()
        fetch_image_bytes.clear()
        st.rerun()
    if st.button("LOGOUT", use_container_width=True):
        st.session_state["logged_in"] = False
        st.rerun()


# ==========================================
# 9. MEMUAT DATA CLOUD & HEADER HALAMAN AKTIF
# ==========================================
df, diag_info = load_data(
    get_apps_script_url(),
    st.session_state.get("selected_sheet_tab", "DATABASE"),
)
st.session_state["df_data"] = df

if not df.empty:
    is_done = df["Status Pekerjaan"].apply(is_status_done)
    df_wip = df[~is_done].copy()
    df_selesai = df[is_done].copy()
else:
    df_wip = df.copy()
    df_selesai = pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)", "Progress (%)"])

current_page_meta = PAGE_MAP.get(active_page, PAGES[0])

top_col1, top_col2 = st.columns([3, 1])
with top_col1:
    dash_title = (
        f"<h3 style='display:flex;align-items:center;color:#1b5e20;margin-bottom:4px;'>"
        f"<img src='{DAIHATSU_LOGO_PNG}' style='height:30px;margin-right:12px;'>"
        f"PKB WIP DSO KARAWACI — {current_page_meta['label']}</h3>"
    )
    st.markdown(dash_title, unsafe_allow_html=True)
with top_col2:
    if active_page != "semua_wip":
        if st.button("⬅️ Kembali ke Semua WIP", use_container_width=True):
            navigate_to("semua_wip")

# Menu navigasi cepat (memudahkan pindah halaman dari layar mobile maupun desktop)
with st.expander("🧭 Navigasi Halaman Menu", expanded=False):
    nav_cols = st.columns(4)
    for idx_p, p in enumerate(PAGES):
        with nav_cols[idx_p % 4]:
            is_cur = p["id"] == active_page
            if st.button(
                p["label"],
                key=f"top_nav_{p['id']}",
                use_container_width=True,
                type="primary" if is_cur else "secondary",
            ):
                if not is_cur:
                    navigate_to(p["id"])

st.markdown(
    f"<div class='page-banner'>"
    f"<h3>{current_page_meta['title']}</h3>"
    f"<p>{current_page_meta['subtitle']}</p>"
    f"</div>",
    unsafe_allow_html=True,
)

if "notif_sukses" in st.session_state:
    st.success(st.session_state["notif_sukses"])
    del st.session_state["notif_sukses"]

if "wa_errors" in st.session_state:
    st.warning(
        "Database tersimpan, namun notifikasi WhatsApp terkendala:\n"
        + "\n".join(st.session_state["wa_errors"])
    )
    del st.session_state["wa_errors"]


# ==========================================
# 10. FORM LOGIKA UPDATE PROGRESS KENDARAAN
# ==========================================
def execute_form_logic(selected_nopol):
    if not selected_nopol:
        return
    if df.empty:
        st.error("Database kosong atau belum terhubung ke Google Sheets.")
        return

    match_wip = df_wip[df_wip["No Polisi"] == selected_nopol] if not df_wip.empty else pd.DataFrame()
    match_all = df[df["No Polisi"] == selected_nopol]

    if not match_wip.empty:
        target_idx = match_wip.index[-1]
    elif not match_all.empty:
        target_idx = match_all.index[-1]
    else:
        st.error(f"Kendaraan dengan No Polisi '{selected_nopol}' tidak ditemukan di Database.")
        return

    row = df.loc[target_idx]
    kat_asli = row.get("Kategori", "General Repair")
    nama_sa = str(row.get("Nama SA", "-"))
    no_pkb = str(row.get("No PKB", "-"))
    curr_status = clean_cell_value(row.get("Status Pekerjaan", "-"), fallback="-")
    curr_prog = hitung_progress(kat_asli, curr_status)
    curr_nama_asuransi = clean_cell_value(row.get("Nama Asuransi", "-"), fallback="-")
    curr_spk = clean_cell_value(row.get("Status SPK Asuransi", "-"), fallback="-")
    curr_or = clean_cell_value(row.get("Status Pembayaran OR", "-"), fallback="-")
    curr_dok = clean_cell_value(row.get("Kelengkapan Dokumen Asuransi", "-"), fallback="-")
    target_wa_preview = ", ".join(resolve_sa_wa(nama_sa, kat_asli))

    widget_ns = f"{sanitize_filename_part(selected_nopol)}_{target_idx}"

    st.success(
        f"**{row.get('Nama Customer', '-')}** | {selected_nopol} | No PKB: **{no_pkb}** | "
        f"Kategori: **{kat_asli}** | SA: **{nama_sa}** (WA Otomatis: `{target_wa_preview}`) | "
        f"{row.get('Tipe Kendaraan', '-')} | Progress Saat Ini: **{curr_prog}%**"
    )

    if kat_asli == "Body Repair":
        st.warning(
            "⚠️ Pekerjaan **Body Repair** wajib melampirkan foto progress terbaru setiap kali melakukan update."
        )

    # Kontrol interaktif diletakkan di luar st.form agar perubahan status langsung menyinkronkan
    # persentase progress dan centang "Pelanggan Asuransi" langsung membuka seluruh menu asuransi.
    with st.container(border=True):
        st.markdown("##### 1. Progress Pekerjaan")
        base_opsi_status = (
            list(STATUS_PROGRESS_BR.keys())
            if kat_asli == "Body Repair"
            else list(STATUS_PROGRESS_GR.keys())
        )
        opsi_status, status_idx = build_status_options(base_opsi_status, curr_status, kat_asli)
        new_status = st.selectbox(
            "Progress Pekerjaan:",
            opsi_status,
            index=status_idx,
            format_func=lambda s: f"{s} ({hitung_progress(kat_asli, s)}%)",
            key=f"sel_status_{widget_ns}",
        )
        prog_baru = hitung_progress(kat_asli, new_status)
        st.progress(
            prog_baru / 100.0,
            text=f"Persentase Progress: {prog_baru}% (Status di Sheet sebelumnya: {curr_status} — {curr_prog}%)",
        )

        st.markdown("---")
        judul_asuransi = (
            "##### 2. Data Asuransi & Administrasi (Body Repair)"
            if kat_asli == "Body Repair"
            else "##### 2. Data Asuransi (Opsional)"
        )
        st.markdown(judul_asuransi)

        has_existing_asuransi = any(
            v != "-" for v in (curr_nama_asuransi, curr_spk, curr_or, curr_dok)
        )
        is_asuransi = st.checkbox(
            "Pelanggan Asuransi",
            value=has_existing_asuransi,
            key=f"chk_asuransi_{widget_ns}",
            help="Centang untuk membuka menu Nama Asuransi, Status SPK Asuransi, Status Pembayaran OR, dan Kelengkapan Dokumen Asuransi.",
        )

        if is_asuransi:
            existing_asuransi_list = []
            if not df.empty and "Nama Asuransi" in df.columns:
                existing_asuransi_list = sorted(
                    {
                        clean_cell_value(v, fallback="-")
                        for v in df["Nama Asuransi"].dropna().tolist()
                        if clean_cell_value(v, fallback="-") != "-"
                    }
                )
            base_asr_opts = ["-"]
            seen_asr_low = {"-"}
            for candidate in existing_asuransi_list + DEFAULT_ASURANSI_OPTIONS:
                c_low = candidate.strip().lower()
                if c_low not in seen_asr_low:
                    base_asr_opts.append(candidate)
                    seen_asr_low.add(c_low)

            asr_opts, asr_idx = build_options_and_index(
                base_asr_opts,
                curr_nama_asuransi,
                insert_before="LAINNYA (Ketik Manual)",
            )
            picked_asuransi = st.selectbox(
                "Nama Asuransi:",
                asr_opts,
                index=asr_idx,
                key=f"sel_asr_{widget_ns}",
            )
            manual_asuransi = ""
            if picked_asuransi == "LAINNYA (Ketik Manual)":
                manual_asuransi = st.text_input(
                    "Ketik Nama Asuransi Manual:",
                    value="",
                    placeholder="contoh: Asuransi Jasindo",
                    key=f"man_asr_{widget_ns}",
                ).strip()
                new_nama_asuransi = manual_asuransi if manual_asuransi else "-"
            else:
                new_nama_asuransi = picked_asuransi

            c1, c2, c3 = st.columns(3)
            with c1:
                spk_opts, spk_idx = build_options_and_index(OPSI_SPK_ASURANSI, curr_spk)
                new_spk = st.selectbox(
                    "Status SPK Asuransi:",
                    spk_opts,
                    index=spk_idx,
                    key=f"sel_spk_{widget_ns}",
                )
            with c2:
                or_opts, or_idx = build_options_and_index(OPSI_PEMBAYARAN_OR, curr_or)
                new_or = st.selectbox(
                    "Status Pembayaran OR:",
                    or_opts,
                    index=or_idx,
                    key=f"sel_or_{widget_ns}",
                )
            with c3:
                dok_opts, dok_idx = build_options_and_index(OPSI_DOKUMEN_ASURANSI, curr_dok)
                new_dok = st.selectbox(
                    "Kelengkapan Dokumen Asuransi:",
                    dok_opts,
                    index=dok_idx,
                    key=f"sel_dok_{widget_ns}",
                )
        else:
            picked_asuransi = "-"
            manual_asuransi = ""
            new_nama_asuransi, new_spk, new_or, new_dok = "-", "-", "-", "-"
            st.caption(
                "Centang **Pelanggan Asuransi** di atas untuk menampilkan pilihan "
                "Nama Asuransi, Status SPK Asuransi, Status Pembayaran OR, dan Kelengkapan Dokumen Asuransi."
            )

    with st.form(f"form_update_{widget_ns}", clear_on_submit=False):
        st.markdown("##### 3. Catatan Tambahan & Foto Progress")
        ringkasan_asuransi = (
            f"Asuransi: <b>{new_nama_asuransi}</b> | SPK: <b>{new_spk}</b> | "
            f"Pembayaran OR: <b>{new_or}</b> | Dokumen: <b>{new_dok}</b>"
            if is_asuransi
            else "Non-Asuransi (Pribadi / Umum)"
        )
        st.markdown(
            f"<div class='summary-preview-box'>"
            f"<b>Ringkasan yang akan disimpan:</b> Status <b>{new_status}</b> ({prog_baru}%) "
            f"&bull; {ringkasan_asuransi}"
            f"</div>",
            unsafe_allow_html=True,
        )

        new_ket = st.text_area(
            "Catatan Tambahan:",
            value=str(row.get("Keterangan Lanjutan", "-")),
            key=f"ket_{widget_ns}",
        )

        urls_lama = extract_photo_urls(row.get("Foto PKB", "-"))
        if urls_lama:
            st.caption("Foto Progress Sebelumnya:")
            cols = st.columns(min(len(urls_lama), 4))
            for i, u in enumerate(urls_lama):
                with cols[i % 4]:
                    st.image(format_cloud_image_url(u), caption=f"Foto {i + 1}")
                    st.markdown(f"[Buka Foto {i + 1}]({u})")

        label_upload = (
            "Upload Foto Progress Terbaru (WAJIB untuk Body Repair) *"
            if kat_asli == "Body Repair"
            else "Upload Foto Progress (Opsional)"
        )
        uploaded = st.file_uploader(
            label_upload,
            type=["jpg", "jpeg", "png"],
            accept_multiple_files=True,
            key=f"up_{widget_ns}",
        )

        if st.form_submit_button("💾 SIMPAN UPDATE & KIRIM WA KE SA", use_container_width=True):
            if kat_asli == "Body Repair" and not uploaded:
                st.error("❌ Pekerjaan Body Repair WAJIB mengunggah foto progress sebelum menyimpan update!")
            elif is_asuransi and picked_asuransi == "LAINNYA (Ketik Manual)" and not manual_asuransi:
                st.error("❌ Silakan ketik Nama Asuransi manual atau pilih dari daftar.")
            else:
                ok_up = True
                new_links = []
                if uploaded:
                    with st.spinner("Mengunggah foto progress ke Cloudinary..."):
                        for idx_f, f in enumerate(uploaded, start=1):
                            link = upload_foto_cloud(
                                f,
                                nopol=selected_nopol,
                                status=new_status,
                                urutan=idx_f,
                            )
                            if link:
                                new_links.append(link)
                            else:
                                ok_up = False
                                break
                if ok_up:
                    semua_foto = list(dict.fromkeys(urls_lama + new_links))
                    foto_final = ", ".join(semua_foto) if semua_foto else "-"
                    updates = {
                        "Kategori": kat_asli,
                        "Status Pekerjaan": new_status,
                        "Keterangan Lanjutan": new_ket,
                        "Nama Asuransi": new_nama_asuransi,
                        "Status SPK Asuransi": new_spk,
                        "Status Pembayaran OR": new_or,
                        "Kelengkapan Dokumen Asuransi": new_dok,
                        "Tanggal Terakhir Diupdate": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "Foto PKB": foto_final,
                    }

                    with st.spinner("Memperbarui database Google Sheets..."):
                        sukses, err_msg = update_row_in_sheet(selected_nopol, updates, no_pkb=no_pkb)

                    if sukses:
                        kirim_urls = new_links if new_links else urls_lama
                        wa_err = send_auto_wa(
                            selected_nopol,
                            new_status,
                            new_ket,
                            kat_asli,
                            nama_sa,
                            kirim_urls,
                            new_spk,
                            new_or,
                            new_dok,
                            no_pkb=no_pkb,
                            nama_asuransi=new_nama_asuransi,
                        )
                        for _k_del in (
                            f"sel_status_{widget_ns}",
                            f"chk_asuransi_{widget_ns}",
                            f"sel_asr_{widget_ns}",
                            f"man_asr_{widget_ns}",
                            f"sel_spk_{widget_ns}",
                            f"sel_or_{widget_ns}",
                            f"sel_dok_{widget_ns}",
                            f"ket_{widget_ns}",
                        ):
                            st.session_state.pop(_k_del, None)

                        if wa_err:
                            st.session_state["wa_errors"] = wa_err
                            st.session_state["notif_sukses"] = (
                                f"Database {selected_nopol} diperbarui ({prog_baru}%), namun notifikasi WA ke SA gagal."
                            )
                        else:
                            st.session_state["notif_sukses"] = (
                                f"Database {selected_nopol} otomatis diperbarui ({new_status} — {prog_baru}%) & "
                                f"progress terkirim ke WA SA ({nama_sa})!"
                            )
                        st.rerun()
                    else:
                        st.error(f"Gagal memperbarui database Google Sheets: {err_msg}")


def render_update_form(kategori_filter):
    st.markdown(f"#### Pencarian Kendaraan WIP ({kategori_filter})")
    if df_wip.empty:
        st.warning("Tidak ada data WIP aktif.")
        return
    df_kat = df_wip[df_wip["Kategori"] == kategori_filter]
    if df_kat.empty:
        st.info(f"Belum ada kendaraan aktif pada kategori {kategori_filter}.")
        return
    list_nopol = [n for n in df_kat["No Polisi"].dropna().unique().tolist() if n != "-"]
    metode = st.radio(
        "Metode:",
        ["Pilih dari List", "Ketik Manual"],
        key=f"rad_{kategori_filter}",
        horizontal=True,
    )
    if metode == "Pilih dari List":
        sel = st.selectbox("Pilih No Polisi", [""] + list_nopol, key=f"sel_nopol_{kategori_filter}")
    else:
        sel = st.text_input("Ketik No Polisi", key=f"txt_nopol_{kategori_filter}").strip().upper()
    execute_form_logic(sel)


# ==========================================
# 11. RENDER HALAMAN TERSENDIRI SESUAI MENU
# ==========================================
if active_page == "semua_wip":
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Unit WIP", f"{len(df_wip)} Unit")
    if not df_wip.empty:
        gr_count = int((df_wip["Kategori"] == "General Repair").sum())
        br_count = int((df_wip["Kategori"] == "Body Repair").sum())
    else:
        gr_count, br_count = 0, 0
    m2.metric("Antrean GR", f"{gr_count} Unit")
    m3.metric("Antrean BR", f"{br_count} Unit")
    m4.metric("Unit Selesai", f"{len(df_selesai)} Unit")

    st.markdown(
        "<hr style='border:1px solid #dcedc8;margin:12px 0 18px 0;'>",
        unsafe_allow_html=True,
    )

    if not df.empty and df_wip.empty and not df_selesai.empty:
        st.info(
            f"Semua {len(df_selesai)} unit di sheet berstatus 'Selesai'. "
            "Buka halaman **✅ RIWAYAT SELESAI** untuk melihatnya."
        )

    f1, f2, f3 = st.columns([2, 1, 1])
    with f1:
        cari = st.text_input("Cari No Polisi / Customer / No PKB / Asuransi:").strip().upper()
    with f2:
        f_kat = st.selectbox("Filter Kategori:", ["Semua", "General Repair", "Body Repair"])
    with f3:
        sa_opts = (
            ["Semua"]
            + sorted(
                [
                    s
                    for s in df_wip["Nama SA"].dropna().unique().tolist()
                    if str(s).strip() not in ["", "-"]
                ]
            )
            if not df_wip.empty
            else ["Semua"]
        )
        f_sa = st.selectbox("Filter SA:", sa_opts)

    df_disp = df_wip.copy()
    if not df_disp.empty:
        if cari:
            mask = (
                df_disp["No Polisi"].astype(str).str.upper().str.contains(cari, na=False)
                | df_disp["Nama Customer"].astype(str).str.upper().str.contains(cari, na=False)
                | df_disp["No PKB"].astype(str).str.upper().str.contains(cari, na=False)
                | df_disp["Nama Asuransi"].astype(str).str.upper().str.contains(cari, na=False)
            )
            df_disp = df_disp[mask]
        if f_kat != "Semua":
            df_disp = df_disp[df_disp["Kategori"] == f_kat]
        if f_sa != "Semua":
            df_disp = df_disp[df_disp["Nama SA"] == f_sa]

    df_table = prepare_dashboard_df(df_disp, include_preview=True)

    st.dataframe(
        df_table.style.map(
            style_umur_pkb,
            subset=["Umur PKB (Hari)"] if "Umur PKB (Hari)" in df_table.columns else [],
        ),
        use_container_width=True,
        hide_index=True,
        column_config=get_col_configs(df_table),
    )

    # ==========================================
    # GALERI PREVIEW & DOWNLOAD FOTO PROGRESS
    # ==========================================
    st.markdown("---")
    st.markdown("#### 🖼️ Preview & Download Foto Progress")

    rows_with_photos = []
    if not df_disp.empty and "Foto PKB" in df_disp.columns:
        for idx, r in df_disp.iterrows():
            urls = extract_photo_urls(r.get("Foto PKB", "-"))
            if urls:
                label = (
                    f"{r.get('No Polisi', '-')} | {r.get('Nama Customer', '-')} | "
                    f"Status: {r.get('Status Pekerjaan', '-')} ({len(urls)} Foto)"
                )
                rows_with_photos.append((label, idx, r))

    if rows_with_photos:
        p_col1, p_col2 = st.columns([3, 1])
        with p_col1:
            photo_labels = [item[0] for item in rows_with_photos]
            selected_photo_label = st.selectbox(
                f"Pilih Kendaraan Berfoto ({len(rows_with_photos)} Unit):",
                photo_labels,
                key="sel_preview_foto_wip",
            )
        with p_col2:
            st.markdown("<br>", unsafe_allow_html=True)
            tampilkan_semua_foto = st.checkbox(
                "Tampilkan Semua Unit Berfoto",
                value=False,
                key="chk_all_photos_wip",
            )

        if tampilkan_semua_foto:
            for _, idx, r in rows_with_photos:
                with st.container(border=True):
                    render_vehicle_photo_gallery(r, idx)
        else:
            for label, idx, r in rows_with_photos:
                if label == selected_photo_label:
                    with st.container(border=True):
                        render_vehicle_photo_gallery(r, idx)
                    break
    else:
        st.info("Belum ada kendaraan dengan lampiran foto pada hasil filter saat ini.")

    cld_cfg = get_cloudinary_config()
    cld_belum_diisi = not cld_cfg["cloud_name"]

    with st.expander(
        "🔍 Diagnostik Koneksi & Pengaturan Cloud (Cloudinary + Google Sheets)",
        expanded=(df.empty or cld_belum_diisi),
    ):
        st.markdown("##### 1. Pengaturan Penyimpanan Foto Cloudinary")
        c_cld1, c_cld2 = st.columns(2)
        with c_cld1:
            in_cloud_name = st.text_input(
                "Cloudinary Cloud Name *:",
                value=cld_cfg["cloud_name"],
                placeholder="contoh: dso-karawaci",
            )
            in_upload_preset = st.text_input(
                "Upload Preset (Mode Unsigned):",
                value=cld_cfg["upload_preset"],
                placeholder="contoh: pkb_unsigned",
            )
            in_folder = st.text_input("Nama Folder Cloudinary:", value=cld_cfg["folder"])
        with c_cld2:
            in_api_key = st.text_input(
                "Cloudinary API Key (Opsional jika Unsigned):",
                value=cld_cfg["api_key"],
            )
            in_api_secret = st.text_input(
                "Cloudinary API Secret (Opsional jika Unsigned):",
                value=cld_cfg["api_secret"],
                type="password",
            )

        b_cld1, b_cld2 = st.columns(2)
        with b_cld1:
            if st.button("💾 Simpan Pengaturan Cloudinary", use_container_width=True):
                st.session_state["cloudinary_cloud_name"] = in_cloud_name.strip()
                st.session_state["cloudinary_upload_preset"] = in_upload_preset.strip()
                st.session_state["cloudinary_api_key"] = in_api_key.strip()
                st.session_state["cloudinary_api_secret"] = in_api_secret.strip()
                st.session_state["cloudinary_folder"] = in_folder.strip()
                st.success("Pengaturan Cloudinary berhasil disimpan untuk sesi ini.")
        with b_cld2:
            if st.button("🧪 Uji Upload Foto ke Cloudinary", use_container_width=True):
                st.session_state["cloudinary_cloud_name"] = in_cloud_name.strip()
                st.session_state["cloudinary_upload_preset"] = in_upload_preset.strip()
                st.session_state["cloudinary_api_key"] = in_api_key.strip()
                st.session_state["cloudinary_api_secret"] = in_api_secret.strip()
                st.session_state["cloudinary_folder"] = in_folder.strip()

                test_png = (
                    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\xa8\x00\x00"
                    b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
                )
                url_tes, msg_tes = upload_bytes_to_cloudinary(
                    test_png, "tes_koneksi_pkb.png", "image/png"
                )
                if url_tes:
                    st.success(f"Upload Cloudinary Berhasil! Link: {url_tes}")
                else:
                    st.error(f"Upload Cloudinary Gagal: {msg_tes}")

        st.markdown("---")
        st.markdown("##### 2. Diagnostik Koneksi Google Sheets")
        st.write(f"**Status Pembacaan:** {diag_info.get('status')}")
        st.write(
            f"**Versi Apps Script Aktif:** `{diag_info.get('version')}` | "
            f"**Tab Sheet Terbaca:** `{diag_info.get('sheet_name')}`"
        )
        st.write(
            f"**Total Baris Terbaca:** {len(df)} baris (Mentah: {diag_info.get('raw_count')} baris)"
        )
        st.write(f"**Kolom Asli di Sheet:** `{diag_info.get('raw_cols')}`")

        c_tab1, c_tab2 = st.columns([3, 1])
        detected_sheets = diag_info.get("all_sheets") or ["DATABASE", "SELESAI", "UNIT TAMU"]
        curr_tab = st.session_state.get("selected_sheet_tab", "DATABASE")
        if curr_tab not in detected_sheets:
            detected_sheets = [curr_tab] + detected_sheets
        with c_tab1:
            picked_tab = st.selectbox(
                "Pilih Tab Sheet yang Dibaca:",
                detected_sheets,
                index=detected_sheets.index(curr_tab),
            )
        with c_tab2:
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("📂 Muat Tab Ini", use_container_width=True):
                st.session_state["selected_sheet_tab"] = picked_tab
                load_data.clear()
                st.rerun()

        new_url_input = st.text_input(
            "Web App URL Google Apps Script (/exec):",
            value=get_apps_script_url(),
        )
        c_diag1, c_diag2 = st.columns(2)
        with c_diag1:
            if st.button("💾 Terapkan URL & Muat Ulang", use_container_width=True):
                st.session_state["apps_script_url"] = new_url_input.strip()
                load_data.clear()
                st.rerun()
        with c_diag2:
            if st.button("🧪 Uji Koneksi Google Sheets (doPost)", use_container_width=True):
                ok_ping, ping_msg, ping_data = post_to_apps_script({"action": "ping"}, timeout=15)
                if ok_ping:
                    st.success(f"Koneksi Google Sheets Berhasil! Respons: {ping_data}")
                else:
                    st.error(f"Koneksi Google Sheets Gagal: {ping_msg}")

elif active_page == "mobile":
    if df_wip.empty:
        st.warning("Tidak ada data WIP aktif.")
    else:
        list_nopol = [n for n in df_wip["No Polisi"].dropna().unique().tolist() if n != "-"]
        t1, t2 = st.tabs(["Pilih dari List", "Cari Manual"])
        with t1:
            n_list = st.selectbox("Cari No Polisi", [""] + list_nopol, key="mob_list")
        with t2:
            n_man = st.text_input("Ketik No Polisi", key="mob_man").strip().upper()
        execute_form_logic(n_list if n_list else n_man)

elif active_page == "antrean_gr":
    df_gr_raw = (
        df_wip[df_wip["Kategori"] == "General Repair"]
        if not df_wip.empty
        else pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)", "Progress (%)"])
    )
    g1, g2 = st.columns([3, 1])
    with g1:
        st.metric("Total Antrean General Repair (GR)", f"{len(df_gr_raw)} Unit")
    with g2:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("📝 Buka Halaman Update GR", use_container_width=True, type="primary"):
            navigate_to("update_gr")

    df_gr = prepare_dashboard_df(df_gr_raw, include_preview=False)
    st.dataframe(
        df_gr.style.map(
            style_umur_pkb,
            subset=["Umur PKB (Hari)"] if "Umur PKB (Hari)" in df_gr.columns else [],
        ),
        use_container_width=True,
        hide_index=True,
        column_config=get_col_configs(df_gr),
    )

elif active_page == "update_gr":
    render_update_form("General Repair")

elif active_page == "antrean_br":
    df_br_raw = (
        df_wip[df_wip["Kategori"] == "Body Repair"]
        if not df_wip.empty
        else pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)", "Progress (%)"])
    )
    b1, b2 = st.columns([3, 1])
    with b1:
        st.metric("Total Antrean Body Repair (BR)", f"{len(df_br_raw)} Unit")
    with b2:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("📝 Buka Halaman Update BR", use_container_width=True, type="primary"):
            navigate_to("update_br")

    df_br = prepare_dashboard_df(df_br_raw, include_preview=False)
    st.dataframe(
        df_br.style.map(
            style_umur_pkb,
            subset=["Umur PKB (Hari)"] if "Umur PKB (Hari)" in df_br.columns else [],
        ),
        use_container_width=True,
        hide_index=True,
        column_config=get_col_configs(df_br),
    )

elif active_page == "update_br":
    render_update_form("Body Repair")

elif active_page == "riwayat_selesai":
    st.metric("Total Unit Selesai", f"{len(df_selesai)} Unit")
    df_selesai_disp = prepare_dashboard_df(df_selesai, include_preview=False)
    st.dataframe(
        df_selesai_disp.style.map(
            style_umur_pkb,
            subset=["Umur PKB (Hari)"] if "Umur PKB (Hari)" in df_selesai_disp.columns else [],
        ),
        use_container_width=True,
        hide_index=True,
        column_config=get_col_configs(df_selesai_disp),
    )

elif active_page == "tambah_tamu":
    with st.form("form_input_tamu", clear_on_submit=False):
        c1, c2 = st.columns(2)
        with c1:
            no_pkb_baru = (
                st.text_input("No PKB (Opsional, kosongkan jika belum ada)", value="BELUM ADA")
                .strip()
                .upper()
            )
            nopol_baru = st.text_input("No Polisi *").strip().upper()
            nama_cust_baru = (
                st.text_input("Nama Customer", value="TAMU / NON-PKB").strip().upper()
            )
            no_telp_baru = st.text_input(
                "No Telp / WhatsApp Customer",
                placeholder="contoh: 081234567890",
            ).strip()
            tipe_baru = st.text_input("Tipe Kendaraan *").strip()
            warna_baru = st.text_input("Warna Kendaraan").strip()
        with c2:
            jenis_tamu_pilihan = st.selectbox(
                "Jenis Tamu *",
                ["GR", "BR", "Tamu", "Lainnya"],
            )
            jenis_tamu_lainnya = st.text_input(
                "Keterangan Jenis Tamu (Jika pilih Lainnya)",
                placeholder="contoh: Klaim Asuransi / Cek Fisik / Ambil Part",
            ).strip()
            opsi_sa = ["- (Tidak Ada / Opsional)"] + list(WA_SA_MAP.keys()) + ["LAINNYA (Ketik Manual)"]
            pilihan_sa = st.selectbox("Pilih SA (Opsional)", opsi_sa)
            sa_manual = st.text_input("Nama SA Manual (Jika pilih LAINNYA)").strip().upper()
            default_kat_idx = 1 if jenis_tamu_pilihan == "BR" else 0
            kategori_baru = st.selectbox(
                "Kategori Pekerjaan",
                ["General Repair", "Body Repair"],
                index=default_kat_idx,
            )
            catatan_baru = st.text_area("Keterangan Awal / Keluhan").strip()
            foto_barus = st.file_uploader(
                "Upload Foto Kendaraan (Wajib untuk Body Repair)",
                type=["jpg", "jpeg", "png"],
                accept_multiple_files=True,
            )

        if st.form_submit_button("💾 SIMPAN DATA KENDARAAN", use_container_width=True):
            if pilihan_sa == "- (Tidak Ada / Opsional)":
                nama_sa_final = "-"
            elif pilihan_sa == "LAINNYA (Ketik Manual)":
                nama_sa_final = sa_manual if sa_manual else "-"
            else:
                nama_sa_final = pilihan_sa

            if jenis_tamu_pilihan == "Lainnya" and jenis_tamu_lainnya:
                jenis_tamu_final = f"Lainnya ({jenis_tamu_lainnya})"
            else:
                jenis_tamu_final = jenis_tamu_pilihan

            no_telp_clean = re.sub(r"[^0-9+]", "", no_telp_baru)
            no_telp_final = no_telp_clean if no_telp_clean else "-"

            if not nopol_baru or not tipe_baru:
                st.error("No Polisi dan Tipe Kendaraan wajib diisi!")
            elif kategori_baru == "Body Repair" and not foto_barus:
                st.error("❌ Pekerjaan Body Repair WAJIB melampirkan foto awal/progress!")
            else:
                status_awal = (
                    "Menunggu Pekerjaan"
                    if kategori_baru == "General Repair"
                    else "Antrian Pekerjaan"
                )
                link_fotos = []
                ok_up = True
                if foto_barus:
                    with st.spinner("Mengunggah foto ke Cloudinary..."):
                        for idx_f, f in enumerate(foto_barus, start=1):
                            link = upload_foto_cloud(
                                f,
                                nopol=nopol_baru,
                                status=status_awal,
                                urutan=idx_f,
                            )
                            if link:
                                link_fotos.append(link)
                            else:
                                ok_up = False
                                break
                if ok_up:
                    gab_tipe = f"{tipe_baru} ({warna_baru})" if warna_baru else tipe_baru
                    pkb_final = no_pkb_baru if no_pkb_baru else "BELUM ADA"
                    new_data = {
                        "No PKB": pkb_final,
                        "Tipe Kendaraan": gab_tipe,
                        "No Polisi": nopol_baru,
                        "Nama Customer": nama_cust_baru or "TAMU / NON-PKB",
                        "No Telp Customer": no_telp_final,
                        "Jenis Tamu": jenis_tamu_final,
                        "Kategori": kategori_baru,
                        "Status Pekerjaan": status_awal,
                        "Nama SA": nama_sa_final,
                        "Tgl PKB": datetime.now().strftime("%Y-%m-%d"),
                        "Tanggal Terakhir Diupdate": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "Keterangan Lanjutan": catatan_baru or "-",
                        "Foto PKB": ", ".join(link_fotos) if link_fotos else "-",
                        "Status SPK Asuransi": "-",
                        "Status Pembayaran OR": "-",
                        "Kelengkapan Dokumen Asuransi": "-",
                        "Nama Asuransi": "-",
                    }
                    with st.spinner("Menambahkan data ke Google Sheets..."):
                        sukses, err_msg = add_row_to_sheet(new_data)
                    if sukses:
                        wa_err = send_auto_wa(
                            nopol_baru,
                            status_awal,
                            catatan_baru or "Unit Tamu Masuk",
                            kategori_baru,
                            nama_sa_final,
                            link_fotos,
                            no_pkb=pkb_final,
                            no_telp=no_telp_final,
                            jenis_tamu=jenis_tamu_final,
                        )
                        if wa_err:
                            st.session_state["wa_errors"] = wa_err
                        info_sa = f" & notifikasi dikirim ke SA {nama_sa_final}" if nama_sa_final != "-" else ""
                        st.session_state["notif_sukses"] = (
                            f"Kendaraan {nopol_baru} ({jenis_tamu_final}) tersimpan ke database{info_sa}!"
                        )
                        st.rerun()
                    else:
                        st.error(f"Gagal menyimpan kendaraan ke Google Sheets: {err_msg}")

    st.markdown("---")
    st.markdown("#### Riwayat Kendaraan Tamu (Input Manual)")
    df_tamu = (
        df[df["No PKB"] == "BELUM ADA"].copy()
        if not df.empty
        else pd.DataFrame(columns=STANDARD_COLUMNS)
    )
    kolom_tampil = [
        "No Polisi",
        "Nama Customer",
        "No Telp Customer",
        "Jenis Tamu",
        "Tipe Kendaraan",
        "Nama SA",
        "Kategori",
        "Status Pekerjaan",
        "Progress (%)",
        "Keterangan Lanjutan",
        "Tgl PKB",
        "Tanggal Terakhir Diupdate",
    ]
    st.dataframe(
        df_tamu[[c for c in kolom_tampil if c in df_tamu.columns]],
        use_container_width=True,
        hide_index=True,
        column_config=get_col_configs(df_tamu),
    )
