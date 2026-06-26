"""
backend/app.py — Кинотеатр (вариант 9)
Стек: Flask, Flask-CORS, Flask-Caching, Flask-Compress, PyMySQL, Werkzeug
"""

from flask import Flask, request, jsonify, send_from_directory
from flask_caching import Cache
from flask_compress import Compress
from flask_cors import CORS
import pymysql
import pymysql.cursors
import werkzeug.security as ws
import os, datetime

# ─── Инициализация ─────────────────────────────────────────────────────────────
app = Flask(__name__, static_folder='../frontend', static_url_path='')
CORS(app)
Compress(app)   # gzip ответов

cache = Cache(config={
    "CACHE_TYPE": "SimpleCache",
    "CACHE_DEFAULT_TIMEOUT": 300
})
cache.init_app(app)

DB_CONFIG = {
    "host":     os.getenv("DB_HOST",     "127.0.0.1"),
    "user":     os.getenv("DB_USER",     "root"),
    "password": os.getenv("DB_PASSWORD", "12345678"),
    "database": os.getenv("DB_NAME",     "korochki"),
    "charset":  "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
}

# ─── Утилиты ───────────────────────────────────────────────────────────────────
def db_fetch_all(sql, params=()):
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

def db_fetch_one(sql, params=()):
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()

def db_execute(sql, params=()):
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            conn.commit()
            return cur.lastrowid

def current_user_id():
    """Простая stateless-аутентификация через заголовок X-User-Id."""
    uid = request.headers.get("X-User-Id")
    return int(uid) if uid and uid.isdigit() else None

def require_auth():
    uid = current_user_id()
    if not uid:
        return None, jsonify(error="Unauthorized"), 401
    user = db_fetch_one("SELECT id, login, role_id FROM users WHERE id=%s", (uid,))
    if not user:
        return None, jsonify(error="User not found"), 404
    return user, None, None

# ─── Статика ───────────────────────────────────────────────────────────────────
@app.route('/')
def index():
    return send_from_directory(app.static_folder, 'login.html')

@app.route('/<path:path>')
def static_files(path):
    return send_from_directory(app.static_folder, path)

# ─── AUTH ──────────────────────────────────────────────────────────────────────
@app.post('/api/register')
def register():
    data = request.get_json(force=True) or {}
    login    = (data.get('login') or '').strip()
    password = (data.get('password') or '').strip()
    email    = (data.get('email') or '').strip() or None

    if len(login) < 3 or len(password) < 8:
        return jsonify(error="Логин ≥ 3 симв., пароль ≥ 8 симв."), 422

    if db_fetch_one("SELECT id FROM users WHERE login=%s", (login,)):
        return jsonify(error="Логин занят"), 409

    hashed = ws.generate_password_hash(password)
    uid = db_execute(
        "INSERT INTO users (login, password, email) VALUES (%s,%s,%s)",
        (login, hashed, email)
    )
    return jsonify(ok=True, user_id=uid), 201


@app.post('/api/login')
def login():
    data = request.get_json(force=True) or {}
    login    = (data.get('login') or '').strip()
    password = (data.get('password') or '').strip()

    user = db_fetch_one(
        "SELECT id, login, password, role_id FROM users WHERE login=%s",
        (login,)
    )
    if not user or not ws.check_password_hash(user['password'], password):
        return jsonify(error="Неверный логин или пароль"), 401

    return jsonify(ok=True, user_id=user['id'],
                   login=user['login'], role_id=user['role_id'])

# ─── ФИЛЬМЫ (кэш 600 с) ────────────────────────────────────────────────────────
@app.get('/api/movies')
@cache.cached(timeout=600, query_string=True)
def movies():
    rows = db_fetch_all(
        "SELECT id, title, genre, duration, rating, poster_url, description "
        "FROM movies WHERE is_active=1 ORDER BY title"
    )
    return jsonify(rows)

