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

# Nama tab standar di Google Sheets
TAB_DATABASE = "DATABASE"
TAB_SELESAI = "SELESAI"
TAB_IMPORT_DB = "IMPORT_DB"
TAB_MANUAL_LOCK = "MANUAL_LOCK"

# Kredensial Cloudinary (dapat juga diubah melalui menu Diagnostik Aplikasi atau st.secrets)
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

# Kolom A-Q tetap sesuai urutan lama agar tidak menggeser spreadsheet eksisting.
# Kolom R-W diletakkan di paling kanan untuk pelacakan progress, sumber data,
# proteksi input manual, dan arsip otomatis unit kendaraan selesai.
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
    "Progress (%)",
    "Sumber Data",
    "Manual Updated",
    "Tanggal Selesai",
    "Alasan Selesai",
    "Status Sebelum Selesai",
]

# Kolom yang BOLEH diperbarui saat database baru dimasukkan (asal SAP/DMS).
DB_SOURCE_FIELDS = [
    "No PKB",
    "Tipe Kendaraan",
    "No Polisi",
    "Nama Customer",
    "Nama SA",
    "Tgl PKB",
]

# Kolom yang DILINDUNGI (tidak boleh ditimpa saat database baru dimasukkan).
MANUAL_PROTECTED_FIELDS = [
    "Status Pekerjaan",
    "Tanggal Terakhir Diupdate",
    "Keterangan Lanjutan",
    "Foto PKB",
    "Status SPK Asuransi",
    "Status Pembayaran OR",
    "Kelengkapan Dokumen Asuransi",
    "No Telp Customer",
    "Jenis Tamu",
    "Nama Asuransi",
    "Manual Updated",
]

PLACEHOLDER_VALUES = {"", "-", "NONE", "NAN", "NULL", "N/A", "NA"}
PLACEHOLDER_PKB = PLACEHOLDER_VALUES | {"0", "BELUM ADA", "TBA", "TIDAK ADA"}

# Kolom khusus kendaraan tamu yang disembunyikan pada tabel dashboard utama
GUEST_ONLY_COLUMNS = ["No Telp Customer", "Jenis Tamu"]

# Urutan kolom tampilan dashboard WIP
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
    "Sumber Data",
    "Manual Updated",
]

# Urutan kolom tampilan halaman Riwayat Selesai
SELESAI_COLUMNS_ORDER = [
    "No PKB",
    "Tipe Kendaraan",
    "No Polisi",
    "Nama Customer",
    "Kategori",
    "Status Pekerjaan",
    "Status Sebelum Selesai",
    "Progress (%)",
    "Nama SA",
    "Tgl PKB",
    "Tanggal Selesai",
    "Alasan Selesai",
    "Tanggal Terakhir Diupdate",
    "Keterangan Lanjutan",
    "Foto PKB",
    "Nama Asuransi",
    "Status SPK Asuransi",
    "Status Pembayaran OR",
    "Kelengkapan Dokumen Asuransi",
    "Sumber Data",
    "Manual Updated",
]

# ==========================================
# SINGLE SOURCE OF TRUTH: ALUR KERJA & PROGRESS (%)
# (Identik dengan tabel di Google Apps Script Kode.gs)
# ==========================================
STATUS_PROGRESS_GR = {
    "Menunggu Pekerjaan": 10,
    "Diagnosa / Pengecekan": 25,
    "Menunggu Part": 35,
    "Sedang Dikerjakan": 65,
    "Quality Control": 85,
    "Cuci / Siap Serah Terima": 95,
    "Selesai": 100,
}

STATUS_PROGRESS_BR = {
    "Antrian Pekerjaan": 5,
    "Bongkar": 15,
    "Menunggu Part": 20,
    "Ketok / Las": 35,
    "Dempul": 45,
    "Epoxy": 55,
    "Pengecatan / Oven": 70,
    "Poles": 80,
    "Perakitan / Pemasangan": 90,
    "Quality Control": 95,
    "Selesai": 100,
}

STATUS_PROGRESS_SAP = {
    "OPEN": 10,
    "WIP": 30,
    "PCON": 45,
    "CONF": 70,
    "REL": 85,
    "COMP": 95,
    "CLSD": 100,
    "CLOSED": 100,
    "DONE": 100,
}

WORKFLOW_DESC_GR = {
    "Menunggu Pekerjaan": "PKB terbuka, unit menunggu masuk stall",
    "Diagnosa / Pengecekan": "Pemeriksaan teknis & estimasi pekerjaan",
    "Menunggu Part": "Jeda menunggu ketersediaan / order sparepart",
    "Sedang Dikerjakan": "Proses servis, perbaikan & penggantian part",
    "Quality Control": "Inspeksi akhir QC & test drive",
    "Cuci / Siap Serah Terima": "Pencucian unit & administrasi billing",
    "Selesai": "Unit selesai & diserahkan ke customer",
}

