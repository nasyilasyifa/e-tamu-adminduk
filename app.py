
import os
from functools import wraps
from datetime import date, timedelta

from flask import Flask, render_template, request, redirect, url_for, flash, session
import mysql.connector
from mysql.connector import Error
from werkzeug.security import generate_password_hash, check_password_hash


app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "ganti-secret-key-untuk-produksi")

DB_NAME = os.getenv("DB_NAME", "e_tamu_adminduk")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": DB_NAME,
    "charset": "utf8mb4",
}


# =====================================================
# KONEKSI DATABASE
# =====================================================

def get_connection(with_db=True):
    config = DB_CONFIG.copy()
    if not with_db:
        config.pop("database", None)
    return mysql.connector.connect(**config)


def query_db(sql, params=(), one=False):
    conn = get_connection()
    cur = None
    try:
        cur = conn.cursor(dictionary=True, buffered=True)
        cur.execute(sql, params)
        if one:
            return cur.fetchone()
        return cur.fetchall()
    finally:
        if cur is not None:
            cur.close()
        conn.close()


def execute_db(sql, params=()):
    conn = get_connection()
    cur = None
    try:
        cur = conn.cursor(buffered=True)
        cur.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    except Exception:
        conn.rollback()
        raise
    finally:
        if cur is not None:
            cur.close()
        conn.close()


# =====================================================
# MEMBUAT DATABASE DAN TABEL
# =====================================================

