"""Command-line interface; Python imports do not implicitly load a .env file."""

import argparse
import json
from pathlib import Path
import sys

from dotenv import load_dotenv

from .poster import login, post_text, preview_text


def main(argv=None):
    parser = argparse.ArgumentParser(description="Reddit szöveges posztolás Playwrighttal.")
    parser.add_argument("--env-file", type=Path, default=Path(".env"),
                        help="Beállításfájl; alapból az aktuális mappa .env fájlja.")
    parser.add_argument("--session", type=Path, help="Mentett Reddit-munkamenet.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("login", help="Kézi bejelentkezés látható böngészőben; nem posztol.")
    post = subparsers.add_parser("post", help="Valódi szöveges poszt létrehozása.")
    post.add_argument("--title", required=True)
    body = post.add_mutually_exclusive_group(required=True)
    body.add_argument("--text")
    body.add_argument("--text-file", type=Path, help="UTF-8 Markdown fájl.")
    post.add_argument("--subreddit", help="Felülírja a REDDIT_SUBREDDIT értékét.")
    post.add_argument("--state-dir", type=Path)
    post.add_argument("--headed", action="store_true", help="Látható böngésző.")
    post.add_argument("--preview", action="store_true", help="Űrlap kitöltése beküldés nélkül.")
    args = parser.parse_args(argv)
    load_dotenv(args.env_file, override=False)
    try:
        if args.command == "login":
            path = login(session_path=args.session)
            print(json.dumps({"status": "logged_in", "session_path": str(path)}))
        else:
            text = args.text_file.read_text(encoding="utf-8") if args.text_file is not None else args.text
            options = {"subreddit": args.subreddit, "session_path": args.session,
                       "headless": not args.headed}
            if args.preview:
                result = preview_text(args.title, text, **options)
            else:
                result = {"status": "complete", "url": post_text(
                    args.title, text, state_dir=args.state_dir, **options)}
            print(json.dumps(result, ensure_ascii=False))
    except KeyboardInterrupt:
        print("Megszakítva.", file=sys.stderr)
        return 130
    except Exception as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0