WORKFLOW_DESC_BR = {
    "Antrian Pekerjaan": "Unit masuk, antre stall / konfirmasi awal",
    "Bongkar": "Pembongkaran panel & cek kerusakan dalam",
    "Menunggu Part": "Jeda tunggu sparepart setelah pembongkaran",
    "Ketok / Las": "Perbaikan bodi, ketok, las & tarik rangka",
    "Dempul": "Pendempulan & pengamplasan permukaan panel",
    "Epoxy": "Pelapisan epoxy / primer surfacer",
    "Pengecatan / Oven": "Masking, base coat, clear coat & pengeringan oven",
    "Poles": "Buffing & finishing kilap cat",
    "Perakitan / Pemasangan": "Pemasangan kembali panel, bumper, lampu & trim",
    "Quality Control": "Inspeksi akhir QC, cek celah & pencucian",
    "Selesai": "Unit selesai & diserahkan ke customer",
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
    "sumber data": "Sumber Data",
    "source": "Sumber Data",
    "manual updated": "Manual Updated",
    "diedit manual": "Manual Updated",
    "tanggal selesai": "Tanggal Selesai",
    "tgl selesai": "Tanggal Selesai",
    "waktu selesai": "Tanggal Selesai",
    "alasan selesai": "Alasan Selesai",
    "keterangan selesai": "Alasan Selesai",
    "sumber selesai": "Alasan Selesai",
    "status sebelum selesai": "Status Sebelum Selesai",
    "status terakhir": "Status Sebelum Selesai",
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
        "subtitle": "Monitoring Unit WIP aktif (terpisah dari arsip unit selesai & anti-dobel).",
    },
    {
        "id": "mobile",
        "label": "📱 TAMPILAN MOBILE",
        "title": "Update Cepat Progress (Mode Mobile)",
        "subtitle": "Pilih atau cari nomor polisi / No PKB untuk memperbarui status pekerjaan dari perangkat mobile.",
    },
    {
        "id": "antrean_gr",
        "label": "🛠️ ANTREAN GR",
        "title": "Daftar Antrean General Repair (GR)",
        "subtitle": "Monitoring seluruh unit General Repair sesuai alur kerja GR (10% → 100%).",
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
        "subtitle": "Monitoring seluruh unit Body Repair sesuai alur kerja BR (5% → 100%).",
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
        "subtitle": "Arsip unit selesai manual maupun unit database lama yang otomatis dipindahkan saat sinkronisasi.",
    },
    {
        "id": "tambah_tamu",
        "label": "➕ TAMBAH MOBIL TAMU",
        "title": "Input Kendaraan Tamu / Manual",
        "subtitle": "Pencatatan unit tamu GR, BR, Tamu, atau lainnya (otomatis tergabung bila PKB resmi terbit).",
    },
    {
        "id": "sync_db",
        "label": "🔄 SYNC DATABASE",
        "title": "Sinkronisasi Database Baru & Proteksi Manual",
        "subtitle": "Masukkan database baru tanpa mengubah status/input manual, cegah dobel, dan arsipkan unit lama otomatis.",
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
    "selected_sheet_tab": TAB_DATABASE,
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


def clear_all_data_caches():
    load_data.clear()
    load_selesai_data.clear()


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
# 4. FUNGSI UTILITAS, KUNCI UNIK & NORMALISASI DATA
# ==========================================
def clean_cell_value(val, fallback="-"):
    if val is None:
        return fallback
    try:
        if pd.isna(val):
            return fallback
    except Exception:
        pass
    s = str(val).strip()
    if s.lower() in {"", "none", "nan", "null"}:
        return fallback
    return s


def is_placeholder(val):
    return clean_cell_value(val, "-").upper() in PLACEHOLDER_VALUES


def normalize_pkb_key(val):
    s = re.sub(r"\s+", " ", clean_cell_value(val, "").upper()).strip()
    return "" if s in PLACEHOLDER_PKB else s


def normalize_nopol_key(val):
    s = clean_cell_value(val, "").upper()
    if s in PLACEHOLDER_VALUES:
        return ""
    s_clean = re.sub(r"[^A-Z0-9]", "", s)
    return "" if s_clean in {"", "0", "NONE", "NAN", "NULL", "NA", "BELUMADA"} else s_clean


def clean_nopol_display(val):
    s = re.sub(r"\s+", " ", clean_cell_value(val, "-").upper()).strip()
    return "-" if s in PLACEHOLDER_VALUES else s


def get_primary_key(no_pkb, no_polisi):
    pkb_k = normalize_pkb_key(no_pkb)
    if pkb_k:
        return f"PKB:{pkb_k}"
    nopol_k = normalize_nopol_key(no_polisi)
    if nopol_k:
        return f"NOPOL:{nopol_k}"
    return ""


def is_guest_record(row_dict):
    pkb_k = normalize_pkb_key(row_dict.get("No PKB", "-"))
    sumber = clean_cell_value(row_dict.get("Sumber Data", "-"), "-").upper()
    return (not pkb_k) or (sumber == "MANUAL")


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
    return list(dict.fromkeys(u.strip() for u in raw.split(",") if u.strip().startswith("http")))


def merge_photo_urls(old_val, new_val):
    merged = list(dict.fromkeys(extract_photo_urls(old_val) + extract_photo_urls(new_val)))
    return ", ".join(merged) if merged else "-"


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
                zf.writestr(f"{stem}.{ext}", img_bytes)
                added += 1
    if added == 0:
        return None
    zip_buf.seek(0)
    return zip_buf.getvalue()


def normalize_kategori(row):
    raw_kat = clean_cell_value(row.get("Kategori", "-"), "-").upper()
    sa = clean_cell_value(row.get("Nama SA", "-"), "-").upper()
    pkb = clean_cell_value(row.get("No PKB", "-"), "-").upper()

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
    """Mengembalikan nama status baku sesuai alur kerja GR atau BR."""
    st_key = clean_status_key(status)
    if not st_key:
        return "-"

    is_br = str(kategori or "").strip().lower() in ["body repair", "br"]
    primary_map = _NORM_BR_MAP if is_br else _NORM_GR_MAP
    other_map = _NORM_GR_MAP if is_br else _NORM_BR_MAP

    if st_key in primary_map:
        return primary_map[st_key][0]
    if is_status_done(st_key):
        return "Selesai"
    if st_key in _NORM_SAP_MAP:
        return _NORM_SAP_MAP[st_key][0]
    if st_key in other_map:
        return other_map[st_key][0]

    # Alias ejaan umum agar sinkron dengan tahapan resmi GR & BR
    if any(k in st_key for k in ("menunggu part", "tunggu part", "waiting part", "indent part")):
        return "Menunggu Part"
    if any(k in st_key for k in ("antre", "antri", "queue", "menunggu pekerjaan")):
        return "Antrian Pekerjaan" if is_br else "Menunggu Pekerjaan"
    if any(k in st_key for k in ("diagnosa", "pengecekan", "analisa", "check", "inspeksi awal")):
        return "Antrian Pekerjaan" if is_br else "Diagnosa / Pengecekan"
    if "bongkar" in st_key:
        return "Bongkar"
    if "ketok" in st_key or re.search(r"\blas\b", st_key):
        return "Ketok / Las"
    if "dempul" in st_key:
        return "Dempul"
    if "epoxy" in st_key or "epoksi" in st_key:
        return "Epoxy"
    if any(k in st_key for k in ("pengecatan", "oven", "paint")) or re.search(r"\bcat\b", st_key):
        return "Pengecatan / Oven"
    if "poles" in st_key or "polish" in st_key:
        return "Poles"
    if any(k in st_key for k in ("perakitan", "rakit", "pemasangan", "assembly")):
        return "Perakitan / Pemasangan"
    if any(k in st_key for k in ("cuci", "siap serah", "billing", "siap ambil", "wash")):
        return "Quality Control" if is_br else "Cuci / Siap Serah Terima"
    if "quality control" in st_key or re.search(r"\bqc\b", st_key) or "finishing" in st_key or "test drive" in st_key:
        return "Quality Control"
    if any(k in st_key for k in ("sedang dikerjakan", "dikerjakan", "on progress", "in progress")):
        return "Sedang Dikerjakan"

    return clean_cell_value(status, fallback="-")


def hitung_progress(kategori, status):
    st_key = clean_status_key(status)
    if not st_key:
        return 0

    if is_status_done(st_key):
        return 100

    m_pct = re.fullmatch(r"(\d{1,3})\s*%", st_key)
    if m_pct:
        return max(0, min(100, int(m_pct.group(1))))

    is_br = str(kategori or "").strip().lower() in ["body repair", "br"]
    primary_map = _NORM_BR_MAP if is_br else _NORM_GR_MAP
    other_map = _NORM_GR_MAP if is_br else _NORM_BR_MAP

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

    if any(k in st_key for k in ("menunggu", "waiting", "open", "estimasi")):
        return 5 if is_br else 10
    if "proses" in st_key or "kerja" in st_key:
        return 55 if is_br else 65
    if "cuci" in st_key or "test" in st_key:
        return 95 if not is_br else 95

    return 0


def build_options_and_index(base_options, current_value, insert_before=None):
    options = list(base_options)
    curr_clean = clean_cell_value(current_value, fallback="-")
    if curr_clean == "-":
        return options, 0

    lower_map = {str(opt).strip().lower(): i for i, opt in enumerate(options)}
    if curr_clean.lower() in lower_map:
        return options, lower_map[curr_clean.lower()]

    if insert_before and insert_before in options:
        pos = options.index(insert_before)
        options.insert(pos, curr_clean)
        return options, pos

    options.append(curr_clean)
    return options, len(options) - 1


def build_status_options(base_options, current_status, kategori):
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
    if "status sebelum" in key or "status terakhir" in key:
        return "Status Sebelum Selesai"
    if "tanggal selesai" in key or "tgl selesai" in key or "waktu selesai" in key:
        return "Tanggal Selesai"
    if "alasan selesai" in key or "keterangan selesai" in key or "sumber selesai" in key:
        return "Alasan Selesai"
    if "sumber data" in key:
        return "Sumber Data"
    if "manual updated" in key or "diedit manual" in key:
        return "Manual Updated"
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


def _parse_timestamp_val(ts_val):
    s = clean_cell_value(ts_val, "")
    if not s or s == "-":
        return 0.0
    dt = pd.to_datetime(s, errors="coerce")
    if pd.isna(dt):
        return 0.0
    return float(dt.timestamp())


def merge_duplicate_records(old_r, new_r):
    """Gabungkan dua record duplikat tanpa menghilangkan data manual/foto."""
    old_manual = clean_cell_value(old_r.get("Manual Updated", "-")).upper() == "YA"
    new_manual = clean_cell_value(new_r.get("Manual Updated", "-")).upper() == "YA"
    old_ts = _parse_timestamp_val(old_r.get("Tanggal Terakhir Diupdate", "-"))
    new_ts = _parse_timestamp_val(new_r.get("Tanggal Terakhir Diupdate", "-"))

    # Prioritaskan baris yang diedit manual dan memiliki timestamp update lebih baru
    prefer_new = (new_manual and not old_manual) or (new_manual == old_manual and new_ts >= old_ts)
    primary, secondary = (new_r, old_r) if prefer_new else (old_r, new_r)

    merged = {}
    for c in STANDARD_COLUMNS:
        if c == "Foto PKB":
            merged[c] = merge_photo_urls(old_r.get(c, "-"), new_r.get(c, "-"))
        elif c == "Manual Updated":
            merged[c] = "YA" if (old_manual or new_manual) else "TIDAK"
        else:
            p_val = clean_cell_value(primary.get(c, "-"), "-")
            s_val = clean_cell_value(secondary.get(c, "-"), "-")
            merged[c] = p_val if p_val != "-" else s_val
    return merged


def deduplicate_dataframe(df):
    """Deduplikasi DataFrame dengan kunci utama No PKB dan fallback No Polisi."""
    if df.empty:
        return df.copy()
    records = df.to_dict("records")
    by_key = {}
    order_keys = []
    for r in records:
        key = get_primary_key(r.get("No PKB", "-"), r.get("No Polisi", "-"))
        if not key:
            continue
        if key in by_key:
            by_key[key] = merge_duplicate_records(by_key[key], r)
        else:
            by_key[key] = {c: clean_cell_value(r.get(c, "-"), "-") for c in STANDARD_COLUMNS}
            order_keys.append(key)

    if not order_keys:
        return pd.DataFrame(columns=df.columns)
    return pd.DataFrame([by_key[k] for k in order_keys])


def _is_table_list(val):
    if not isinstance(val, list) or len(val) == 0:
        return False
    return isinstance(val[0], (list, dict))


def detect_header_row_in_matrix(matrix):
    best_idx = 0
    best_score = -1
    for i in range(min(20, len(matrix))):
        row_keys = [clean_header_key(cell) for cell in matrix[i]]
        score = sum(1 for k in row_keys if _fuzzy_map_column(k) is not None)
        if score > best_score:
            best_score = score
            best_idx = i
    return best_idx


def parse_raw_payload_to_df(data, preferred_tab=TAB_DATABASE):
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
        header_idx = detect_header_row_in_matrix(data)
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


def standardize_dataframe(df_raw, deduplicate=True, for_selesai=False):
    if df_raw is None or df_raw.empty:
        return pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"])

    df = normalize_columns(df_raw.copy())
    had_explicit_kat = "Kategori" in df.columns

    for col in STANDARD_COLUMNS:
        if col not in df.columns:
            df[col] = "-"

    legacy_action_cols = ["Aksi WA Part 1", "Aksi WA Part 2", "Aksi Email Part", "Aksi WA Part"]
    df = df.drop(columns=legacy_action_cols, errors="ignore")

    for col in df.columns:
        df[col] = df[col].apply(lambda v: clean_cell_value(v, fallback="-"))

    df["No Polisi"] = df["No Polisi"].apply(clean_nopol_display)
    df["Nama SA"] = df["Nama SA"].str.upper()

    check_cols = ["No PKB", "No Polisi", "Nama Customer", "Tipe Kendaraan", "Nama SA"]
    mask_has_data = df[check_cols].apply(lambda r: any(val != "-" for val in r), axis=1)
    if mask_has_data.any():
        df = df[mask_has_data].reset_index(drop=True)
    else:
        return pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"])

    if not had_explicit_kat:
        df["_kat_explicit"] = False
    else:
        df["_kat_explicit"] = df["Kategori"].apply(lambda v: not is_placeholder(v))

    df["Kategori"] = df.apply(normalize_kategori, axis=1)

    if deduplicate:
        kat_map_exp = {}
        for _, r in df.iterrows():
            k = get_primary_key(r.get("No PKB", "-"), r.get("No Polisi", "-"))
            if k:
                kat_map_exp[k] = bool(kat_map_exp.get(k, False) or r.get("_kat_explicit", False))
        df = deduplicate_dataframe(df)
        df["_kat_explicit"] = df.apply(
            lambda r: kat_map_exp.get(get_primary_key(r.get("No PKB", "-"), r.get("No Polisi", "-")), False),
            axis=1,
        )

    if for_selesai:
        df["Status Pekerjaan"] = "Selesai"
        df["Progress (%)"] = 100
    else:
        df["Progress (%)"] = df.apply(
            lambda r: hitung_progress(r["Kategori"], r["Status Pekerjaan"]),
            axis=1,
        ).astype(int)

    df["Umur PKB (Hari)"], df["Tgl PKB"] = _parse_tgl_pkb(df["Tgl PKB"])

    ordered = list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"]
    df = df[[c for c in ordered if c in df.columns] + (["_kat_explicit"] if "_kat_explicit" in df.columns else [])]
    return df.reset_index(drop=True)


def prepare_dashboard_df(source_df, include_preview=False, for_selesai=False):
    df_out = source_df.copy()
    df_out = df_out.drop(columns=GUEST_ONLY_COLUMNS + ["_kat_explicit"], errors="ignore")

    if include_preview and not df_out.empty and "Foto PKB" in df_out.columns:
        def _first_thumb(val):
            urls = extract_photo_urls(val)
            return format_cloud_image_url(urls[0]) if urls else None

        df_out["Preview Foto"] = df_out["Foto PKB"].apply(_first_thumb)

    target_order = SELESAI_COLUMNS_ORDER if for_selesai else DASHBOARD_COLUMNS_ORDER
    ordered_cols = [c for c in target_order if c in df_out.columns]
    extra_cols = [c for c in df_out.columns if c not in ordered_cols]
    return df_out[ordered_cols + extra_cols]


def parse_uploaded_db_file(uploaded_file):
    """Membaca file CSV/XLS/XLSX upload database baru & mendeteksi baris header secara otomatis."""
    name = uploaded_file.name.lower()
    raw_bytes = uploaded_file.getvalue()
    if name.endswith(".csv"):
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except Exception:
                continue
        if text is None:
            return pd.DataFrame(), "Gagal membaca encoding file CSV."
        # Deteksi delimiter otomatis (; atau , atau \t)
        sample = "\n".join(text.splitlines()[:10])
        sep = ";" if sample.count(";") > sample.count(",") else ("\t" if sample.count("\t") > sample.count(",") else ",")
        df_probe = pd.read_csv(io.StringIO(text), sep=sep, header=None, dtype=str).fillna("")
    elif name.endswith(".xlsx") or name.endswith(".xls"):
        try:
            df_probe = pd.read_excel(io.BytesIO(raw_bytes), header=None, dtype=str).fillna("")
        except Exception as e:
            return pd.DataFrame(), f"Gagal membaca file Excel ({e}). Pastikan openpyxl/xlrd terpasang atau simpan sebagai CSV."
    else:
        return pd.DataFrame(), "Format file belum didukung. Gunakan .xlsx, .xls, atau .csv."

    if df_probe.empty:
        return pd.DataFrame(), "File database kosong."

    matrix = df_probe.values.tolist()
    h_idx = detect_header_row_in_matrix(matrix)
    raw_headers = [str(c).strip() or f"Kolom_{i + 1}" for i, c in enumerate(matrix[h_idx])]
    rows = matrix[h_idx + 1 :]
    if not rows:
        return pd.DataFrame(), f"Header ditemukan di baris {h_idx + 1}, namun belum ada baris data."

    df_raw = pd.DataFrame(rows, columns=raw_headers)
    df_std = standardize_dataframe(df_raw, deduplicate=False, for_selesai=False)
    if df_std.empty:
        return pd.DataFrame(), "Tidak ada baris data kendaraan valid di file tersebut."
    return df_std, f"OK ({len(df_std)} baris mentah, header baris {h_idx + 1})"


def compute_sync_diff(df_existing, df_selesai, df_incoming, restore_manual_closed=False):
    """Simulasi (dry-run) sinkronisasi database baru terhadap DATABASE & SELESAI."""
    ex_records = df_existing.to_dict("records") if not df_existing.empty else []
    sel_records = df_selesai.to_dict("records") if not df_selesai.empty else []
    inc_records = df_incoming.to_dict("records") if not df_incoming.empty else []

    inc_by_pkb = {}
    inc_by_nopol_only = {}
    dup_in_file = 0

    for r in inc_records:
        pkb_k = normalize_pkb_key(r.get("No PKB", "-"))
        nopol_k = normalize_nopol_key(r.get("No Polisi", "-"))
        if not pkb_k and not nopol_k:
            continue
        target_dict = inc_by_pkb if pkb_k else inc_by_nopol_only
        key = pkb_k if pkb_k else nopol_k
        if key in target_dict:
            dup_in_file += 1
            prev = target_dict[key]
            for c in STANDARD_COLUMNS:
                nv = clean_cell_value(r.get(c, "-"), "-")
                if nv != "-":
                    prev[c] = nv
            prev["_kat_explicit"] = bool(prev.get("_kat_explicit", False) or r.get("_kat_explicit", False))
            target_dict[key] = prev
        else:
            target_dict[key] = dict(r)

    ex_by_pkb = {}
    ex_guests = []
    for r in ex_records:
        pkb_k = normalize_pkb_key(r.get("No PKB", "-"))
        nopol_k = normalize_nopol_key(r.get("No Polisi", "-"))
        if pkb_k:
            if pkb_k in ex_by_pkb:
                ex_by_pkb[pkb_k] = merge_duplicate_records(ex_by_pkb[pkb_k], r)
            else:
                ex_by_pkb[pkb_k] = dict(r)
        elif nopol_k:
            ex_guests.append(dict(r))

    sel_by_pkb = {}
    for r in sel_records:
        pkb_k = normalize_pkb_key(r.get("No PKB", "-"))
        if pkb_k:
            sel_by_pkb[pkb_k] = dict(r)

    guest_idx_by_nopol = {}
    for i, g in enumerate(ex_guests):
        nk = normalize_nopol_key(g.get("No Polisi", "-"))
        if nk and nk not in guest_idx_by_nopol:
            guest_idx_by_nopol[nk] = i

    matched_ex_pkb = set()
    matched_guest_idx = set()

    to_update = []
    to_merge_guest = []
    to_add_new = []
    to_restore = []
    to_skip_manual_closed = []

    def _describe_db_changes(old_r, new_r):
        changes = []
        for f in DB_SOURCE_FIELDS:
            ov = clean_cell_value(old_r.get(f, "-"), "-")
            nv = clean_cell_value(new_r.get(f, "-"), "-")
            if nv == "-":
                continue
            if f == "No Polisi":
                if normalize_nopol_key(ov) != normalize_nopol_key(nv):
                    changes.append(f"No Polisi: {ov} → {nv}")
            elif f == "No PKB":
                if normalize_pkb_key(ov) != normalize_pkb_key(nv):
                    changes.append(f"No PKB: {ov} → {nv}")
            elif nv != ov:
                changes.append(f"{f}: {ov} → {nv}")
        if new_r.get("_kat_explicit") or (
            normalize_nopol_key(new_r.get("No Polisi", "-"))
            and clean_cell_value(new_r.get("Nama SA", "-")).upper() != clean_cell_value(old_r.get("Nama SA", "-")).upper()
        ):
            ok = normalize_kategori(old_r)
            nk = normalize_kategori(new_r)
            if nk != ok:
                changes.append(f"Kategori: {ok} → {nk}")
        return ", ".join(changes) if changes else "Tidak ada perubahan kolom DB"

    for pkb_k, inc in inc_by_pkb.items():
        inc_nopol_k = normalize_nopol_key(inc.get("No Polisi", "-"))
        if pkb_k in ex_by_pkb:
            matched_ex_pkb.add(pkb_k)
            old = ex_by_pkb[pkb_k]
            to_update.append({
                "No PKB": old.get("No PKB", "-"),
                "No Polisi": old.get("No Polisi", "-"),
                "Nama Customer": inc.get("Nama Customer") if not is_placeholder(inc.get("Nama Customer")) else old.get("Nama Customer", "-"),
                "Status Dipertahankan": f"{old.get('Status Pekerjaan', '-')} ({hitung_progress(old.get('Kategori', 'GR'), old.get('Status Pekerjaan', '-'))}%)",
                "Perubahan Kolom DB": _describe_db_changes(old, inc),
                "Manual Updated": old.get("Manual Updated", "-"),
            })
        elif inc_nopol_k and inc_nopol_k in guest_idx_by_nopol:
            gi = guest_idx_by_nopol[inc_nopol_k]
            matched_guest_idx.add(gi)
            g = ex_guests[gi]
            to_merge_guest.append({
                "No PKB Baru": inc.get("No PKB", "-"),
                "No Polisi": g.get("No Polisi", "-"),
                "Nama Customer": inc.get("Nama Customer", "-"),
                "Status Dipertahankan": f"{g.get('Status Pekerjaan', '-')} ({hitung_progress(g.get('Kategori', 'GR'), g.get('Status Pekerjaan', '-'))}%)",
                "Foto Dipertahankan": "Ya" if clean_cell_value(g.get("Foto PKB", "-")) != "-" else "Tidak",
            })
        elif pkb_k in sel_by_pkb:
            sr = sel_by_pkb[pkb_k]
            alasan = clean_cell_value(sr.get("Alasan Selesai", "-"), "-").lower()
            is_auto = ("auto-arsip" in alasan) or ("tidak ada di database baru" in alasan)
            if is_auto or restore_manual_closed:
                to_restore.append({
                    "No PKB": inc.get("No PKB", "-"),
                    "No Polisi": inc.get("No Polisi", "-"),
                    "Status Dipulihkan": clean_cell_value(sr.get("Status Sebelum Selesai"), "-")
                    if not is_placeholder(sr.get("Status Sebelum Selesai"))
                    else sr.get("Status Pekerjaan", "-"),
                    "Alasan Sebelumnya": sr.get("Alasan Selesai", "-"),
                })
            else:
                to_skip_manual_closed.append({
                    "No PKB": inc.get("No PKB", "-"),
                    "No Polisi": inc.get("No Polisi", "-"),
                    "Tanggal Selesai": sr.get("Tanggal Selesai", "-"),
                    "Alasan Selesai": sr.get("Alasan Selesai", "-"),
                })
        else:
            kat_new = normalize_kategori(inc)
            st_raw = clean_cell_value(inc.get("Status Pekerjaan", "-"), "-")
            st_init = (
                find_canonical_status(st_raw, kat_new)
                if st_raw != "-"
                else ("Antrian Pekerjaan" if kat_new == "Body Repair" else "Menunggu Pekerjaan")
            )
            to_add_new.append({
                "No PKB": inc.get("No PKB", "-"),
                "No Polisi": inc.get("No Polisi", "-"),
                "Nama Customer": inc.get("Nama Customer", "-"),
                "Kategori": kat_new,
                "Nama SA": inc.get("Nama SA", "-"),
                "Status Awal": f"{st_init} ({hitung_progress(kat_new, st_init)}%)",
            })

    # Baris incoming tanpa PKB namun punya No Polisi
    for nopol_k, inc in inc_by_nopol_only.items():
        if nopol_k in guest_idx_by_nopol:
            gi = guest_idx_by_nopol[nopol_k]
            matched_guest_idx.add(gi)
            g = ex_guests[gi]
            to_update.append({
                "No PKB": g.get("No PKB", "-"),
                "No Polisi": g.get("No Polisi", "-"),
                "Nama Customer": inc.get("Nama Customer", g.get("Nama Customer", "-")),
                "Status Dipertahankan": g.get("Status Pekerjaan", "-"),
                "Perubahan Kolom DB": _describe_db_changes(g, inc),
                "Manual Updated": g.get("Manual Updated", "-"),
            })
        else:
            kat_new = normalize_kategori(inc)
            st_init = "Antrian Pekerjaan" if kat_new == "Body Repair" else "Menunggu Pekerjaan"
            to_add_new.append({
                "No PKB": "BELUM ADA",
                "No Polisi": inc.get("No Polisi", "-"),
                "Nama Customer": inc.get("Nama Customer", "-"),
                "Kategori": kat_new,
                "Nama SA": inc.get("Nama SA", "-"),
                "Status Awal": f"{st_init} ({hitung_progress(kat_new, st_init)}%)",
            })

    to_move_selesai = []
    active_db_total = 0
    for pkb_k, old in ex_by_pkb.items():
        if not is_guest_record(old):
            active_db_total += 1
        if pkb_k not in matched_ex_pkb:
            if is_guest_record(old) and not is_status_done(old.get("Status Pekerjaan", "-")):
                continue
            to_move_selesai.append({
                "No PKB": old.get("No PKB", "-"),
                "No Polisi": old.get("No Polisi", "-"),
                "Nama Customer": old.get("Nama Customer", "-"),
                "Kategori": old.get("Kategori", "-"),
                "Status Sebelumnya": old.get("Status Pekerjaan", "-"),
                "Alasan": "Selesai Manual"
                if is_status_done(old.get("Status Pekerjaan", "-"))
                else "Auto-Arsip: Tidak ada di database baru",
            })

    guests_kept = []
    for i, g in enumerate(ex_guests):
        if i in matched_guest_idx:
            continue
        if is_status_done(g.get("Status Pekerjaan", "-")):
            to_move_selesai.append({
                "No PKB": g.get("No PKB", "BELUM ADA"),
                "No Polisi": g.get("No Polisi", "-"),
                "Nama Customer": g.get("Nama Customer", "-"),
                "Kategori": g.get("Kategori", "-"),
                "Status Sebelumnya": g.get("Status Pekerjaan", "-"),
                "Alasan": "Selesai Manual",
            })
        else:
            guests_kept.append({
                "No Polisi": g.get("No Polisi", "-"),
                "Nama Customer": g.get("Nama Customer", "-"),
                "Kategori": g.get("Kategori", "-"),
                "Status": g.get("Status Pekerjaan", "-"),
            })

    return {
        "dup_in_file": dup_in_file,
        "active_db_total": active_db_total,
        "clean_incoming_count": len(inc_by_pkb) + len(inc_by_nopol_only),
        "update": to_update,
        "merge_guest": to_merge_guest,
        "add_new": to_add_new,
        "restore": to_restore,
        "skip_manual_closed": to_skip_manual_closed,
        "move_selesai": to_move_selesai,
        "guests_kept": guests_kept,
    }


# ==========================================
# 5. INTEGRASI GOOGLE SHEETS & APPS SCRIPT
# ==========================================
def post_to_apps_script(payload, timeout=30):
    base_url = get_apps_script_url()
    if not base_url or "/exec" not in base_url:
        return False, "URL Apps Script tidak valid (harus berakhiran /exec).", None

    sheet_tab = str(payload.get("sheetName") or st.session_state.get("selected_sheet_tab", TAB_DATABASE)).strip() or TAB_DATABASE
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
        return True, res_json.get("message", "OK"), res_json
    err_msg = res_json.get("error") or res_json.get("message") or str(res_json)
    return False, err_msg, res_json


def fetch_sheet_csv_fallback(sheet_tab=TAB_DATABASE):
    try:
        sheet_encoded = urllib.parse.quote(str(sheet_tab or TAB_DATABASE))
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
    return pd.DataFrame(), f"Fallback CSV kosong untuk tab {sheet_tab}."


def _fetch_raw_tab(script_url, sheet_tab, action="get_data"):
    diag = {
        "status": "Belum terhubung",
        "version": "-",
        "sheet_name": sheet_tab,
        "all_sheets": [TAB_DATABASE, TAB_SELESAI, TAB_IMPORT_DB, TAB_MANUAL_LOCK],
        "raw_cols": [],
        "raw_count": 0,
        "raw_preview": "",
    }
    df_raw = pd.DataFrame()
    parse_msg = "Respons kosong."

    try:
        params = {
            "action": action,
            "spreadsheetId": SPREADSHEET_ID,
            "sheet": sheet_tab,
        }
        res = requests.get(
            f"{script_url}?{urllib.parse.urlencode(params)}",
            timeout=20,
            allow_redirects=True,
        )
        diag["raw_preview"] = res.text[:500]
        if res.status_code == 200 and "<!DOCTYPE html>" not in res.text and "<html" not in res.text.lower():
            try:
                raw_json = res.json()
                if isinstance(raw_json, dict):
                    diag["version"] = raw_json.get("version", "-")
                    diag["sheet_name"] = raw_json.get("sheetName", sheet_tab)
                    if isinstance(raw_json.get("allSheets"), list) and raw_json["allSheets"]:
                        diag["all_sheets"] = raw_json["allSheets"]
                df_raw, parse_msg = parse_raw_payload_to_df(raw_json, preferred_tab=sheet_tab)
            except ValueError:
                parse_msg = f"Bukan JSON: {res.text[:120]}"
        elif "<!DOCTYPE html>" in res.text or "<html" in res.text.lower():
            parse_msg = f"Akses Apps Script Ditolak ({extract_html_error_detail(res.text)})"
        else:
            parse_msg = f"HTTP Error {res.status_code}"
    except Exception as e:
        parse_msg = f"Exception GET: {e}"

    if df_raw.empty and "belum ada baris" not in parse_msg.lower() and "kosong" not in parse_msg.lower():
        df_fb, fb_msg = fetch_sheet_csv_fallback(sheet_tab)
        if not df_fb.empty:
            df_raw = df_fb
            parse_msg = f"{fb_msg} [Apps Script: {parse_msg}]"

    diag["status"] = parse_msg
    diag["raw_cols"] = list(df_raw.columns) if not df_raw.empty else []
    diag["raw_count"] = len(df_raw)
    return df_raw, diag


@st.cache_data(ttl=15)
def load_data(script_url, sheet_tab=TAB_DATABASE):
    df_raw, diag = _fetch_raw_tab(script_url, sheet_tab or TAB_DATABASE, action="get_data")
    if df_raw.empty:
        return pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"]), diag
    df = standardize_dataframe(df_raw, deduplicate=True, for_selesai=False)
    diag["raw_kat_sample"] = df["Kategori"].unique().tolist()[:10] if not df.empty else []
    return df, diag


@st.cache_data(ttl=15)
def load_selesai_data(script_url):
    df_raw, diag = _fetch_raw_tab(script_url, TAB_SELESAI, action="get_selesai")
    if df_raw.empty:
        return pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"]), diag
    df_sel = standardize_dataframe(df_raw, deduplicate=True, for_selesai=True)
    return df_sel, diag


def add_row_to_sheet(row_dict):
    clean_row = {
        col: (str(row_dict.get(col)).strip() if row_dict.get(col) not in [None, ""] else "-")
        for col in STANDARD_COLUMNS
    }
    clean_row["Progress (%)"] = str(
        hitung_progress(clean_row.get("Kategori", "General Repair"), clean_row.get("Status Pekerjaan", "-"))
    )
    sukses, msg, res_json = post_to_apps_script(
        {
            "action": "add_row",
            "row": clean_row,
            "values": [clean_row[col] for col in STANDARD_COLUMNS],
        },
        timeout=30,
    )
    if sukses:
        clear_all_data_caches()
        return True, msg, res_json
    return False, msg, res_json


def update_row_in_sheet(nopol, updates, no_pkb="-"):
    clean_updates = {
        str(k): (str(v).strip() if v not in [None, ""] else "-")
        for k, v in (updates or {}).items()
    }
    if "Status Pekerjaan" in clean_updates:
        kat = clean_updates.get("Kategori", "General Repair")
        clean_updates["Progress (%)"] = str(hitung_progress(kat, clean_updates["Status Pekerjaan"]))

    payload = {
        "action": "update_row",
        "nopol": str(nopol or "-").strip().upper(),
        "no_pkb": str(no_pkb or "-").strip().upper(),
        "updates": clean_updates,
    }
    sukses, msg, res_json = post_to_apps_script(payload, timeout=30)
    if sukses:
        clear_all_data_caches()
        return True, msg, res_json
    return False, msg, res_json


def sync_database_to_sheet(df_incoming, restore_manual_closed=False):
    rows_payload = []
    for _, r in df_incoming.iterrows():
        item = {c: clean_cell_value(r.get(c, "-"), "-") for c in STANDARD_COLUMNS}
        item["_kat_explicit"] = bool(r.get("_kat_explicit", False))
        rows_payload.append(item)
    sukses, msg, res_json = post_to_apps_script(
        {
            "action": "sync_database",
            "sheetName": TAB_DATABASE,
            "rows": rows_payload,
            "options": {
                "move_missing_to_selesai": True,
                "restore_manual_closed": bool(restore_manual_closed),
                "keep_manual_guest": True,
            },
        },
        timeout=90,
    )
    if sukses:
        clear_all_data_caches()
    return sukses, msg, res_json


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
        return buf.getvalue(), f"{base_stem}.jpg", "image/jpeg"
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
        return None, "Cloud Name Cloudinary belum diisi. Atur pada menu Diagnostik & Pengaturan Cloud."

    upload_url = f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload"
    form_data = {}
    if folder:
        form_data["folder"] = folder
    if public_id:
        form_data["public_id"] = public_id

    if api_key and api_secret:
        form_data["timestamp"] = str(int(time.time()))
        if upload_preset:
            form_data["upload_preset"] = upload_preset
        sign_params = "&".join(f"{k}={form_data[k]}" for k in sorted(form_data.keys()))
        form_data["api_key"] = api_key
        form_data["signature"] = hashlib.sha1(f"{sign_params}{api_secret}".encode("utf-8")).hexdigest()
    elif upload_preset:
        form_data["upload_preset"] = upload_preset
    else:
        return None, "Isi Upload Preset (Unsigned) atau API Key + API Secret Cloudinary."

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
        img_bytes, img_name, img_type, public_id=cloud_public_id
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
    nopol, status, catatan, kategori, nama_sa,
    spk="-", status_or="-", dok="-", no_pkb="-",
    no_telp="-", jenis_tamu="-", nama_asuransi="-",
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
    nopol, status, catatan, kategori, nama_sa, foto_urls,
    spk="-", status_or="-", dok="-", no_pkb="-",
    no_telp="-", jenis_tamu="-", nama_asuransi="-",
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
        nopol=nopol, status=status, catatan=catatan, kategori=kategori,
        nama_sa=nama_sa, spk=spk, status_or=status_or, dok=dok,
        no_pkb=no_pkb, no_telp=no_telp, jenis_tamu=jenis_tamu, nama_asuransi=nama_asuransi,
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
        cfg["Preview Foto"] = st.column_config.ImageColumn("Preview Foto", help="Thumbnail foto progress utama")
    if "Foto PKB" in target_df.columns:
        cfg["Foto PKB"] = st.column_config.TextColumn("Link Foto Progress")
    if "Progress (%)" in target_df.columns:
        cfg["Progress (%)"] = st.column_config.ProgressColumn("Progress", format="%d%%", min_value=0, max_value=100)
    if "Nama Asuransi" in target_df.columns:
        cfg["Nama Asuransi"] = st.column_config.TextColumn("Nama Asuransi")
    if "Status SPK Asuransi" in target_df.columns:
        cfg["Status SPK Asuransi"] = st.column_config.TextColumn("Status SPK Asuransi")
    if "Status Pembayaran OR" in target_df.columns:
        cfg["Status Pembayaran OR"] = st.column_config.TextColumn("Status Pembayaran OR")
    if "Kelengkapan Dokumen Asuransi" in target_df.columns:
        cfg["Kelengkapan Dokumen Asuransi"] = st.column_config.TextColumn("Kelengkapan Dokumen Asuransi")
    if "Alasan Selesai" in target_df.columns:
        cfg["Alasan Selesai"] = st.column_config.TextColumn("Alasan Selesai")
    if "Tanggal Selesai" in target_df.columns:
        cfg["Tanggal Selesai"] = st.column_config.TextColumn("Tanggal Selesai")
    if "Sumber Data" in target_df.columns:
        cfg["Sumber Data"] = st.column_config.TextColumn("Sumber")
    if "Manual Updated" in target_df.columns:
        cfg["Manual Updated"] = st.column_config.TextColumn("Update Manual")
    return cfg


def render_vehicle_photo_gallery(row, row_idx, key_prefix="wip"):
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
                    key=f"dl_zip_{key_prefix}_{row_idx}",
                    use_container_width=True,
                )

    cols = st.columns(min(len(urls), 4))
    for i, raw_url in enumerate(urls):
        preview_url = format_cloud_image_url(raw_url)
        direct_dl_url = get_direct_download_url(raw_url)
        photo_stem = build_photo_filename_stem(nopol, status, urutan=i + 1)
        with cols[i % 4]:
            st.image(preview_url, caption=f"{photo_stem}.jpg", use_container_width=True)
            img_bytes, ext, mime = fetch_image_bytes(raw_url)
            if img_bytes:
                st.download_button(
                    label=f"⬇️ Download ({photo_stem}.{ext})",
                    data=img_bytes,
                    file_name=f"{photo_stem}.{ext}",
                    mime=mime,
                    key=f"dl_foto_{key_prefix}_{row_idx}_{i}",
                    use_container_width=True,
                )
            st.markdown(f"[🔗 Buka / Unduh Ukuran Penuh ({i + 1})]({direct_dl_url})")