def init_db():

    conn = get_connection(with_db=False)
    cur = None

    try:
        cur = conn.cursor(buffered=True)

        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )

        conn.commit()

    finally:
        if cur:
            cur.close()
        conn.close()

    conn = get_connection()
    cur = None

    try:
        cur = conn.cursor(buffered=True)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS masyarakat (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(50) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS admin (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(80) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS tamu (
                id INT AUTO_INCREMENT PRIMARY KEY,
                nama VARCHAR(150) NOT NULL,
                jenis_dokumen VARCHAR(80) NOT NULL,
                nomor_dokumen VARCHAR(100) DEFAULT '',
                tanggal DATE NOT NULL,
                keperluan VARCHAR(255) DEFAULT '',
                masyarakat_id INT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

        cur.execute("SHOW COLUMNS FROM tamu LIKE 'masyarakat_id'")

        if cur.fetchone() is None:
            cur.execute(
                "ALTER TABLE tamu ADD COLUMN masyarakat_id INT NULL"
            )

        cur.execute("""
            SHOW INDEX FROM tamu
            WHERE Key_name = 'idx_tamu_masyarakat'
        """)

        if cur.fetchone() is None:
            cur.execute("""
                CREATE INDEX idx_tamu_masyarakat
                ON tamu (masyarakat_id)
            """)

        cur.execute(
            "SELECT id FROM admin WHERE username=%s",
            ("admin",)
        )

        if cur.fetchone() is None:
            cur.execute(
                """
                INSERT INTO admin (username, password_hash)
                VALUES (%s, %s)
                """,
                ("admin", generate_password_hash("admin123"))
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        if cur:
            cur.close()
        conn.close()


# =====================================================
# HAK AKSES
# =====================================================

def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):

        if not session.get("admin_id"):
            flash("Silakan login sebagai admin.", "warning")
            return redirect(url_for("login"))

        return view(*args, **kwargs)

    return wrapped


def masyarakat_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):

        if not session.get("masyarakat_id"):
            flash("Silakan login sebagai user.", "warning")
            return redirect(url_for("login_masyarakat"))

        return view(*args, **kwargs)

    return wrapped


def dashboard_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):

        if not session.get("admin_id") and not session.get("masyarakat_id"):
            flash("Silakan login terlebih dahulu.", "warning")
            return redirect(url_for("index"))

        return view(*args, **kwargs)

    return wrapped

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/dashboard")
@dashboard_required
def dashboard():

    is_admin = bool(session.get("admin_id"))

    if is_admin:
        kondisi = ""
        params = ()
        role = "admin"
        username = session.get("username", "Admin")

    else:
        kondisi = " WHERE masyarakat_id=%s "
        params = (session["masyarakat_id"],)
        role = "user"
        username = session.get("masyarakat_username", "User")

    total = query_db(
        "SELECT COUNT(*) AS n FROM tamu" + kondisi,
        params,
        one=True
    )["n"]

    today_count = query_db(
        """
        SELECT COUNT(*) AS n FROM tamu
        WHERE tanggal=%s
        """ + (
            " AND masyarakat_id=%s" if not is_admin else ""
        ),
        (date.today(),) + (
            (session["masyarakat_id"],) if not is_admin else ()
        ),
        one=True
    )["n"]

    month_count = query_db(
        """
        SELECT COUNT(*) AS n FROM tamu
        WHERE YEAR(tanggal)=YEAR(CURDATE())
        AND MONTH(tanggal)=MONTH(CURDATE())
        """ + (
            " AND masyarakat_id=%s" if not is_admin else ""
        ),
        (session["masyarakat_id"],) if not is_admin else (),
        one=True
    )["n"]

    year_count = query_db(
        """
        SELECT COUNT(*) AS n FROM tamu
        WHERE YEAR(tanggal)=YEAR(CURDATE())
        """ + (
            " AND masyarakat_id=%s" if not is_admin else ""
        ),
        (session["masyarakat_id"],) if not is_admin else (),
        one=True
    )["n"]

    latest = query_db(
        "SELECT * FROM tamu" + kondisi +
        " ORDER BY id DESC LIMIT 5",
        params
    )

    per_jenis = query_db(
        """
        SELECT jenis_dokumen, COUNT(*) AS jumlah
        FROM tamu
        """ + kondisi +
        " GROUP BY jenis_dokumen",
        params
    )

    labels = [row["jenis_dokumen"] for row in per_jenis]
    values = [row["jumlah"] for row in per_jenis]

    tanggal_awal = date.today() - timedelta(days=6)
    tanggal_akhir = date.today()

    data_harian = query_db(
        """
        SELECT tanggal, COUNT(*) AS jumlah
        FROM tamu
        WHERE tanggal BETWEEN %s AND %s
        """ + (
            " AND masyarakat_id=%s" if not is_admin else ""
        ) +
        " GROUP BY tanggal ORDER BY tanggal",
        (tanggal_awal, tanggal_akhir) + (
            (session["masyarakat_id"],) if not is_admin else ()
        )
    )

    jumlah_per_hari = {
        row["tanggal"]: row["jumlah"]
        for row in data_harian
    }

    visitor_labels = []
    visitor_values = []

    for i in range(7):
        tanggal = tanggal_awal + timedelta(days=i)

        visitor_labels.append(tanggal.strftime("%d/%m"))
        visitor_values.append(jumlah_per_hari.get(tanggal, 0))

    return render_template(
        "dashboard.html",
        total=total,
        today_count=today_count,
        month_count=month_count,
        year_count=year_count,
        latest=latest,
        labels=labels,
        values=values,
        visitor_labels=visitor_labels,
        visitor_values=visitor_values,
        role=role,
        username=username
    )

@app.route("/isi-data", methods=["GET", "POST"])
@masyarakat_required
def isi_data():

    if request.method == "POST":

        nama = request.form.get("nama", "").strip()
        jenis = request.form.get("jenis_dokumen", "").strip()
        nomor = request.form.get("nomor_dokumen", "").strip()
        keperluan = request.form.get("keperluan", "").strip()

        if not nama or not jenis:
            flash("Nama dan jenis dokumen wajib diisi.", "danger")
            return redirect(url_for("isi_data"))

        execute_db(
            """
            INSERT INTO tamu
            (nama, jenis_dokumen, nomor_dokumen,
            tanggal, keperluan, masyarakat_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                nama,
                jenis,
                nomor,
                date.today(),
                keperluan,
                session["masyarakat_id"]
            )
        )

        flash("Data buku tamu kamu berhasil dikirim!", "success")
        return redirect(url_for("dashboard"))

    return render_template("isi_data.html")



@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        admin = query_db(
            "SELECT * FROM admin WHERE username=%s",
            (username,),
            one=True
        )

        if admin and check_password_hash(
            admin["password_hash"], password
        ):

            session.clear()

            session["admin_id"] = admin["id"]
            session["username"] = admin["username"]

            flash("Selamat datang, Admin.", "success")

            return redirect(url_for("dashboard"))

        flash("Username atau password salah.", "danger")

    return render_template("login.html")


# =====================================================
# PENDAFTARAN USER
# =====================================================

@app.route("/daftar-masyarakat", methods=["GET", "POST"])
def daftar_masyarakat():

    error = None

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            error = "Username dan password wajib diisi."

        elif len(password) < 8:
            error = "Password minimal 8 karakter."

        else:

            akun = query_db(
                "SELECT id FROM masyarakat WHERE username=%s",
                (username,),
                one=True
            )

            if akun:
                error = "Username sudah digunakan."

            else:

                execute_db(
                    """
                    INSERT INTO masyarakat
                    (username, password_hash)
                    VALUES (%s, %s)
                    """,
                    (username, generate_password_hash(password))
                )

                flash("Pendaftaran berhasil. Silakan login.", "success")

                return redirect(url_for("login_masyarakat"))

    return render_template("daftar_masyarakat.html", error=error)


# =====================================================
# LOGIN USER
# =====================================================

@app.route("/login-masyarakat", methods=["GET", "POST"])
def login_masyarakat():

    error = None

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        akun = query_db(
            "SELECT * FROM masyarakat WHERE username=%s",
            (username,),
            one=True
        )

        if akun and check_password_hash(
            akun["password_hash"], password
        ):

            session.clear()

            session["masyarakat_id"] = akun["id"]
            session["masyarakat_username"] = akun["username"]

            flash("Login berhasil.", "success")

            return redirect(url_for("dashboard"))

        error = "Username atau password salah."

    return render_template("login_masyarakat.html", error=error)


# =====================================================
# ADMIN MELIHAT SELURUH DATA
# =====================================================

@app.route("/data-tamu")
@admin_required
def data_tamu():

    q = request.args.get("q", "").strip()
    jenis = request.args.get("jenis", "").strip()

    sql = "SELECT * FROM tamu WHERE 1=1"
    params = []

    if q:
        sql += " AND (nama LIKE %s OR nomor_dokumen LIKE %s)"
        params.extend([f"%{q}%", f"%{q}%"])

    if jenis:
        sql += " AND jenis_dokumen=%s"
        params.append(jenis)

    sql += " ORDER BY id DESC"

    data = query_db(sql, tuple(params))

    return render_template(
        "data_tamu.html",
        data=data,
        q=q,
        jenis=jenis
    )


# =====================================================
# LAPORAN ADMIN
# =====================================================

@app.route("/laporan")
@admin_required
def laporan():

    mulai = request.args.get(
        "mulai",
        date.today().replace(day=1).isoformat()
    )

    akhir = request.args.get(
        "akhir",
        date.today().isoformat()
    )

    rows = query_db(
        """
        SELECT * FROM tamu
        WHERE tanggal BETWEEN %s AND %s
        ORDER BY tanggal DESC, id DESC
        """,
        (mulai, akhir)
    )

    per_jenis = query_db(
        """
        SELECT jenis_dokumen, COUNT(*) AS jumlah
        FROM tamu
        WHERE tanggal BETWEEN %s AND %s
        GROUP BY jenis_dokumen
        """,
        (mulai, akhir)
    )

    labels = [row["jenis_dokumen"] for row in per_jenis]
    values = [row["jumlah"] for row in per_jenis]

    return render_template(
        "laporan.html",
        rows=rows,
        total=len(rows),
        mulai=mulai,
        akhir=akhir,
        labels=labels,
        values=values
    )


# =====================================================
# USER MELIHAT DATA MILIK SENDIRI
# =====================================================

@app.route("/data-saya")
@masyarakat_required
def data_saya():

    data = query_db(
        """
        SELECT * FROM tamu
        WHERE masyarakat_id=%s
        ORDER BY id DESC
        """,
        (session["masyarakat_id"],)
    )

    return render_template("data_saya.html", data=data)


# =====================================================
# USER EDIT DATA MILIK SENDIRI
# =====================================================

@app.route("/edit-data-saya/<int:id>", methods=["GET", "POST"])
@masyarakat_required
def edit_data_saya(id):

    tamu = query_db(
        """
        SELECT * FROM tamu
        WHERE id=%s AND masyarakat_id=%s
        """,
        (id, session["masyarakat_id"]),
        one=True
    )

    if not tamu:
        flash("Data tidak ditemukan atau bukan milik kamu.", "danger")
        return redirect(url_for("data_saya"))

    if request.method == "POST":

        nama = request.form.get("nama", "").strip()
        jenis = request.form.get("jenis_dokumen", "").strip()
        nomor = request.form.get("nomor_dokumen", "").strip()
        tanggal = request.form.get("tanggal", "").strip()
        keperluan = request.form.get("keperluan", "").strip()

        if not nama or not jenis or not tanggal:
            flash("Nama, jenis dokumen, dan tanggal wajib diisi.", "danger")
            return redirect(url_for("edit_data_saya", id=id))

        execute_db(
            """
            UPDATE tamu
            SET nama=%s,
                jenis_dokumen=%s,
                nomor_dokumen=%s,
                tanggal=%s,
                keperluan=%s
            WHERE id=%s AND masyarakat_id=%s
            """,
            (
                nama,
                jenis,
                nomor,
                tanggal,
                keperluan,
                id,
                session["masyarakat_id"]
            )
        )

        flash("Data berhasil diperbarui.", "success")

        return redirect(url_for("data_saya"))

    return render_template("edit_data_saya.html", tamu=tamu)


# =====================================================
# USER HAPUS DATA MILIK SENDIRI
# =====================================================

@app.route("/hapus-data-saya/<int:id>", methods=["POST"])
@masyarakat_required
def hapus_data_saya(id):

    tamu = query_db(
        """
        SELECT id FROM tamu
        WHERE id=%s AND masyarakat_id=%s
        """,
        (id, session["masyarakat_id"]),
        one=True
    )

    if not tamu:
        flash("Data tidak ditemukan atau bukan milik kamu.", "danger")
        return redirect(url_for("data_saya"))

    execute_db(
        """
        DELETE FROM tamu
        WHERE id=%s AND masyarakat_id=%s
        """,
        (id, session["masyarakat_id"])
    )

    flash("Data berhasil dihapus.", "success")

    return redirect(url_for("data_saya"))


# =====================================================
# ROUTE EDIT DAN HAPUS ADMIN DINONAKTIFKAN
# =====================================================

@app.route("/edit/<int:id>", methods=["GET", "POST"])
@admin_required
def edit_tamu(id):

    flash("Admin hanya memiliki akses melihat dan merekap data.", "warning")
    return redirect(url_for("data_tamu"))


@app.route("/konfirmasi-hapus/<int:id>")
@admin_required
def konfirmasi_hapus(id):

    flash("Admin tidak memiliki izin menghapus data.", "warning")
    return redirect(url_for("data_tamu"))


@app.route("/hapus/<int:id>", methods=["POST"])
@admin_required
def hapus_tamu(id):

    flash("Admin tidak memiliki izin menghapus data.", "warning")
    return redirect(url_for("data_tamu"))



# =====================================================
# LOGOUT ADMIN
# =====================================================

@app.route("/logout")
def logout():

    session.clear()

    flash("Kamu berhasil keluar dari akun admin.", "success")

    return redirect(url_for("index"))


# =====================================================
# LOGOUT USER / MASYARAKAT
# =====================================================

@app.route("/logout-masyarakat")
def logout_masyarakat():

    session.clear()

    flash("Kamu berhasil keluar dari akun.", "success")

    return redirect(url_for("index"))



# =====================================================
# INIT DATABASE
# =====================================================

@app.cli.command("init-db")
def init_db_command():

    init_db()

    print("Database dan akun admin berhasil disiapkan.")


# =====================================================
# MENJALANKAN APLIKASI
# =====================================================

if __name__ == "__main__":

    try:
        init_db()

        print("Database siap.")
        print("Login admin awal: admin / admin123")

    except Error as error:

        print("Gagal menghubungkan atau menyiapkan MySQL:", error)
        print("Periksa MySQL dan konfigurasi database.")

    app.run(debug=True)
