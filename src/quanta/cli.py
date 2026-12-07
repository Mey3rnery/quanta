import argparse
import os


def main() -> None:
    parser = argparse.ArgumentParser(prog="quanta", description="Quanta ELN")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="run the notebook web server")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8642)
    serve.add_argument("--data-dir", help="where the notebook is stored "
                       "(default: $QUANTA_DATA_DIR or ~/.local/share/quanta)")
    serve.add_argument("--reload", action="store_true", help="auto-reload (development)")
    args = parser.parse_args()

    if args.cmd == "serve":
        import uvicorn

        if args.data_dir:
            os.environ["QUANTA_DATA_DIR"] = args.data_dir
        print(f"Quanta running at http://{args.host}:{args.port}")
        uvicorn.run(
            "quanta.app:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=args.reload,
        )


if __name__ == "__main__":
    main()
