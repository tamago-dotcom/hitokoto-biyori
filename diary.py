import os
import sqlite3
import calendar
import hashlib
import random
from datetime import datetime, date, timedelta
from functools import wraps

from flask import Flask, request, render_template, redirect, url_for, session, abort
from apscheduler.schedulers.background import BackgroundScheduler

from diary_mail import send_reminder

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# Renderのpersistent diskは /opt/render/project/src にマウント
# 環境変数 DB_PATH で上書き可能（テスト時にも使用）
DB_FILE = os.environ.get("DB_PATH", os.path.join(SCRIPT_DIR, "diary.db"))

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "diary-dev-secret-key")

MOOD_EMOJI = {1: "😞", 2: "😐", 3: "🙂", 4: "😊", 5: "😄"}

POSITIVE_QUESTIONS = [
    "今日一番よかったことは何ですか？",
    "今日誰かに感謝したいことはありましたか？",
    "今日の自分をほめるとしたら何をほめますか？",
    "今日一番印象に残った瞬間は？",
    "今日の食事で一番おいしかったものは？",
    "最近楽しみにしていることはありますか？",
]

NEGATIVE_QUESTIONS = [
    "今日モヤっとしたことはありましたか？",
    "今日一番エネルギーを使ったことは？",
    "最近気になっていることや不安なことはありますか？",
    "今日うまくいかなかったことはありましたか？",
    "明日に持ち越してしまいそうなことはありますか？",
    "今日の自分に点数をつけるなら何点ですか？その理由は？",
]


# ── DB ──────────────────────────────────────────────────────────────

