#!/usr/bin/env python3
"""Format a Netscape cookies.txt export for the Web UI's Cookie field."""

import argparse
import subprocess
import time
from http.cookies import CookieError, SimpleCookie
from pathlib import Path


def extract(lines, site):
    hosts = {site, "." + site, "www." + site, ".www." + site}
    now = time.time()
    values = {}
    for number, line in enumerate(lines, 1):
        row = line.removeprefix("#HttpOnly_").rstrip("\r\n").split("\t")
        if row[0].lower() not in hosts:
            continue
        if len(row) != 7 or not row[4].isascii() or not row[4].isdigit():
            raise ValueError(f"Malformed cookie on line {number}")
        _, _, path, _, expiry, name, value = row
        if path != "/" or (int(expiry) and int(expiry) <= now):
            continue
        if name in values and values[name] != value:
            raise ValueError(f"Conflicting cookies on line {number}. Export one profile.")
        values[name] = value

    if not values:
        raise ValueError(f"No unexpired root cookies for {site} in Netscape format")

    # Match Manager.cookie_str_to_dict, including quoted JSON cookie values.
    jar = SimpleCookie()
    for name, value in values.items():
        jar[name] = value
    header = jar.output(header="", sep=";").strip()
    if {k: v.value for k, v in SimpleCookie(header).items()} != values:
        raise ValueError("Cookie values did not survive parsing")
    return header, list(values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "file", type=Path, nargs="?", default=Path.home() / "Downloads/cookies.txt"
    )
    parser.add_argument(
        "--site", choices=["rednote.com", "xiaohongshu.com"], default="rednote.com"
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--copy", action="store_true", help="Copy to the macOS clipboard")
    output.add_argument(
        "--stdout", action="store_true", help="Print the full sensitive Cookie string"
    )
    args = parser.parse_args()
    try:
        with args.file.expanduser().open(encoding="utf-8-sig") as stream:
            header, names = extract(stream, args.site)
        if args.copy:
            subprocess.run(["pbcopy"], input=header.encode(), check=True)
    except (CookieError, UnicodeError):
        parser.error("Invalid cookie name or encoding")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))

    if args.stdout:
        print(header)
    else:
        action = "Copied" if args.copy else "Found"
        print(f"{action} {len(names)} cookies for {args.site}: {', '.join(names)}")


if __name__ == "__main__":
    main()
