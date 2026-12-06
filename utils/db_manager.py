import psycopg2
from psycopg2 import pool
import hashlib
import logging
import os
import streamlit as st
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

logger = logging.getLogger(__name__)


class _DatabaseUnavailable(RuntimeError):
    pass


def _log_database_error(operation, exc):
    # Do not log the DSN, credentials or SQL parameters. Keep useful categories
    # for administrators without forwarding driver messages to the browser.
    message = str(exc).lower()
    if "enotfound" in message or "tenant/user" in message or "tenant or user not found" in message:
        reason = "tenant/user not found (check the project reference and pooler host)"
    elif "password authentication failed" in message:
        reason = "authentication failed"
    elif "timeout" in message or "timed out" in message:
        reason = "connection timed out"
    elif "connection refused" in message:
        reason = "connection refused"
    else:
        reason = "database operation failed"
    logger.error("PostgreSQL %s: %s (%s; SQLSTATE=%s)",
                 operation, reason, type(exc).__name__, getattr(exc, "pgcode", None) or "unknown")

# Veritabanı URL'sini al (.env veya Secrets)
def load_database_url():
    env_url = os.getenv("DATABASE_URL")
    if env_url:
        return env_url
    try:
        return st.secrets.get("DATABASE_URL")
    except Exception:
        return None

DATABASE_URL = load_database_url()
_ASYNC_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mistake-log")
_DIRECT_POOL = None
_DIRECT_POOL_LOCK = Lock()

@st.cache_resource(show_spinner=False)
def _get_connection_pool(database_url):
    return pool.SimpleConnectionPool(
        minconn=1,
        maxconn=10,
        dsn=database_url,
        sslmode='require',
        connect_timeout=10
    )

def get_connection():
    """PostgreSQL veritabanına güvenli bağlantı açar."""
    if not DATABASE_URL:
        logger.error("DATABASE_URL is not configured.")
        return None
    try:
        db_pool = _get_connection_pool(DATABASE_URL)
        conn = db_pool.getconn()
        if conn.closed:
            db_pool.putconn(conn, close=True)
            conn = db_pool.getconn()
        return conn
    except Exception as e:
        _log_database_error("connection", e)
        return None

def release_connection(conn):
    if not conn:
        return
    try:
        _get_connection_pool(DATABASE_URL).putconn(conn)
    except Exception:
        conn.close()

@contextmanager
def db_cursor(commit=False):
    conn = get_connection()
    if not conn:
        yield None
        return

    cursor = conn.cursor()
    try:
        yield cursor
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        release_connection(conn)

@st.cache_resource(show_spinner=False)
def _init_db_once(database_url):
    with db_cursor(commit=True) as c:
        if not c:
            # Streamlit must not cache a failed initialization forever.
            raise _DatabaseUnavailable()
        # Kullanıcılar Tablosu
        c.execute('''
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                email TEXT UNIQUE,
                password TEXT,
                role TEXT
            )
        ''')
        # Hatalar Tablosu
        c.execute('''
            CREATE TABLE IF NOT EXISTS mistakes (
                username TEXT,
                question_id TEXT,
                chapter TEXT,
                mistake_count INTEGER DEFAULT 1,
                FOREIGN KEY(username) REFERENCES users(username)
            )
        ''')
        # Mevcut veriye dokunmadan sık kullanılan sorguları hızlandırır.
        c.execute('CREATE INDEX IF NOT EXISTS idx_mistakes_username ON mistakes(username)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_mistakes_username_question ON mistakes(username, question_id)')
        return True

def init_db():
    """Tabloları oluşturur (Eğer yoksa)."""
    if not DATABASE_URL:
        logger.error("DATABASE_URL is not configured.")
        return False
    try:
        return _init_db_once(DATABASE_URL)
    except _DatabaseUnavailable:
        return False
    except Exception as e:
        _log_database_error("initialization", e)
        return False

# --- GÜVENLİK (HASHING) ---
def make_hash(password):
    return hashlib.sha256(str.encode(password)).hexdigest()

def check_hashes(password, hashed_text):
    if make_hash(password) == hashed_text:
        return hashed_text
    return False

# --- KULLANICI İŞLEMLERİ ---
def add_user(username, email, password):
    # Şifre Uzunluk Kontrolü
    if len(password) < 6:
        return "pass_len_error"

    try:
        with db_cursor(commit=True) as c:
            if not c:
                return "db_error"

            # Kullanıcı Adı Var mı?
            c.execute('SELECT 1 FROM users WHERE username = %s', (username,))
            if c.fetchone():
                return "user_exist_error"

            # Email Var mı?
            c.execute('SELECT 1 FROM users WHERE email = %s', (email,))
            if c.fetchone():
                return "email_exist_error"

            # Kayıt
            hashed_pw = make_hash(password)
            # İlk kullanıcı 'admin' olsun, diğerleri 'user'
            c.execute('SELECT count(*) FROM users')
            count = c.fetchone()[0]
            role = 'admin' if count == 0 else 'user'

            c.execute('INSERT INTO users (username, email, password, role) VALUES (%s, %s, %s, %s)',
                      (username, email, hashed_pw, role))
        return "success"
    except Exception as e:
        _log_database_error("registration", e)
        return "db_error"