def render_workflow_reference():
    c_gr, c_br = st.columns(2)
    with c_gr:
        st.markdown("**🛠️ Alur Kerja General Repair (GR)**")
        df_wf_gr = pd.DataFrame([
            {"Urutan": i + 1, "Status": k, "Progress (%)": v, "Keterangan": WORKFLOW_DESC_GR.get(k, "")}
            for i, (k, v) in enumerate(STATUS_PROGRESS_GR.items())
        ])
        st.dataframe(
            df_wf_gr,
            use_container_width=True,
            hide_index=True,
            column_config={"Progress (%)": st.column_config.ProgressColumn("Progress", format="%d%%", min_value=0, max_value=100)},
        )
    with c_br:
        st.markdown("**🔨 Alur Kerja Body Repair (BR)**")
        df_wf_br = pd.DataFrame([
            {"Urutan": i + 1, "Status": k, "Progress (%)": v, "Keterangan": WORKFLOW_DESC_BR.get(k, "")}
            for i, (k, v) in enumerate(STATUS_PROGRESS_BR.items())
        ])
        st.dataframe(
            df_wf_br,
            use_container_width=True,
            hide_index=True,
            column_config={"Progress (%)": st.column_config.ProgressColumn("Progress", format="%d%%", min_value=0, max_value=100)},
        )


