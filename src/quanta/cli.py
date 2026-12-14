import argparse
import getpass
import logging
import os
import signal
import sys
import threading


def _settings(args):
    from .config import load_settings

    if getattr(args, "data_dir", None):
        os.environ["QUANTA_DATA_DIR"] = args.data_dir
    return load_settings()


async def _serve_both(args, settings) -> None:
    """The same app on two ports: plain HTTP and HTTPS."""
    import asyncio
    import contextlib

    import uvicorn

    from .app import create_app
    from .core.tls import own_certificate

    class Follower(uvicorn.Server):
        """Stops with the main server instead of handling Ctrl+C itself."""

        @contextlib.contextmanager
        def capture_signals(self):
            yield

    app = create_app()
    cert, key = own_certificate(settings.data_dir)
    main = uvicorn.Server(uvicorn.Config(app, host=args.host, port=args.port, proxy_headers=True))
    tls = Follower(uvicorn.Config(app, host=args.host, port=args.https_port, ssl_certfile=cert, ssl_keyfile=key, lifespan="off"))

    async def follow():
        while not main.started:
            await asyncio.sleep(0.05)
        await tls.serve()

    side = asyncio.create_task(follow())
    try:
        await main.serve()
    finally:
        if tls.started:
            tls.should_exit = True
            await side
        else:
            side.cancel()


def _stop_with_the_app() -> None:
    """On Windows the desktop app can't send a signal: it holds the other end of our input, and closing it means stop."""
    if sys.platform == "win32":
        # only looking, never waiting: a read that waits holds the handle, and libraries that touch it while loading (numpy) never finish
        import _winapi
        import msvcrt
        import time

        pipe = msvcrt.get_osfhandle(0)
        try:
            while True:
                _winapi.PeekNamedPipe(pipe, 0)
                time.sleep(0.3)
        except OSError:
            pass
    else:
        while sys.stdin.buffer.read(1):
            pass
    signal.raise_signal(signal.SIGINT)


class _Quiet(logging.Filter):
    """The app asks these all day long, and the address of /join carries a ticket: none of it belongs in the log."""

    def filter(self, record: logging.LogRecord) -> bool:
        path = str(record.args[2]) if isinstance(record.args, tuple) and len(record.args) > 2 else ""
        return not path.startswith(("/api/hub", "/api/health", "/join"))


def cmd_serve(args) -> None:
    import uvicorn

    logging.getLogger("uvicorn.access").addFilter(_Quiet())
    if os.environ.get("QUANTA_STOP_WITH_STDIN"):
        threading.Thread(target=_stop_with_the_app, daemon=True).start()

    settings = _settings(args)  # exports QUANTA_DATA_DIR for the app factory
    print(f"Quanta running at http://{args.host}:{args.port}")
    if args.https_port:
        import asyncio

        print(f"and at https://{args.host}:{args.https_port}")
        return asyncio.run(_serve_both(args, settings))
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
    serve.add_argument("--https-port", type=int, help="also answer in HTTPS on this port, with a certificate made here")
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
