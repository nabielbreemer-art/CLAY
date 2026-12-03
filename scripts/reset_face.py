"""
Hapus data wajah terdaftar (lupa/rusak/ganti total):
    python scripts/reset_face.py
Setelah itu buka CLAY lagi dan daftarkan wajah dari awal.
Siapa pun yang punya akses ke folder ini bisa menjalankannya -- itu
sebabnya folder CLAY sebaiknya hanya ada di akun Windows milikmu.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src import face_auth
face_auth.delete_enrollment(); face_auth.reset_lockout()
print("Data wajah dihapus. Buka CLAY untuk mendaftarkan wajah baru.")
