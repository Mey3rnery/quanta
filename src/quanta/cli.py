import argparse
import getpass
import os
import sys


def _settings(args):
    from .config import load_settings

    if getattr(args, "data_dir", None):
        os.environ["QUANTA_DATA_DIR"] = args.data_dir
    return load_settings()


def cmd_serve(args) -> None:
    import uvicorn

    _settings(args)  # exports QUANTA_DATA_DIR for the app factory
    print(f"Quanta running at http://{args.host}:{args.port}")
    uvicorn.run(
        "quanta.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
        proxy_headers=True,
    )


def cmd_create_user(args) -> None:
    from pydantic import ValidationError

    from .core.api import UserCreate, _create_user
    from .db import make_engine, make_sessionmaker, migrate

    settings = _settings(args)
    engine = make_engine(settings.database_url)
    migrate(engine)
    password = os.environ.get("QUANTA_PASSWORD") or getpass.getpass("Password: ")
    try:
        data = UserCreate(
            username=args.username,
            password=password,
            full_name=args.name or "",
            email=args.email or "",
            role=args.role,
        )
    except ValidationError as e:
        sys.exit(f"invalid user: {e}")
    with make_sessionmaker(engine)() as db:
        user = _create_user(db, data)
        db.commit()
    print(f"created {user.role} '{user.username}'")


def cmd_backup(args) -> None:
    from .core import backup

    settings = _settings(args)
    try:
        p = backup.make_backup(settings)
    except backup.BackupError as e:
        sys.exit(str(e))
    print(f"backup criado: {p}")


def cmd_restore(args) -> None:
    from pathlib import Path

    from .core import backup

    settings = _settings(args)
    zip_path = Path(args.file)
    try:
        manifest = backup.check(zip_path)
    except backup.BackupError as e:
        sys.exit(str(e))
    print(f"backup de {manifest['created_at']} (Quanta {manifest['quanta']}), {len(manifest['files'])} arquivos, íntegro.")
    print(f"Os dados atuais em {settings.data_dir} serão movidos para uma pasta ao lado (nada é apagado).")
    print("Pare o servidor do Quanta antes de continuar.")
    if not args.yes and input("Restaurar agora? [s/N] ").strip().lower() not in ("s", "sim", "y", "yes"):
        sys.exit("nada foi feito")
    aside = backup.restore(settings, zip_path)
    print(f"restaurado. Os dados anteriores estão em {aside}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="quanta", description="Quanta lab notebook & manager")
    parser.add_argument("--data-dir", help="where data is stored "
                        "(default: $QUANTA_DATA_DIR or ~/.local/share/quanta)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    serve = sub.add_parser("serve", help="run the web server")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8642)
    serve.add_argument("--reload", action="store_true", help="auto-reload (development)")
    serve.set_defaults(func=cmd_serve)

    cu = sub.add_parser("create-user", help="create a user (password asked interactively "
                        "or read from $QUANTA_PASSWORD)")
    cu.add_argument("username")
    cu.add_argument("--role", default="member", choices=["admin", "manager", "member", "guest"])
    cu.add_argument("--name")
    cu.add_argument("--email")
    cu.set_defaults(func=cmd_create_user)

    bk = sub.add_parser("backup", help="make a backup zip now (database, attachments, key) in <data dir>/backups")
    bk.set_defaults(func=cmd_backup)

    rs = sub.add_parser("restore", help="restore a backup zip (stop the server first)")
    rs.add_argument("file")
    rs.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    rs.set_defaults(func=cmd_restore)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
