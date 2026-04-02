# CLAUDE.md

このファイルは、Claude Code (claude.ai/code) がこのリポジトリで作業する際のガイダンスを提供します。

## コマンド

```bash
# 依存パッケージのインストール
pip install -r requirements.txt

# 日記アプリを起動（デバッグモード、ポート5002）
python diary.py
```

## テスト

実装を行った際は必ず単体テストと結合テストを作成・実行すること。

```bash
# テストをすべて実行
python -m pytest tests/ -v

# 特定のファイルのみ実行
python -m pytest tests/test_diary.py -v
```

**ルール:**
- テストコードは `tests/` フォルダに保存する（例: `tests/test_diary.py`）
- 単体テスト: 関数・メソッド単位の動作確認（DBや外部依存はモックまたはインメモリSQLiteを使用）
- 結合テスト: Flaskの `test_client()` を使ったルート単位のHTTPレベルの確認
- テスト用DBはインメモリ（`":memory:"`）を使い、本番DBに影響を与えない

## アーキテクチャ

毎日続けられる日記アプリ。気分メーター・ランダムガイド質問・自由記述の3ステップで日記を書ける。リマインド通知と連続記録バッジで継続をサポートする。

**エントリーポイント:**
- `diary.py` — メインのFlaskアプリ（ルート・DB初期化・スケジューラー起動）
- `diary_mail.py` — リマインドメール送信モジュール（SMTP未設定時はコンソール出力で代替）

**データの流れ:**
- DBはSQLite（`diary.db`）。`users`テーブルと`entries`テーブルの2テーブル構成
- 起動時に `init_db()` でテーブルを作成（既存の場合はスキップ）
- APSchedulerが毎分起動し、`remind_hour/remind_minute` が一致するユーザーに未記入の場合のみメール送信

**ルート（`diary.py`）:**
- `GET/POST /register` — 新規ユーザー登録
- `GET/POST /login` — ログイン（セッションに`user_id`を保存）
- `GET /` — 月別カレンダー。日記済みの日に気分絵文字を表示
- `GET/POST /write` — 日記入力（気分メーター必須・ガイド質問2問・自由記述）
- `GET /view/<date>` — 指定日の日記閲覧
- `GET/POST /settings` — メールアドレス・パスワード・リマインド時刻の変更

**ガイド質問の選出:**
- `POSITIVE_QUESTIONS` と `NEGATIVE_QUESTIONS` の2リストから各1問を選出
- 日付文字列を数値シードにした `random.Random` を使うため、同じ日は常に同じ質問になる

**テンプレート:**
- `templates/diary_base.html` をベースに各画面が `{% extends %}` で継承
- Bulma CSS（CDN）を使用