def build_vehicle_options(target_df):
    """Menyusun pilihan unik 'No Polisi | No PKB (Kategori)' agar tidak salah pilih saat 1 plat punya 2 PKB."""
    options = []
    meta = {}
    if target_df.empty:
        return options, meta
    for idx, r in target_df.iterrows():
        nopol = clean_cell_value(r.get("No Polisi", "-"), "-")
        pkb = clean_cell_value(r.get("No PKB", "-"), "-")
        cust = clean_cell_value(r.get("Nama Customer", "-"), "-")
        kat = clean_cell_value(r.get("Kategori", "-"), "-")
        label = f"{nopol} | PKB: {pkb} | {cust} ({kat})"
        options.append(label)
        meta[label] = (nopol, pkb, idx)
    return options, meta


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
# 8. SIDEBAR MENU NAVIGASI
# ==========================================
active_page = st.session_state.get("active_page", "semua_wip")

with st.sidebar:
    st.markdown(
        f"<div style='text-align:center;'><img src='{DAIHATSU_LOGO_PNG}' style='width:110px;'></div>",
        unsafe_allow_html=True,
    )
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
        clear_all_data_caches()
        fetch_image_bytes.clear()
        st.rerun()
    if st.button("LOGOUT", use_container_width=True):
        st.session_state["logged_in"] = False
        st.rerun()


