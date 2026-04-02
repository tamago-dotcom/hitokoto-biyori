"""
diary.py の単体テスト・結合テスト

- 単体テスト: hash_password / get_questions_for_date / calc_streak など純粋な関数
- 結合テスト: Flask の test_client() を使ったルート単位の HTTP レベルの確認
  テスト用 DB はインメモリ SQLite を使い、本番 DB に影響を与えない
"""

import sys
import os
import sqlite3
import pytest

# プロジェクトルートを import パスに追加
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import diary  # noqa: E402


# ── フィクスチャ ─────────────────────────────────────────────────────

@pytest.fixture()
def app(tmp_path, monkeypatch):
    """インメモリ DB を使う Flask テストアプリを返す。"""
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr(diary, "DB_FILE", db_path)
    diary.app.config["TESTING"] = True
    diary.app.config["SECRET_KEY"] = "test-secret"
    diary.init_db()
    yield diary.app


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def registered_client(client):
    """登録済みユーザーでログインした状態のクライアントを返す。"""
    client.post("/register", data={"email": "test@example.com", "password": "password123"})
    client.post("/login",    data={"email": "test@example.com", "password": "password123"})
    return client


# ── 単体テスト ───────────────────────────────────────────────────────

class TestHashPassword:
    def test_same_input_same_hash(self):
        assert diary.hash_password("abc") == diary.hash_password("abc")

    def test_different_input_different_hash(self):
        assert diary.hash_password("abc") != diary.hash_password("xyz")

    def test_returns_string(self):
        assert isinstance(diary.hash_password("test"), str)

    def test_hash_length(self):
        # SHA-256 は 64 文字の16進数
        assert len(diary.hash_password("test")) == 64


class TestGetQuestionsForDate:
    def test_returns_tuple_of_two(self):
        q1, q2 = diary.get_questions_for_date("2026-04-01")
        assert isinstance(q1, str) and isinstance(q2, str)

    def test_same_date_same_questions(self):
        r1 = diary.get_questions_for_date("2026-04-01")
        r2 = diary.get_questions_for_date("2026-04-01")
        assert r1 == r2

    def test_different_dates_may_differ(self):
        # 全日付が同じにはならないことを複数日で確認
        results = {diary.get_questions_for_date(f"2026-04-{d:02d}") for d in range(1, 15)}
        assert len(results) > 1

    def test_q1_is_positive(self):
        q1, _ = diary.get_questions_for_date("2026-04-01")
        assert q1 in diary.POSITIVE_QUESTIONS

    def test_q2_is_negative(self):
        _, q2 = diary.get_questions_for_date("2026-04-01")
        assert q2 in diary.NEGATIVE_QUESTIONS


class TestCalcStreak:
    def test_no_entries_returns_zero(self, app):
        with app.app_context():
            # ユーザーを作成
            conn = sqlite3.connect(diary.DB_FILE)
            conn.row_factory = sqlite3.Row
            conn.execute(
                "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
                ("u@example.com", diary.hash_password("pw"), "2026-01-01")
            )
            conn.commit()
            user_id = conn.execute("SELECT id FROM users").fetchone()["id"]
            conn.close()

            result = diary.calc_streak(user_id)
            assert result["streak"] == 0
            assert result["badges"] == []

    def test_streak_badge_thresholds(self, app):
        """3日・7日・30日のバッジ閾値を確認。"""
        from datetime import date, timedelta
        with app.app_context():
            conn = sqlite3.connect(diary.DB_FILE)
            conn.row_factory = sqlite3.Row
            conn.execute(
                "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
                ("u2@example.com", diary.hash_password("pw"), "2026-01-01")
            )
            conn.commit()
            user_id = conn.execute("SELECT id FROM users").fetchone()["id"]

            today = date.today()
            for i in range(3):
                d = (today - timedelta(days=i)).isoformat()
                conn.execute(
                    "INSERT INTO entries (user_id, date, mood, question1, answer1, question2, answer2, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (user_id, d, 3, "q1", "", "q2", "", "2026-01-01")
                )
            conn.commit()
            conn.close()

            result = diary.calc_streak(user_id)
            assert result["streak"] == 3
            assert 3 in result["badges"]
            assert 7 not in result["badges"]


# ── 結合テスト ───────────────────────────────────────────────────────

class TestRegister:
    def test_get_register_page(self, client):
        res = client.get("/register")
        assert res.status_code == 200
        assert "新規アカウント登録".encode() in res.data

    def test_register_success_redirects_to_login(self, client):
        res = client.post("/register",
                          data={"email": "new@example.com", "password": "pass123"},
                          follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]

    def test_register_duplicate_email(self, client):
        client.post("/register", data={"email": "dup@example.com", "password": "pass123"})
        res = client.post("/register", data={"email": "dup@example.com", "password": "pass123"})
        assert "すでに登録されています".encode() in res.data

    def test_register_short_password(self, client):
        res = client.post("/register", data={"email": "a@example.com", "password": "abc"})
        assert "6文字以上".encode() in res.data

    def test_register_empty_fields(self, client):
        res = client.post("/register", data={"email": "", "password": ""})
        assert "すべての項目を入力してください".encode() in res.data