# ─── СЕАНСЫ ────────────────────────────────────────────────────────────────────
@app.get('/api/sessions')
@cache.cached(timeout=120, query_string=True)
def sessions_list():
    """
    Список сеансов.
    Параметры: ?movie_id=  &date=YYYY-MM-DD  &page=  &per_page=
    Использует INDEX(start_at, hall_id).
    """
    movie_id = request.args.get('movie_id')
    date_str = request.args.get('date')
    page     = max(int(request.args.get('page',     1)),  1)
    per_page = min(int(request.args.get('per_page', 20)), 100)
    offset   = (page - 1) * per_page

    sql = """
        SELECT s.id, s.start_at, s.price, s.is_active,
               m.title AS movie_title, m.genre, m.duration, m.rating, m.poster_url,
               h.name  AS hall_name, h.rows_count, h.cols_count
        FROM sessions s
        JOIN movies m ON m.id = s.movie_id
        JOIN halls  h ON h.id = s.hall_id
        WHERE s.start_at >= NOW() AND s.is_active=1
    """
    params = []

    if movie_id:
        sql += " AND s.movie_id = %s"
        params.append(int(movie_id))
    if date_str:
        sql += " AND DATE(s.start_at) = %s"
        params.append(date_str)

    sql += " ORDER BY s.start_at, s.hall_id LIMIT %s OFFSET %s"
    params += [per_page, offset]

    rows = db_fetch_all(sql, params)

    # Сериализация datetime
    for r in rows:
        if isinstance(r.get('start_at'), datetime.datetime):
            r['start_at'] = r['start_at'].isoformat()

    return jsonify(items=rows, page=page, per_page=per_page)


@app.get('/api/sessions/<int:sid>')
@cache.cached(timeout=60)
def session_detail(sid):
    row = db_fetch_one("""
        SELECT s.id, s.start_at, s.price,
               m.title, m.genre, m.duration, m.rating, m.description, m.poster_url,
               h.name AS hall_name, h.rows_count, h.cols_count, h.id AS hall_id
        FROM sessions s
        JOIN movies m ON m.id = s.movie_id
        JOIN halls  h ON h.id = s.hall_id
        WHERE s.id=%s
    """, (sid,))
    if not row:
        return jsonify(error="Сеанс не найден"), 404
    if isinstance(row.get('start_at'), datetime.datetime):
        row['start_at'] = row['start_at'].isoformat()
    return jsonify(row)


@app.get('/api/sessions/<int:sid>/seats')
def session_seats(sid):
    """Занятые места для SVG-схемы зала."""
    taken = db_fetch_all(
        "SELECT seat_row, seat_col FROM applications "
        "WHERE session_id=%s AND status_id IN (1,2)",
        (sid,)
    )
    return jsonify(taken)

# ─── БРОНИРОВАНИЯ ──────────────────────────────────────────────────────────────
@app.get('/api/applications/my')
def my_applications():
    user, err, code = require_auth()
    if err:
        return err, code

    page     = max(int(request.args.get('page',     1)),  1)
    per_page = min(int(request.args.get('per_page', 20)), 100)
    offset   = (page - 1) * per_page

    rows = db_fetch_all("""
        SELECT a.id, a.seat_row, a.seat_col, a.created_at,
               s.start_at, s.price,
               m.title AS movie_title,
               h.name  AS hall_name,
               st.name AS status
        FROM applications a
        JOIN sessions s           ON s.id  = a.session_id
        JOIN movies   m           ON m.id  = s.movie_id
        JOIN halls    h           ON h.id  = s.hall_id
        JOIN application_statuses st ON st.id = a.status_id
        WHERE a.user_id = %s
        ORDER BY a.created_at DESC
        LIMIT %s OFFSET %s
    """, (user['id'], per_page, offset))

    for r in rows:
        for key in ('created_at', 'start_at'):
            if isinstance(r.get(key), datetime.datetime):
                r[key] = r[key].isoformat()

    return jsonify(items=rows, page=page, per_page=per_page)