# ==========================================
# 9. MEMUAT DATA CLOUD (DATABASE WIP & TAB SELESAI)
# ==========================================
script_url = get_apps_script_url()
selected_tab = st.session_state.get("selected_sheet_tab", TAB_DATABASE)

df, diag_info = load_data(script_url, selected_tab)
df_selesai_tab, diag_selesai = load_selesai_data(script_url)
st.session_state["df_data"] = df

if not df.empty:
    is_done_db = df["Status Pekerjaan"].apply(is_status_done)
    df_wip = df[~is_done_db].copy()
    df_done_in_db = df[is_done_db].copy()
else:
    df_wip = pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"])
    df_done_in_db = pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"])

# Gabungkan tab SELESAI + baris berstatus Selesai yang masih ada di DATABASE (anti-dobel)
if not df_selesai_tab.empty or not df_done_in_db.empty:
    combined_sel = pd.concat(
        [d for d in (df_selesai_tab, df_done_in_db) if not d.empty],
        ignore_index=True,
    )
    df_selesai = standardize_dataframe(combined_sel, deduplicate=True, for_selesai=True)
else:
    df_selesai = pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"])

current_page_meta = PAGE_MAP.get(active_page, PAGES[0])

top_col1, top_col2 = st.columns([3, 1])
with top_col1:
    st.markdown(
        f"<h3 style='display:flex;align-items:center;color:#1b5e20;margin-bottom:4px;'>"
        f"<img src='{DAIHATSU_LOGO_PNG}' style='height:30px;margin-right:12px;'>"
        f"PKB WIP DSO KARAWACI — {current_page_meta['label']}</h3>",
        unsafe_allow_html=True,
    )
with top_col2:
    if active_page != "semua_wip":
        if st.button("⬅️ Kembali ke Semua WIP", use_container_width=True):
            navigate_to("semua_wip")