class TestLogin:
    def test_login_success_redirects_to_index(self, client):
        client.post("/register", data={"email": "u@example.com", "password": "pass123"})
        res = client.post("/login",
                          data={"email": "u@example.com", "password": "pass123"},
                          follow_redirects=False)
        assert res.status_code == 302
        assert res.headers["Location"] == "/"

    def test_login_wrong_password(self, client):
        client.post("/register", data={"email": "u@example.com", "password": "pass123"})
        res = client.post("/login", data={"email": "u@example.com", "password": "wrong"})
        assert "正しくありません".encode() in res.data

    def test_login_unknown_email(self, client):
        res = client.post("/login", data={"email": "nobody@example.com", "password": "pass123"})
        assert "正しくありません".encode() in res.data


class TestAuthRedirect:
    def test_index_redirects_when_not_logged_in(self, client):
        res = client.get("/", follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]

    def test_write_redirects_when_not_logged_in(self, client):
        res = client.get("/write", follow_redirects=False)
        assert res.status_code == 302

    def test_settings_redirects_when_not_logged_in(self, client):
        res = client.get("/settings", follow_redirects=False)
        assert res.status_code == 302


class TestIndex:
    def test_index_shows_calendar(self, registered_client):
        res = registered_client.get("/")
        assert res.status_code == 200
        assert "月".encode() in res.data  # 曜日ヘッダ

    def test_index_shows_streak(self, registered_client):
        res = registered_client.get("/")
        assert "連続".encode() in res.data


class TestWrite:
    def test_get_write_page(self, registered_client):
        res = registered_client.get("/write")
        assert res.status_code == 200
        assert "今日の気分".encode() in res.data

    def test_post_write_success_redirects(self, registered_client):
        res = registered_client.post("/write",
                                     data={"mood": "4", "answer1": "よかった", "answer2": "", "free_text": ""},
                                     follow_redirects=False)
        assert res.status_code == 302
        assert res.headers["Location"] == "/"

    def test_post_write_no_mood_shows_error(self, registered_client):
        res = registered_client.post("/write",
                                     data={"mood": "", "answer1": "", "answer2": "", "free_text": ""})
        assert "気分メーターを選択してください".encode() in res.data

    def test_post_write_saves_entry(self, registered_client, app):
        from datetime import date
        today = date.today().isoformat()
        registered_client.post("/write",
                               data={"mood": "5", "answer1": "テスト", "answer2": "", "free_text": "自由記述"})
        with app.app_context():
            conn = sqlite3.connect(diary.DB_FILE)
            conn.row_factory = sqlite3.Row
            entry = conn.execute("SELECT * FROM entries WHERE date=?", (today,)).fetchone()
            conn.close()
        assert entry is not None
        assert entry["mood"] == 5
        assert entry["answer1"] == "テスト"
        assert entry["free_text"] == "自由記述"


class TestView:
    def test_view_existing_entry(self, registered_client, app):
        from datetime import date
        today = date.today().isoformat()
        registered_client.post("/write",
                               data={"mood": "3", "answer1": "回答1", "answer2": "回答2", "free_text": ""})
        res = registered_client.get(f"/view/{today}")
        assert res.status_code == 200
        assert "回答1".encode() in res.data

    def test_view_nonexistent_entry_returns_404(self, registered_client):
        res = registered_client.get("/view/1990-01-01")
        assert res.status_code == 404


class TestSettings:
    def test_get_settings_page(self, registered_client):
        res = registered_client.get("/settings")
        assert res.status_code == 200
        assert "リマインド通知時刻".encode() in res.data

    def test_update_remind_time(self, registered_client):
        res = registered_client.post("/settings", data={
            "email": "test@example.com",
            "new_password": "",
            "cur_password": "password123",
            "remind_hour": "8",
            "remind_minute": "30",
        })
        assert "保存しました".encode() in res.data

    def test_wrong_current_password_shows_error(self, registered_client):
        res = registered_client.post("/settings", data={
            "email": "test@example.com",
            "new_password": "",
            "cur_password": "wrongpassword",
            "remind_hour": "8",
            "remind_minute": "0",
        })
        assert "現在のパスワードが正しくありません".encode() in res.data

    def test_change_email(self, registered_client, app):
        registered_client.post("/settings", data={
            "email": "new@example.com",
            "new_password": "",
            "cur_password": "password123",
            "remind_hour": "21",
            "remind_minute": "0",
        })
        with app.app_context():
            conn = sqlite3.connect(diary.DB_FILE)
            conn.row_factory = sqlite3.Row
            user = conn.execute("SELECT email FROM users").fetchone()
            conn.close()
        assert user["email"] == "new@example.com"

    def test_change_password(self, registered_client, app):
        registered_client.post("/settings", data={
            "email": "test@example.com",
            "new_password": "newpass123",
            "cur_password": "password123",
            "remind_hour": "21",
            "remind_minute": "0",
        })
        # 新しいパスワードでログインできることを確認
        registered_client.get("/logout")
        res = registered_client.post("/login",
                                     data={"email": "test@example.com", "password": "newpass123"},
                                     follow_redirects=False)
        assert res.status_code == 302
        assert res.headers["Location"] == "/"
