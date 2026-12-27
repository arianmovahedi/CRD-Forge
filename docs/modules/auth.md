# `auth.py`

SQLAlchemy ORM storage for web login users, roles, sessions, and per-user
configs. Table models are in `models.py`; sessions come from `db.py`.

## Tables

- `users(username, password_hash, role, address, home, created_at, updated_at)`
- `user_configs(username, config_toml, updated_at)`
- `sessions(token, username, created_at, expires_at)`

## Passwords and homes

`hash_password(password)` returns a 128-character SHA-512 hex digest. Each new
user gets a private `0700` folder at `<users_home>/<username>`, stored in the
`home` column. `users_home` defaults to a `users` folder beside
`config.toml`, or `CRDFORGE_USERS_HOME`.

## Functions

- `db_path()`, `init_db()` — resolve/create the SQLite file (`users_db`,
  `CRDFORGE_DB`, or `users.db` beside config).
- `add_user()`, `get_user()`, `list_users()`, `remove_user()`.
- `set_password()`, `set_role()`, `set_address()`.
- `ensure_user_home()`, `users_home_base()`.
- `authenticate()`, `verify_password()`, `create_session()`,
  `session_user()`, `delete_session()`.
- `user_config_text()`, `load_user_config()`, `save_user_config()` — persist
  each user's validated config TOML.