with st.expander("🧭 Navigasi Halaman Menu", expanded=False):
    nav_cols = st.columns(3)
    for idx_p, p in enumerate(PAGES):
        with nav_cols[idx_p % 3]:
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
def execute_form_logic(selected_nopol, selected_pkb=None):
    if not selected_nopol and not selected_pkb:
        return
    if df.empty and df_selesai.empty:
        st.error("Database kosong atau belum terhubung ke Google Sheets.")
        return

    sel_nopol_key = normalize_nopol_key(selected_nopol)
    sel_pkb_key = normalize_pkb_key(selected_pkb) if selected_pkb else ""

    row = None
    target_tag = "wip"
    target_idx = 0

    if not df_wip.empty:
        if sel_pkb_key:
            m = df_wip[df_wip["No PKB"].apply(normalize_pkb_key) == sel_pkb_key]
            if not m.empty:
                target_idx = m.index[-1]
                row = df_wip.loc[target_idx]
        if row is None and sel_nopol_key:
            m = df_wip[df_wip["No Polisi"].apply(normalize_nopol_key) == sel_nopol_key]
            if not m.empty:
                target_idx = m.index[-1]
                row = df_wip.loc[target_idx]

    if row is None and not df.empty:
        if sel_pkb_key:
            m = df[df["No PKB"].apply(normalize_pkb_key) == sel_pkb_key]
            if not m.empty:
                target_idx = m.index[-1]
                row = df.loc[target_idx]
        if row is None and sel_nopol_key:
            m = df[df["No Polisi"].apply(normalize_nopol_key) == sel_nopol_key]
            if not m.empty:
                target_idx = m.index[-1]
                row = df.loc[target_idx]

    if row is None and not df_selesai.empty:
        if sel_pkb_key:
            m = df_selesai[df_selesai["No PKB"].apply(normalize_pkb_key) == sel_pkb_key]
            if not m.empty:
                target_idx = m.index[-1]
                row = df_selesai.loc[target_idx]
                target_tag = "sel"
        if row is None and sel_nopol_key:
            m = df_selesai[df_selesai["No Polisi"].apply(normalize_nopol_key) == sel_nopol_key]
            if not m.empty:
                target_idx = m.index[-1]
                row = df_selesai.loc[target_idx]
                target_tag = "sel"

    if row is None:
        st.error(f"Kendaraan '{selected_nopol or selected_pkb}' tidak ditemukan di Database.")
        return

    display_nopol = clean_cell_value(row.get("No Polisi", selected_nopol or "-"), "-")
    kat_asli = row.get("Kategori", "General Repair")
    nama_sa = str(row.get("Nama SA", "-"))
    no_pkb = str(row.get("No PKB", "-"))
    sumber_data = clean_cell_value(row.get("Sumber Data", "-"), "-")
    manual_flag = clean_cell_value(row.get("Manual Updated", "-"), "-")
    curr_status = clean_cell_value(row.get("Status Pekerjaan", "-"), fallback="-")
    curr_prog = hitung_progress(kat_asli, curr_status)
    curr_nama_asuransi = clean_cell_value(row.get("Nama Asuransi", "-"), fallback="-")
    curr_spk = clean_cell_value(row.get("Status SPK Asuransi", "-"), fallback="-")
    curr_or = clean_cell_value(row.get("Status Pembayaran OR", "-"), fallback="-")
    curr_dok = clean_cell_value(row.get("Kelengkapan Dokumen Asuransi", "-"), fallback="-")
    target_wa_preview = ", ".join(resolve_sa_wa(nama_sa, kat_asli))

    widget_ns = f"{target_tag}_{sanitize_filename_part(display_nopol)}_{sanitize_filename_part(no_pkb)}_{target_idx}"

    st.success(
        f"**{row.get('Nama Customer', '-')}** | {display_nopol} | No PKB: **{no_pkb}** | "
        f"Kategori: **{kat_asli}** | SA: **{nama_sa}** (WA: `{target_wa_preview}`) | "
        f"{row.get('Tipe Kendaraan', '-')} | Progress: **{curr_prog}%** | "
        f"Sumber: `{sumber_data}` | Terkunci Manual: `{manual_flag}`"
    )

    if kat_asli == "Body Repair":
        st.warning("⚠️ Pekerjaan **Body Repair** wajib melampirkan foto progress terbaru setiap kali melakukan update.")

    with st.container(border=True):
        st.markdown("##### 1. Progress Pekerjaan (Sesuai Alur Kerja)")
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
            text=f"Persentase Progress: {prog_baru}% (Status sebelumnya: {curr_status} — {curr_prog}%)",
        )
        if is_status_done(new_status):
            st.info("ℹ️ Menyimpan status **Selesai (100%)** akan otomatis memindahkan unit ini ke tab **SELESAI** (Riwayat Kendaraan Selesai).")

        st.markdown("---")
        st.markdown(
            "##### 2. Data Asuransi & Administrasi (Body Repair)"
            if kat_asli == "Body Repair"
            else "##### 2. Data Asuransi (Opsional)"
        )
        has_existing_asuransi = any(v != "-" for v in (curr_nama_asuransi, curr_spk, curr_or, curr_dok))
        is_asuransi = st.checkbox(
            "Pelanggan Asuransi",
            value=has_existing_asuransi,
            key=f"chk_asuransi_{widget_ns}",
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
                base_asr_opts, curr_nama_asuransi, insert_before="LAINNYA (Ketik Manual)"
            )
            picked_asuransi = st.selectbox("Nama Asuransi:", asr_opts, index=asr_idx, key=f"sel_asr_{widget_ns}")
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
                new_spk = st.selectbox("Status SPK Asuransi:", spk_opts, index=spk_idx, key=f"sel_spk_{widget_ns}")
            with c2:
                or_opts, or_idx = build_options_and_index(OPSI_PEMBAYARAN_OR, curr_or)
                new_or = st.selectbox("Status Pembayaran OR:", or_opts, index=or_idx, key=f"sel_or_{widget_ns}")
            with c3:
                dok_opts, dok_idx = build_options_and_index(OPSI_DOKUMEN_ASURANSI, curr_dok)
                new_dok = st.selectbox("Kelengkapan Dokumen Asuransi:", dok_opts, index=dok_idx, key=f"sel_dok_{widget_ns}")
        else:
            picked_asuransi = "-"
            manual_asuransi = ""
            new_nama_asuransi, new_spk, new_or, new_dok = "-", "-", "-", "-"
            st.caption("Centang **Pelanggan Asuransi** di atas untuk mengisi data asuransi.")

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
            f"&bull; {ringkasan_asuransi} &bull; <i>Otomatis terkunci di MANUAL_LOCK</i>"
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
                            link = upload_foto_cloud(f, nopol=display_nopol, status=new_status, urutan=idx_f)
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
                        "Progress (%)": str(prog_baru),
                        "Keterangan Lanjutan": new_ket,
                        "Nama Asuransi": new_nama_asuransi,
                        "Status SPK Asuransi": new_spk,
                        "Status Pembayaran OR": new_or,
                        "Kelengkapan Dokumen Asuransi": new_dok,
                        "Tanggal Terakhir Diupdate": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "Foto PKB": foto_final,
                        "Manual Updated": "YA",
                    }

                    with st.spinner("Memperbarui database Google Sheets & mengunci data manual..."):
                        sukses, err_msg, res_json = update_row_in_sheet(display_nopol, updates, no_pkb=no_pkb)

                    if sukses:
                        kirim_urls = new_links if new_links else urls_lama
                        wa_err = send_auto_wa(
                            display_nopol, new_status, new_ket, kat_asli, nama_sa, kirim_urls,
                            new_spk, new_or, new_dok, no_pkb=no_pkb, nama_asuransi=new_nama_asuransi,
                        )
                        for _k_del in (
                            f"sel_status_{widget_ns}", f"chk_asuransi_{widget_ns}",
                            f"sel_asr_{widget_ns}", f"man_asr_{widget_ns}",
                            f"sel_spk_{widget_ns}", f"sel_or_{widget_ns}",
                            f"sel_dok_{widget_ns}", f"ket_{widget_ns}",
                        ):
                            st.session_state.pop(_k_del, None)

                        moved_note = (
                            " & dipindahkan ke Riwayat Kendaraan Selesai (tab SELESAI)"
                            if (res_json and res_json.get("movedToSelesai"))
                            else ""
                        )
                        if wa_err:
                            st.session_state["wa_errors"] = wa_err
                            st.session_state["notif_sukses"] = (
                                f"Database {display_nopol} diperbarui ({new_status} — {prog_baru}%){moved_note}, namun notifikasi WA gagal."
                            )
                        else:
                            st.session_state["notif_sukses"] = (
                                f"Database {display_nopol} diperbarui ({new_status} — {prog_baru}%){moved_note} & terkirim ke WA SA ({nama_sa})!"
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
    opts, meta = build_vehicle_options(df_kat)
    metode = st.radio(
        "Metode:", ["Pilih dari List", "Ketik Manual"], key=f"rad_{kategori_filter}", horizontal=True
    )
    if metode == "Pilih dari List":
        sel_label = st.selectbox("Pilih Kendaraan (No Polisi | No PKB)", [""] + opts, key=f"sel_unit_{kategori_filter}")
        if sel_label:
            nopol_v, pkb_v, _ = meta[sel_label]
            execute_form_logic(nopol_v, selected_pkb=pkb_v)
    else:
        sel_txt = st.text_input("Ketik No Polisi atau No PKB", key=f"txt_nopol_{kategori_filter}").strip().upper()
        if sel_txt:
            execute_form_logic(sel_txt, selected_pkb=sel_txt)


# ==========================================
# 11. RENDER HALAMAN TERSENDIRI SESUAI MENU
# ==========================================
if active_page == "semua_wip":
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Unit WIP", f"{len(df_wip)} Unit")
    gr_count = int((df_wip["Kategori"] == "General Repair").sum()) if not df_wip.empty else 0
    br_count = int((df_wip["Kategori"] == "Body Repair").sum()) if not df_wip.empty else 0
    m2.metric("Antrean GR", f"{gr_count} Unit")
    m3.metric("Antrean BR", f"{br_count} Unit")
    m4.metric("Unit Selesai (Arsip)", f"{len(df_selesai)} Unit")

    with st.expander("📊 Standar Alur Kerja & Bobot Progress (%) — GR & BR", expanded=False):
        render_workflow_reference()

    st.markdown("<hr style='border:1px solid #dcedc8;margin:10px 0 16px 0;'>", unsafe_allow_html=True)

    f1, f2, f3 = st.columns([2, 1, 1])
    with f1:
        cari = st.text_input("Cari No Polisi / Customer / No PKB / Asuransi:").strip().upper()
    with f2:
        f_kat = st.selectbox("Filter Kategori:", ["Semua", "General Repair", "Body Repair"])
    with f3:
        sa_opts = (
            ["Semua"] + sorted([s for s in df_wip["Nama SA"].dropna().unique().tolist() if str(s).strip() not in ["", "-"]])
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

    df_table = prepare_dashboard_df(df_disp, include_preview=True, for_selesai=False)
    st.dataframe(
        df_table.style.map(
            style_umur_pkb,
            subset=["Umur PKB (Hari)"] if "Umur PKB (Hari)" in df_table.columns else [],
        ),
        use_container_width=True,
        hide_index=True,
        column_config=get_col_configs(df_table),
    )

    st.markdown("---")
    st.markdown("#### 🖼️ Preview & Download Foto Progress")
    rows_with_photos = []
    if not df_disp.empty and "Foto PKB" in df_disp.columns:
        for idx, r in df_disp.iterrows():
            urls = extract_photo_urls(r.get("Foto PKB", "-"))
            if urls:
                label = (
                    f"{r.get('No Polisi', '-')} | PKB: {r.get('No PKB', '-')} | "
                    f"{r.get('Nama Customer', '-')} | {r.get('Status Pekerjaan', '-')} ({len(urls)} Foto)"
                )
                rows_with_photos.append((label, idx, r))

    if rows_with_photos:
        p_col1, p_col2 = st.columns([3, 1])
        with p_col1:
            selected_photo_label = st.selectbox(
                f"Pilih Kendaraan Berfoto ({len(rows_with_photos)} Unit):",
                [item[0] for item in rows_with_photos],
                key="sel_preview_foto_wip",
            )
        with p_col2:
            st.markdown("<br>", unsafe_allow_html=True)
            tampilkan_semua_foto = st.checkbox("Tampilkan Semua Unit Berfoto", value=False, key="chk_all_photos_wip")

        if tampilkan_semua_foto:
            for _, idx, r in rows_with_photos:
                with st.container(border=True):
                    render_vehicle_photo_gallery(r, idx, key_prefix="wip")
        else:
            for label, idx, r in rows_with_photos:
                if label == selected_photo_label:
                    with st.container(border=True):
                        render_vehicle_photo_gallery(r, idx, key_prefix="wip")
                    break
    else:
        st.info("Belum ada kendaraan dengan lampiran foto pada hasil filter saat ini.")

    cld_cfg = get_cloudinary_config()
    with st.expander(
        "🔍 Diagnostik Koneksi & Pengaturan Cloud (Cloudinary + Google Sheets)",
        expanded=(df.empty or not cld_cfg["cloud_name"]),
    ):
        st.markdown("##### 1. Pengaturan Penyimpanan Foto Cloudinary")
        c_cld1, c_cld2 = st.columns(2)
        with c_cld1:
            in_cloud_name = st.text_input("Cloudinary Cloud Name *:", value=cld_cfg["cloud_name"])
            in_upload_preset = st.text_input("Upload Preset (Mode Unsigned):", value=cld_cfg["upload_preset"])
            in_folder = st.text_input("Nama Folder Cloudinary:", value=cld_cfg["folder"])
        with c_cld2:
            in_api_key = st.text_input("Cloudinary API Key (Opsional jika Unsigned):", value=cld_cfg["api_key"])
            in_api_secret = st.text_input("Cloudinary API Secret (Opsional jika Unsigned):", value=cld_cfg["api_secret"], type="password")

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
                test_png = (
                    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\xa8\x00\x00"
                    b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
                )
                url_tes, msg_tes = upload_bytes_to_cloudinary(test_png, "tes_koneksi_pkb.png", "image/png")
                if url_tes:
                    st.success(f"Upload Cloudinary Berhasil! Link: {url_tes}")
                else:
                    st.error(f"Upload Cloudinary Gagal: {msg_tes}")

        st.markdown("---")
        st.markdown("##### 2. Diagnostik Koneksi Google Sheets")
        st.write(f"**Tab WIP (`{selected_tab}`):** {diag_info.get('status')} | **{len(df_wip)}** aktif")
        st.write(f"**Tab Arsip (`{TAB_SELESAI}`):** {diag_selesai.get('status')} | **{len(df_selesai_tab)}** arsip")
        st.write(f"**Versi Apps Script Aktif:** `{diag_info.get('version')}` | **Daftar Tab:** `{diag_info.get('all_sheets')}`")
        st.write(f"**Kolom Asli di Sheet:** `{diag_info.get('raw_cols')}`")

        new_url_input = st.text_input("Web App URL Google Apps Script (/exec):", value=get_apps_script_url())
        c_diag1, c_diag2 = st.columns(2)
        with c_diag1:
            if st.button("💾 Terapkan URL & Muat Ulang", use_container_width=True):
                st.session_state["apps_script_url"] = new_url_input.strip()
                clear_all_data_caches()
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
        opts, meta = build_vehicle_options(df_wip)
        t1, t2 = st.tabs(["Pilih dari List", "Cari Manual"])
        with t1:
            sel_label = st.selectbox("Cari Kendaraan (No Polisi | No PKB)", [""] + opts, key="mob_list")
            if sel_label:
                nopol_v, pkb_v, _ = meta[sel_label]
                execute_form_logic(nopol_v, selected_pkb=pkb_v)
        with t2:
            n_man = st.text_input("Ketik No Polisi atau No PKB", key="mob_man").strip().upper()
            if n_man:
                execute_form_logic(n_man, selected_pkb=n_man)

elif active_page == "antrean_gr":
    df_gr_raw = (
        df_wip[df_wip["Kategori"] == "General Repair"]
        if not df_wip.empty
        else pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"])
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
        else pd.DataFrame(columns=list(STANDARD_COLUMNS) + ["Umur PKB (Hari)"])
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
    s1, s2, s3 = st.columns(3)
    s1.metric("Total Unit Selesai", f"{len(df_selesai)} Unit")
    auto_count = (
        int(df_selesai["Alasan Selesai"].astype(str).str.lower().str.contains("auto-arsip|tidak ada di database baru", na=False).sum())
        if not df_selesai.empty
        else 0
    )
    manual_count = max(0, len(df_selesai) - auto_count)
    s2.metric("Selesai Manual", f"{manual_count} Unit")
    s3.metric("Auto-Arsip (DB Baru)", f"{auto_count} Unit")

    fc1, fc2, fc3 = st.columns([2, 1, 1])
    with fc1:
        cari_sel = st.text_input("Cari Unit Selesai (No Polisi / Customer / No PKB / Asuransi):").strip().upper()
    with fc2:
        f_kat_sel = st.selectbox("Filter Kategori:", ["Semua", "General Repair", "Body Repair"], key="f_kat_sel")
    with fc3:
        f_alasan_sel = st.selectbox(
            "Filter Alasan Selesai:",
            ["Semua", "Selesai Manual", "Auto-Arsip (Tidak Ada di DB Baru)"],
            key="f_alasan_sel",
        )

    df_sel_filt = df_selesai.copy()
    if not df_sel_filt.empty:
        if cari_sel:
            mask = (
                df_sel_filt["No Polisi"].astype(str).str.upper().str.contains(cari_sel, na=False)
                | df_sel_filt["Nama Customer"].astype(str).str.upper().str.contains(cari_sel, na=False)
                | df_sel_filt["No PKB"].astype(str).str.upper().str.contains(cari_sel, na=False)
                | df_sel_filt["Nama Asuransi"].astype(str).str.upper().str.contains(cari_sel, na=False)
            )
            df_sel_filt = df_sel_filt[mask]
        if f_kat_sel != "Semua":
            df_sel_filt = df_sel_filt[df_sel_filt["Kategori"] == f_kat_sel]
        if f_alasan_sel == "Auto-Arsip (Tidak Ada di DB Baru)":
            df_sel_filt = df_sel_filt[
                df_sel_filt["Alasan Selesai"].astype(str).str.lower().str.contains("auto-arsip|tidak ada di database baru", na=False)
            ]
        elif f_alasan_sel == "Selesai Manual":
            df_sel_filt = df_sel_filt[
                ~df_sel_filt["Alasan Selesai"].astype(str).str.lower().str.contains("auto-arsip|tidak ada di database baru", na=False)
            ]

    df_selesai_disp = prepare_dashboard_df(df_sel_filt, include_preview=True, for_selesai=True)
    st.dataframe(
        df_selesai_disp,
        use_container_width=True,
        hide_index=True,
        column_config=get_col_configs(df_selesai_disp),
    )

    sel_with_photos = [
        (f"{r.get('No Polisi', '-')} | PKB: {r.get('No PKB', '-')} ({len(extract_photo_urls(r.get('Foto PKB', '-')))} Foto)", idx, r)
        for idx, r in df_sel_filt.iterrows()
        if extract_photo_urls(r.get("Foto PKB", "-"))
    ]
    if sel_with_photos:
        st.markdown("---")
        st.markdown("#### 🖼️ Arsip Foto Unit Selesai")
        pick_sel_photo = st.selectbox("Pilih Unit Selesai Berfoto:", [x[0] for x in sel_with_photos], key="sel_foto_selesai")
        for lbl, idx, r in sel_with_photos:
            if lbl == pick_sel_photo:
                with st.container(border=True):
                    render_vehicle_photo_gallery(r, idx, key_prefix="sel")
                break

elif active_page == "tambah_tamu":
    with st.form("form_input_tamu", clear_on_submit=False):
        c1, c2 = st.columns(2)
        with c1:
            no_pkb_baru = st.text_input("No PKB (Opsional, kosongkan jika belum ada)", value="BELUM ADA").strip().upper()
            nopol_baru = st.text_input("No Polisi *").strip().upper()
            nama_cust_baru = st.text_input("Nama Customer", value="TAMU / NON-PKB").strip().upper()
            no_telp_baru = st.text_input("No Telp / WhatsApp Customer", placeholder="contoh: 081234567890").strip()
            tipe_baru = st.text_input("Tipe Kendaraan *").strip()
            warna_baru = st.text_input("Warna Kendaraan").strip()
        with c2:
            jenis_tamu_pilihan = st.selectbox("Jenis Tamu *", ["GR", "BR", "Tamu", "Lainnya"])
            jenis_tamu_lainnya = st.text_input(
                "Keterangan Jenis Tamu (Jika pilih Lainnya)",
                placeholder="contoh: Klaim Asuransi / Cek Fisik / Ambil Part",
            ).strip()
            opsi_sa = ["- (Tidak Ada / Opsional)"] + list(WA_SA_MAP.keys()) + ["LAINNYA (Ketik Manual)"]
            pilihan_sa = st.selectbox("Pilih SA (Opsional)", opsi_sa)
            sa_manual = st.text_input("Nama SA Manual (Jika pilih LAINNYA)").strip().upper()
            kategori_baru = st.selectbox(
                "Kategori Pekerjaan",
                ["General Repair", "Body Repair"],
                index=1 if jenis_tamu_pilihan == "BR" else 0,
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

            jenis_tamu_final = (
                f"Lainnya ({jenis_tamu_lainnya})"
                if jenis_tamu_pilihan == "Lainnya" and jenis_tamu_lainnya
                else jenis_tamu_pilihan
            )
            no_telp_clean = re.sub(r"[^0-9+]", "", no_telp_baru)
            no_telp_final = no_telp_clean if no_telp_clean else "-"

            if not nopol_baru or not tipe_baru:
                st.error("No Polisi dan Tipe Kendaraan wajib diisi!")
            elif kategori_baru == "Body Repair" and not foto_barus:
                st.error("❌ Pekerjaan Body Repair WAJIB melampirkan foto awal/progress!")
            else:
                status_awal = "Menunggu Pekerjaan" if kategori_baru == "General Repair" else "Antrian Pekerjaan"
                link_fotos = []
                ok_up = True
                if foto_barus:
                    with st.spinner("Mengunggah foto ke Cloudinary..."):
                        for idx_f, f in enumerate(foto_barus, start=1):
                            link = upload_foto_cloud(f, nopol=nopol_baru, status=status_awal, urutan=idx_f)
                            if link:
                                link_fotos.append(link)
                            else:
                                ok_up = False
                                break
                if ok_up:
                    gab_tipe = f"{tipe_baru} ({warna_baru})" if warna_baru else tipe_baru
                    pkb_final = no_pkb_baru if no_pkb_baru else "BELUM ADA"
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    new_data = {
                        "No PKB": pkb_final,
                        "Tipe Kendaraan": gab_tipe,
                        "No Polisi": clean_nopol_display(nopol_baru),
                        "Nama Customer": nama_cust_baru or "TAMU / NON-PKB",
                        "No Telp Customer": no_telp_final,
                        "Jenis Tamu": jenis_tamu_final,
                        "Kategori": kategori_baru,
                        "Status Pekerjaan": status_awal,
                        "Nama SA": nama_sa_final,
                        "Tgl PKB": datetime.now().strftime("%Y-%m-%d"),
                        "Tanggal Terakhir Diupdate": now_str,
                        "Keterangan Lanjutan": catatan_baru or "-",
                        "Foto PKB": ", ".join(link_fotos) if link_fotos else "-",
                        "Status SPK Asuransi": "-",
                        "Status Pembayaran OR": "-",
                        "Kelengkapan Dokumen Asuransi": "-",
                        "Nama Asuransi": "-",
                        "Progress (%)": str(hitung_progress(kategori_baru, status_awal)),
                        "Sumber Data": "MANUAL" if not normalize_pkb_key(pkb_final) else "DATABASE",
                        "Manual Updated": "YA",
                        "Tanggal Selesai": "-",
                        "Alasan Selesai": "-",
                        "Status Sebelum Selesai": "-",
                    }
                    with st.spinner("Menyimpan ke Google Sheets (cek anti-dobel otomatis)..."):
                        sukses, msg_save, res_json = add_row_to_sheet(new_data)
                    if sukses:
                        wa_err = send_auto_wa(
                            nopol_baru, status_awal, catatan_baru or "Unit Tamu Masuk",
                            kategori_baru, nama_sa_final, link_fotos,
                            no_pkb=pkb_final, no_telp=no_telp_final, jenis_tamu=jenis_tamu_final,
                        )
                        if wa_err:
                            st.session_state["wa_errors"] = wa_err
                        merged_info = (
                            " (digabungkan dengan baris aktif yang sudah ada — tidak dobel)"
                            if res_json and res_json.get("mode") == "merged_existing"
                            else ""
                        )
                        info_sa = f" & notifikasi dikirim ke SA {nama_sa_final}" if nama_sa_final != "-" else ""
                        st.session_state["notif_sukses"] = (
                            f"Kendaraan {nopol_baru} ({jenis_tamu_final}) tersimpan{merged_info}{info_sa}!"
                        )
                        st.rerun()
                    else:
                        st.error(f"Gagal menyimpan kendaraan ke Google Sheets: {msg_save}")

    st.markdown("---")
    st.markdown("#### Riwayat Kendaraan Tamu Aktif (Input Manual)")
    df_tamu = (
        df[df.apply(lambda r: is_guest_record(r), axis=1)].copy()
        if not df.empty
        else pd.DataFrame(columns=STANDARD_COLUMNS)
    )
    kolom_tampil = [
        "No PKB", "No Polisi", "Nama Customer", "No Telp Customer", "Jenis Tamu",
        "Tipe Kendaraan", "Nama SA", "Kategori", "Status Pekerjaan", "Progress (%)",
        "Keterangan Lanjutan", "Tgl PKB", "Tanggal Terakhir Diupdate",
    ]
    st.dataframe(
        df_tamu[[c for c in kolom_tampil if c in df_tamu.columns]],
        use_container_width=True,
        hide_index=True,
        column_config=get_col_configs(df_tamu),
    )

elif active_page == "sync_db":
    st.info(
        "**Aturan Sinkronisasi Aman:**\n"
        "- Data yang sudah diupdate manual (**Status Pekerjaan, Keterangan, Foto, Asuransi, SPK, Pembayaran OR, Dokumen, No Telp, Jenis Tamu**) **TIDAK AKAN BERUBAH** saat database baru masuk.\n"
        "- Hanya kolom asal database (**No PKB, Tipe Kendaraan, No Polisi, Nama Customer, Nama SA, Tgl PKB, Kategori bila eksplisit/SA berubah**) yang diperbarui.\n"
        "- **Anti-Dobel:** Duplikat `No PKB` otomatis digabung; unit Tamu (`BELUM ADA`) yang kini terbit PKB resmi dengan `No Polisi` sama otomatis digabung menjadi 1 baris.\n"
        "- **Arsip Otomatis:** Unit berasal dari database lama yang **tidak ada lagi di database baru** otomatis dipindahkan ke tab **`SELESAI`** (Unit Kendaraan Selesai). Unit Tamu tanpa PKB tetap aman di `DATABASE`."
    )

    tab_upload, tab_sheet_imp, tab_maint = st.tabs([
        "📤 Upload File Excel / CSV Baru",
        f"📑 Sinkronkan dari Tab {TAB_IMPORT_DB}",
        "🛠️ Pemulihan & Rapikan Data",
    ])

    with tab_upload:
        up_db = st.file_uploader(
            "Upload Database Baru (.xlsx, .xls, .csv):",
            type=["xlsx", "xls", "csv"],
            key="uploader_db_baru",
        )
        restore_manual_closed = st.checkbox(
            "Pulihkan juga unit yang sebelumnya berstatus 'Selesai Manual' jika No PKB-nya muncul kembali di DB baru",
            value=False,
            key="chk_restore_manual_closed_up",
        )

        if up_db is not None:
            df_inc, parse_info = parse_uploaded_db_file(up_db)
            if df_inc.empty:
                st.error(f"Gagal membaca file database: {parse_info}")
            else:
                st.caption(f"Pembacaan file `{up_db.name}`: **{parse_info}**")
                diff = compute_sync_diff(df_wip, df_selesai, df_inc, restore_manual_closed=restore_manual_closed)

                k1, k2, k3, k4, k5 = st.columns(5)
                k1.metric("🟢 Unit Baru", len(diff["add_new"]))
                k2.metric("🔵 Update Kolom DB", len(diff["update"]))
                k3.metric("🟠 Merge Tamu→PKB", len(diff["merge_guest"]))
                k4.metric("🟣 Pindah ke SELESAI", len(diff["move_selesai"]))
                k5.metric("🟡 Duplikat File Digabung", diff["dup_in_file"])

                if diff["restore"]:
                    st.info(f"↩️ **{len(diff['restore'])}** unit yang sempat Auto-Arsip akan dipulihkan kembali ke `DATABASE` beserta data manual lamanya.")
                if diff["skip_manual_closed"]:
                    st.caption(f"⏭️ {len(diff['skip_manual_closed'])} unit sudah berstatus `Selesai Manual` di tab `SELESAI` sehingga dilewati agar tidak dobel.")
                if diff["guests_kept"]:
                    st.caption(f"👤 {len(diff['guests_kept'])} unit Tamu/Manual tanpa PKB tetap aman di `DATABASE`.")

                with st.expander(f"🟢 Preview Unit Baru ({len(diff['add_new'])})", expanded=False):
                    st.dataframe(pd.DataFrame(diff["add_new"]), use_container_width=True, hide_index=True)
                with st.expander(f"🔵 Preview Update Data DB Saja — Status Manual Terkunci ({len(diff['update'])})", expanded=False):
                    st.dataframe(pd.DataFrame(diff["update"]), use_container_width=True, hide_index=True)
                with st.expander(f"🟠 Preview Unit Tamu Digabung ke PKB Resmi ({len(diff['merge_guest'])})", expanded=False):
                    st.dataframe(pd.DataFrame(diff["merge_guest"]), use_container_width=True, hide_index=True)
                with st.expander(f"🟣 Preview Unit Lama Dipindahkan ke SELESAI ({len(diff['move_selesai'])})", expanded=(len(diff["move_selesai"]) > 0)):
                    st.dataframe(pd.DataFrame(diff["move_selesai"]), use_container_width=True, hide_index=True)
                if diff["restore"]:
                    with st.expander(f"↩️ Preview Unit Dipulihkan dari Auto-Arsip ({len(diff['restore'])})", expanded=False):
                        st.dataframe(pd.DataFrame(diff["restore"]), use_container_width=True, hide_index=True)
                if diff["skip_manual_closed"]:
                    with st.expander(f"⏭️ Preview Dilewati (Sudah Selesai Manual) ({len(diff['skip_manual_closed'])})", expanded=False):
                        st.dataframe(pd.DataFrame(diff["skip_manual_closed"]), use_container_width=True, hide_index=True)

                # Pengaman jika >50% unit DB aktif akan pindah ke SELESAI (cegah salah upload file!)
                high_archive_ratio = (
                    diff["active_db_total"] >= 5
                    and len(diff["move_selesai"]) > 0.5 * diff["active_db_total"]
                )
                allow_sync = True
                if high_archive_ratio:
                    st.warning(
                        f"⚠️ **Peringatan Keamanan:** {len(diff['move_selesai'])} dari {diff['active_db_total']} unit DB aktif "
                        "akan dipindahkan ke `SELESAI` (>50%). Pastikan file yang diunggah adalah **seluruh** database WIP terbaru, bukan sebagian."
                    )
                    allow_sync = st.checkbox(
                        "Saya yakin file ini adalah database WIP terbaru yang lengkap.",
                        value=False,
                        key="chk_confirm_high_archive",
                    )

                if st.button(
                    "🚀 JALANKAN SINKRONISASI KE GOOGLE SHEETS",
                    use_container_width=True,
                    type="primary",
                    disabled=not allow_sync,
                ):
                    with st.spinner("Menjalankan sinkronisasi aman di server Google Apps Script..."):
                        ok_sync, msg_sync, res_sync = sync_database_to_sheet(
                            df_inc, restore_manual_closed=restore_manual_closed
                        )
                    if ok_sync:
                        stats = (res_sync or {}).get("stats", {})
                        st.session_state["notif_sukses"] = (
                            f"✅ Sinkronisasi selesai! Baru: {stats.get('added', 0)}, "
                            f"Update DB (manual terkunci): {stats.get('updated', 0)}, "
                            f"Merge Tamu→PKB: {stats.get('mergedGuest', 0)}, "
                            f"Pulih Auto-Arsip: {stats.get('restored', 0)}, "
                            f"Pindah ke SELESAI: {stats.get('movedToSelesai', 0)}, "
                            f"Duplikat dibersihkan: {stats.get('duplicatesCleaned', 0)}."
                        )
                        st.rerun()
                    else:
                        st.error(f"Gagal sinkronisasi database: {msg_sync}")

    with tab_sheet_imp:
        st.markdown(
            f"Gunakan cara ini jika admin menempel (paste) database baru langsung ke tab **`{TAB_IMPORT_DB}`** di Google Sheets."
        )
        restore_mc_tab = st.checkbox(
            "Pulihkan juga unit yang sebelumnya 'Selesai Manual' jika muncul kembali",
            value=False,
            key="chk_restore_mc_tab",
        )
        c_imp1, c_imp2 = st.columns(2)
        with c_imp1:
            if st.button(f"🔍 Preview Isi Tab {TAB_IMPORT_DB}", use_container_width=True):
                df_imp_raw, diag_imp = _fetch_raw_tab(script_url, TAB_IMPORT_DB, action="get_data")
                if df_imp_raw.empty:
                    st.warning(f"Tab `{TAB_IMPORT_DB}` kosong atau belum berisi data ({diag_imp.get('status')}).")
                else:
                    df_imp_std = standardize_dataframe(df_imp_raw, deduplicate=False, for_selesai=False)
                    diff_imp = compute_sync_diff(df_wip, df_selesai, df_imp_std, restore_manual_closed=restore_mc_tab)
                    st.write(
                        f"**Preview:** Baru `{len(diff_imp['add_new'])}` | Update DB `{len(diff_imp['update'])}` | "
                        f"Merge Tamu `{len(diff_imp['merge_guest'])}` | Pindah SELESAI `{len(diff_imp['move_selesai'])}` | "
                        f"Duplikat File `{diff_imp['dup_in_file']}`"
                    )
                    if diff_imp["move_selesai"]:
                        st.dataframe(pd.DataFrame(diff_imp["move_selesai"]), use_container_width=True, hide_index=True)
        with c_imp2:
            if st.button(f"🚀 Sinkronkan {TAB_IMPORT_DB} → {TAB_DATABASE}", use_container_width=True, type="primary"):
                with st.spinner(f"Menjalankan sinkronisasi dari tab {TAB_IMPORT_DB}..."):
                    ok_i, msg_i, res_i = post_to_apps_script(
                        {
                            "action": "sync_from_import_tab",
                            "importSheet": TAB_IMPORT_DB,
                            "options": {
                                "move_missing_to_selesai": True,
                                "restore_manual_closed": bool(restore_mc_tab),
                                "keep_manual_guest": True,
                            },
                        },
                        timeout=90,
                    )
                if ok_i:
                    clear_all_data_caches()
                    stats = (res_i or {}).get("stats", {})
                    st.session_state["notif_sukses"] = (
                        f"✅ Sinkronisasi tab {TAB_IMPORT_DB} selesai! Baru: {stats.get('added', 0)}, "
                        f"Update DB: {stats.get('updated', 0)}, Merge Tamu: {stats.get('mergedGuest', 0)}, "
                        f"Pindah ke SELESAI: {stats.get('movedToSelesai', 0)}."
                    )
                    st.rerun()
                else:
                    st.error(f"Sinkronisasi dari {TAB_IMPORT_DB} gagal: {msg_i}")

    with tab_maint:
        st.markdown("Gunakan alat ini bila ada admin yang terlanjur **paste langsung** ke tab `DATABASE`, atau untuk merapikan duplikat & bobot persentase lama.")
        c_m1, c_m2, c_m3 = st.columns(3)
        with c_m1:
            if st.button("🛡️ Pulihkan Data Manual (MANUAL_LOCK)", use_container_width=True):
                with st.spinner("Memulihkan data manual dari MANUAL_LOCK..."):
                    ok_r, msg_r, res_r = post_to_apps_script({"action": "restore_manual_lock"}, timeout=60)
                if ok_r:
                    clear_all_data_caches()
                    st.success(msg_r)
                else:
                    st.error(f"Gagal memulihkan data manual: {msg_r}")
        with c_m2:
            if st.button("🧹 Rapikan Duplikat & Hitung Progress (%)", use_container_width=True):
                with st.spinner("Membersihkan duplikat & menyinkronkan persentase alur kerja..."):
                    ok_d, msg_d, _ = post_to_apps_script({"action": "deduplicate_sheet", "sheet": TAB_DATABASE}, timeout=60)
                if ok_d:
                    clear_all_data_caches()
                    st.success(msg_d)
                else:
                    st.error(f"Gagal merapikan duplikat: {msg_d}")
        with c_m3:
            if st.button("📦 Pindahkan Unit 'Selesai' ke Tab SELESAI", use_container_width=True):
                with st.spinner("Memindahkan unit berstatus Selesai ke tab SELESAI..."):
                    ok_a, msg_a, _ = post_to_apps_script({"action": "archive_done"}, timeout=60)
                if ok_a:
                    clear_all_data_caches()
                    st.success(msg_a)
                else:
                    st.error(f"Gagal mengarsipkan unit selesai: {msg_a}")
