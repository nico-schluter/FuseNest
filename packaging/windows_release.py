"""Pack or validate the maintainer-built FuseNest Windows release asset."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import struct
from zipfile import ZIP_DEFLATED, ZipFile


NAME = "FuseNest"
IDENTITY = "42821570-7f9c-4b2f-a4e2-4652c90d2924"
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")


def validate(path, version, revision):
    if not VERSION.fullmatch(version) or not re.fullmatch(r"[a-f0-9]{7}", revision):
        raise ValueError("A three-part version and a clean, seven-character commit are required")
    if path.name != f"{NAME}-{version}-windows-x64.zip":
        raise ValueError("The ZIP name must include the release version and windows-x64")
    with ZipFile(path) as archive:
        seen = set()
        for item in archive.infolist():
            member = PurePosixPath(item.filename)
            if (
                len(member.parts) < 2 or member.parts[0] != NAME
                or ".." in member.parts or "\\" in item.filename
                or stat.S_ISLNK(item.external_attr >> 16)
                or item.filename.casefold() in seen
            ):
                raise ValueError(f"Unexpected member {item.filename}")
            seen.add(item.filename.casefold())
        if archive.testzip() is not None:
            raise ValueError("Archive integrity check failed")
        info = json.loads(archive.read(f"{NAME}/{NAME}.manifest"))
        if (
            info.get("autodeskProduct") != "Fusion" or info.get("type") != "addin"
            or info.get("id", "").lower() != IDENTITY
            or info.get("version") != version or info.get("supportedOS") != "windows"
        ):
            raise ValueError("Manifest product, ID, version or platform is incorrect")
        dll = archive.read(f"{NAME}/{NAME}.dll")
        if len(dll) < 64 or dll[:2] != b"MZ":
            raise ValueError("Missing PE header")
        offset = struct.unpack_from("<I", dll, 60)[0]
        if dll[offset:offset + 6] != b"PE\0\0\x64\x86" or len(dll) < offset + 26:
            raise ValueError("The entry point must be an AMD64 PE DLL")
        if not struct.unpack_from("<H", dll, offset + 22)[0] & 0x2000:
            raise ValueError("The Windows entry point is not a DLL")
        if f"{version}+{revision}\0".encode() not in dll:
            raise ValueError("The binary was not built from the tagged revision")
        archive.getinfo(f"{NAME}/LICENSE")
        archive.getinfo(f"{NAME}/resources/notices.html")


def pack(version, revision, source, license_file, destination):
    path = destination / f"{NAME}-{version}-windows-x64.zip"
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for relative in (f"{NAME}.dll", "AddInIcon.svg"):
            archive.write(source / relative, f"{NAME}/{relative}")
        for resource in sorted((source / "resources").rglob("*")):
            if resource.is_file():
                archive.write(resource, f"{NAME}/{resource.relative_to(source).as_posix()}")
        info = json.loads((source / f"{NAME}.manifest").read_text(encoding="utf-8"))
        info["supportedOS"] = "windows"
        archive.writestr(f"{NAME}/{NAME}.manifest", json.dumps(info, indent=4) + "\n")
        archive.write(license_file, f"{NAME}/LICENSE")
    validate(path, version, revision)
    print(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pack_parser = commands.add_parser("pack")
    validate_parser = commands.add_parser("validate")
    for command in (pack_parser, validate_parser):
        command.add_argument("version")
        command.add_argument("revision")
    for name in ("source", "license_file", "destination"):
        pack_parser.add_argument(name, type=Path)
    validate_parser.add_argument("asset", type=Path)
    validate_parser.add_argument("sha256")
    args = parser.parse_args()
    if args.command == "pack":
        pack(args.version, args.revision, args.source, args.license_file, args.destination)
    else:
        validate(args.asset, args.version, args.revision)
        actual = hashlib.sha256(args.asset.read_bytes()).hexdigest()
        if args.sha256 != f"sha256:{actual}":
            raise ValueError("The archive does not match GitHub's published SHA-256 metadata")
        print(actual)


if __name__ == "__main__":
    main()