def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                email         TEXT    NOT NULL UNIQUE,
                password_hash TEXT    NOT NULL,
                remind_hour   INTEGER NOT NULL DEFAULT 21,
                remind_minute INTEGER NOT NULL DEFAULT 0,
                created_at    TEXT    NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS entries (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL,
                date       TEXT    NOT NULL,
                mood       INTEGER NOT NULL,
                question1  TEXT    NOT NULL,
                answer1    TEXT,
                question2  TEXT    NOT NULL,
                answer2    TEXT,
                free_text  TEXT,
                created_at TEXT    NOT NULL,
                UNIQUE(user_id, date)
            )
        """)


# ── ヘルパー ─────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def get_questions_for_date(date_str: str) -> tuple:
    """日付をシードにして毎日同じ質問ペアを返す。"""
    seed = int(date_str.replace("-", ""))
    rng  = random.Random(seed)
    return rng.choice(POSITIVE_QUESTIONS), rng.choice(NEGATIVE_QUESTIONS)


def calc_streak(user_id: int) -> dict:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT date FROM entries WHERE user_id=? ORDER BY date DESC",
            (user_id,)
        ).fetchall()
    dates = {row["date"] for row in rows}

    today = date.today()
    # 今日書いていれば今日から、書いていなければ昨日から連続を数える
    start = today if today.isoformat() in dates else today - timedelta(days=1)
    streak = 0
    check  = start
    while check.isoformat() in dates:
        streak += 1
        check  -= timedelta(days=1)

    badges = [m for m in [3, 7, 30] if streak >= m]
    return {"streak": streak, "badges": badges}


# ── スケジューラー（毎分チェック） ───────────────────────────────────

def check_reminders() -> None:
    """ユーザーの設定時刻と一致したら、まだ書いていない場合のみ通知を送る。"""
    now = datetime.now()
    with get_db() as conn:
        users = conn.execute(
            "SELECT id, email FROM users WHERE remind_hour=? AND remind_minute=?",
            (now.hour, now.minute)
        ).fetchall()
    today = date.today().isoformat()
    for user in users:
        with get_db() as conn:
            entry = conn.execute(
                "SELECT id FROM entries WHERE user_id=? AND date=?",
                (user["id"], today)
            ).fetchone()
        if not entry:
            try:
                send_reminder(user["email"])
            except Exception as e:
                print(f"[ERROR] リマインド送信失敗 user_id={user['id']}: {e}")


# ── ルート ───────────────────────────────────────────────────────────

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("diary_register.html")

    email    = request.form.get("email",    "").strip()
    password = request.form.get("password", "").strip()

    if not email or not password:
        return render_template("diary_register.html", error="すべての項目を入力してください")
    if len(password) < 6:
        return render_template("diary_register.html", error="パスワードは6文字以上にしてください")

    try:
        with get_db() as conn:
            conn.execute(
                "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
                (email, hash_password(password), datetime.now().isoformat())
            )
    except sqlite3.IntegrityError:
        return render_template("diary_register.html", error="このメールアドレスはすでに登録されています")

    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("diary_login.html")

    email    = request.form.get("email",    "").strip()
    password = request.form.get("password", "").strip()

    with get_db() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE email=? AND password_hash=?",
            (email, hash_password(password))
        ).fetchone()

    if not user:
        return render_template("diary_login.html", error="メールアドレスまたはパスワードが正しくありません")

    session["user_id"]    = user["id"]
    session["user_email"] = user["email"]
    return redirect(url_for("index"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def index():
    now   = datetime.now()
    year  = int(request.args.get("year",  now.year))
    month = int(request.args.get("month", now.month))

    cal   = calendar.Calendar(calendar.MONDAY)
    weeks = cal.monthdayscalendar(year, month)

    with get_db() as conn:
        rows = conn.execute(
            "SELECT date, mood FROM entries WHERE user_id=? AND date LIKE ?",
            (session["user_id"], f"{year}-{month:02d}-%")
        ).fetchall()
    mood_map = {row["date"]: MOOD_EMOJI[row["mood"]] for row in rows}

    streak_info = calc_streak(session["user_id"])

    next_year,  next_month  = year, month + 1
    if next_month > 12:
        next_month, next_year = 1, year + 1
    prev_year,  prev_month  = year, month - 1
    if prev_month < 1:
        prev_month, prev_year = 12, year - 1

    return render_template(
        "diary_index.html",
        year=year, month=month,
        weeks=weeks,
        weeknames=list("月火水木金土日"),
        mood_map=mood_map,
        today=date.today().isoformat(),
        streak=streak_info["streak"],
        badges=streak_info["badges"],
        next_link=f"?year={next_year}&month={next_month}",
        prev_link=f"?year={prev_year}&month={prev_month}",
    )


@app.route("/write", methods=["GET", "POST"])
@login_required
def write():
    today    = date.today().isoformat()
    q1, q2   = get_questions_for_date(today)

    if request.method == "GET":
        with get_db() as conn:
            entry = conn.execute(
                "SELECT * FROM entries WHERE user_id=? AND date=?",
                (session["user_id"], today)
            ).fetchone()
        return render_template("diary_write.html",
            today=today, q1=q1, q2=q2,
            entry=dict(entry) if entry else None,
            mood_emoji=MOOD_EMOJI,
        )

    mood      = request.form.get("mood", "")
    answer1   = request.form.get("answer1",   "").strip()
    answer2   = request.form.get("answer2",   "").strip()
    free_text = request.form.get("free_text", "").strip()

    if not mood:
        return render_template("diary_write.html",
            today=today, q1=q1, q2=q2, entry=None,
            mood_emoji=MOOD_EMOJI,
            error="気分メーターを選択してください"
        )

    with get_db() as conn:
        conn.execute("""
            INSERT INTO entries
                (user_id, date, mood, question1, answer1, question2, answer2, free_text, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, date) DO UPDATE SET
                mood=excluded.mood,
                answer1=excluded.answer1,
                answer2=excluded.answer2,
                free_text=excluded.free_text,
                created_at=excluded.created_at
        """, (session["user_id"], today, int(mood), q1, answer1, q2, answer2, free_text,
              datetime.now().isoformat()))

    return redirect(url_for("index"))


@app.route("/view/<date_str>")
@login_required
def view(date_str: str):
    with get_db() as conn:
        entry = conn.execute(
            "SELECT * FROM entries WHERE user_id=? AND date=?",
            (session["user_id"], date_str)
        ).fetchone()

    if not entry:
        abort(404)

    return render_template("diary_view.html",
        entry=dict(entry),
        mood_emoji=MOOD_EMOJI,
    )


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    with get_db() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE id=?", (session["user_id"],)
        ).fetchone()
    user = dict(user)

    if request.method == "GET":
        return render_template("diary_settings.html", user=user)

    remind_hour   = int(request.form.get("remind_hour",   21))
    remind_minute = int(request.form.get("remind_minute",  0))
    new_email     = request.form.get("email",        "").strip()
    new_password  = request.form.get("new_password", "").strip()
    cur_password  = request.form.get("cur_password", "").strip()

    # 現在のパスワードを確認
    with get_db() as conn:
        matched = conn.execute(
            "SELECT id FROM users WHERE id=? AND password_hash=?",
            (session["user_id"], hash_password(cur_password))
        ).fetchone()

    if not matched:
        return render_template("diary_settings.html", user=user,
                               error="現在のパスワードが正しくありません")

    # メールアドレスの重複チェック（自分以外）
    if new_email != user["email"]:
        with get_db() as conn:
            dup = conn.execute(
                "SELECT id FROM users WHERE email=? AND id!=?",
                (new_email, session["user_id"])
            ).fetchone()
        if dup:
            return render_template("diary_settings.html", user=user,
                                   error="そのメールアドレスはすでに使われています")

    # 新しいパスワードのバリデーション
    if new_password and len(new_password) < 6:
        return render_template("diary_settings.html", user=user,
                               error="新しいパスワードは6文字以上にしてください")

    new_hash = hash_password(new_password) if new_password else user["password_hash"]

    with get_db() as conn:
        conn.execute(
            "UPDATE users SET email=?, password_hash=?, remind_hour=?, remind_minute=? WHERE id=?",
            (new_email, new_hash, remind_hour, remind_minute, session["user_id"])
        )

    session["user_email"] = new_email
    user.update(email=new_email, remind_hour=remind_hour, remind_minute=remind_minute)
    return render_template("diary_settings.html", user=user, success=True)


# ── 起動 ─────────────────────────────────────────────────────────────

# gunicorn経由（Render）・直接実行どちらでもDB初期化とスケジューラーを起動する
init_db()

if not app.config.get("TESTING"):
    scheduler = BackgroundScheduler()
    scheduler.add_job(check_reminders, "cron", minute="*")
    scheduler.start()

if __name__ == "__main__":
    app.run(debug=True, port=5002)