def login_user(username, password):
    try:
        with db_cursor() as c:
            if not c:
                return None
            c.execute('SELECT password, role FROM users WHERE username = %s', (username,))
            data = c.fetchone()
    except Exception:
        return None

    if data:
        stored_hash, role = data
        if check_hashes(password, stored_hash):
            return role
    return None

def get_all_users():
    try:
        with db_cursor() as c:
            if not c:
                return []
            c.execute('SELECT username FROM users ORDER BY username')
            data = c.fetchall()
    except Exception:
        return []
    return [user[0] for user in data]

def admin_reset_password(username, new_password):
    new_hash = make_hash(new_password)
    with db_cursor(commit=True) as c:
        if not c:
            return
        c.execute('UPDATE users SET password = %s WHERE username = %s', (new_hash, username))

# --- ŞİFRE SIFIRLAMA ---
def set_reset_code(email):
    """Basitçe 6 haneli kod üretir ve geçici olarak hafızada tutar (Redis yoksa)."""
    # Not: Gerçek prodüksiyonda bu kodları da DB'de tutmak daha iyidir ama şimdilik session state yeterli.
    import random
    code = str(random.randint(100000, 999999))
    
    # Kullanıcı var mı kontrol et
    with db_cursor() as c:
        if not c:
            return None
        c.execute('SELECT username FROM users WHERE email = %s', (email,))
        user = c.fetchone()
    
    if user:
        # Streamlit session state kullanarak geçici tutuyoruz
        if 'reset_codes' not in st.session_state: st.session_state.reset_codes = {}
        st.session_state.reset_codes[email] = code
        return code
    return None

def verify_reset_code(email, code):
    if 'reset_codes' in st.session_state and email in st.session_state.reset_codes:
        if st.session_state.reset_codes[email] == code:
            return True
    return False

def reset_password_with_code(email, new_password):
    new_hash = make_hash(new_password)
    with db_cursor(commit=True) as c:
        if not c:
            return
        c.execute('UPDATE users SET password = %s WHERE email = %s', (new_hash, email))
    
    # Kodu temizle
    if 'reset_codes' in st.session_state:
        del st.session_state.reset_codes[email]

# --- HATA ANALİZİ ---
def log_mistake(username, question_id, chapter):
    with db_cursor(commit=True) as c:
        if not c:
            return

        # Önce UPDATE deneyerek SELECT turunu azaltıyoruz.
        c.execute('''
            UPDATE mistakes
               SET mistake_count = mistake_count + 1,
                   chapter = %s
             WHERE username = %s AND question_id = %s
        ''', (chapter, username, question_id))

        if c.rowcount == 0:
            c.execute('''
                INSERT INTO mistakes (username, question_id, chapter)
                VALUES (%s, %s, %s)
            ''', (username, question_id, chapter))

def _get_direct_pool():
    global _DIRECT_POOL
    if not DATABASE_URL:
        return None
    with _DIRECT_POOL_LOCK:
        if _DIRECT_POOL is None:
            _DIRECT_POOL = pool.SimpleConnectionPool(
                minconn=1,
                maxconn=3,
                dsn=DATABASE_URL,
                sslmode='require',
                connect_timeout=10
            )
        return _DIRECT_POOL

def _log_mistake_direct(username, question_id, chapter):
    direct_pool = _get_direct_pool()
    if not direct_pool:
        return

    conn = direct_pool.getconn()
    try:
        with conn.cursor() as c:
            c.execute('''
                UPDATE mistakes
                   SET mistake_count = mistake_count + 1,
                       chapter = %s
                 WHERE username = %s AND question_id = %s
            ''', (chapter, username, question_id))

            if c.rowcount == 0:
                c.execute('''
                    INSERT INTO mistakes (username, question_id, chapter)
                    VALUES (%s, %s, %s)
                ''', (username, question_id, chapter))
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        direct_pool.putconn(conn)

def log_mistake_async(username, question_id, chapter):
    _ASYNC_EXECUTOR.submit(_log_mistake_direct, username, question_id, chapter)

def get_mistakes(username):
    try:
        with db_cursor() as c:
            if not c:
                return []
            c.execute('''
                SELECT question_id, MAX(chapter) AS chapter, SUM(mistake_count) AS mistake_count
                  FROM mistakes
                 WHERE username = %s
                 GROUP BY question_id
                 ORDER BY MAX(chapter), question_id
            ''', (username,))
            return c.fetchall()
    except Exception:
        return []

def remove_mistake(username, question_id):
    with db_cursor(commit=True) as c:
        if not c:
            return
        c.execute('DELETE FROM mistakes WHERE username = %s AND question_id = %s', (username, question_id))