@app.post('/api/applications')
def create_application():
    user, err, code = require_auth()
    if err:
        return err, code

    data       = request.get_json(force=True) or {}
    session_id = data.get('session_id')
    seat_row   = data.get('seat_row')
    seat_col   = data.get('seat_col')

    if not all([session_id, seat_row, seat_col]):
        return jsonify(error="Не указан сеанс или место"), 422

    # Проверка: место не занято
    existing = db_fetch_one(
        "SELECT id FROM applications WHERE session_id=%s AND seat_row=%s AND seat_col=%s "
        "AND status_id IN (1,2)",
        (session_id, seat_row, seat_col)
    )
    if existing:
        return jsonify(error="Место уже занято"), 409

    aid = db_execute(
        "INSERT INTO applications (user_id, session_id, seat_row, seat_col) "
        "VALUES (%s,%s,%s,%s)",
        (user['id'], session_id, seat_row, seat_col)
    )

    # Инвалидация кэша сеанса
    cache.delete(f'view//api/sessions/{session_id}/seats')

    return jsonify(ok=True, application_id=aid), 201


@app.delete('/api/applications/<int:aid>')
def cancel_application(aid):
    user, err, code = require_auth()
    if err:
        return err, code

    app_row = db_fetch_one(
        "SELECT id, session_id, status_id FROM applications WHERE id=%s AND user_id=%s",
        (aid, user['id'])
    )
    if not app_row:
        return jsonify(error="Бронь не найдена"), 404
    if app_row['status_id'] == 3:
        return jsonify(error="Уже отменено"), 409

    db_execute("UPDATE applications SET status_id=3 WHERE id=%s", (aid,))
    cache.delete(f'view//api/sessions/{app_row["session_id"]}/seats')
    return jsonify(ok=True)

# ─── ADMIN ─────────────────────────────────────────────────────────────────────
@app.get('/api/admin/applications')
def admin_applications():
    user, err, code = require_auth()
    if err:
        return err, code
    if user['role_id'] != 1:
        return jsonify(error="Forbidden"), 403

    page     = max(int(request.args.get('page',     1)),  1)
    per_page = min(int(request.args.get('per_page', 20)), 100)
    offset   = (page - 1) * per_page

    rows = db_fetch_all("""
        SELECT a.id, a.seat_row, a.seat_col, a.created_at,
               u.login AS user_login,
               s.start_at, s.price,
               m.title AS movie_title,
               h.name  AS hall_name,
               st.name AS status, st.id AS status_id
        FROM applications a
        JOIN users    u  ON u.id  = a.user_id
        JOIN sessions s  ON s.id  = a.session_id
        JOIN movies   m  ON m.id  = s.movie_id
        JOIN halls    h  ON h.id  = s.hall_id
        JOIN application_statuses st ON st.id = a.status_id
        ORDER BY a.created_at DESC
        LIMIT %s OFFSET %s
    """, (per_page, offset))

    for r in rows:
        for key in ('created_at', 'start_at'):
            if isinstance(r.get(key), datetime.datetime):
                r[key] = r[key].isoformat()

    return jsonify(items=rows, page=page, per_page=per_page)


@app.patch('/api/admin/applications/<int:aid>/status')
def admin_update_status(aid):
    user, err, code = require_auth()
    if err:
        return err, code
    if user['role_id'] != 1:
        return jsonify(error="Forbidden"), 403

    data      = request.get_json(force=True) or {}
    status_id = data.get('status_id')
    if status_id not in (1, 2, 3):
        return jsonify(error="Неверный статус"), 422

    db_execute("UPDATE applications SET status_id=%s WHERE id=%s", (status_id, aid))
    return jsonify(ok=True)


# ─── Залы (кэш 600 с) ───────────────────────────────────────────────────────────
@app.get('/api/halls')
@cache.cached(timeout=600)
def halls():
    rows = db_fetch_all("SELECT id, name, rows_count, cols_count FROM halls WHERE is_active=1")
    return jsonify(rows)


if __name__ == '__main__':
    app.run(debug=True, port=5000)
