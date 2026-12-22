"""Build a reproducible source ZIP, standalone zipapp and installable Python wheel."""

import argparse
from base64 import urlsafe_b64encode
import csv
from io import StringIO
from hashlib import sha256
from pathlib import Path
import runpy
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
VERSION = runpy.run_path(str(ROOT / "lockpaths" / "__init__.py"))["__version__"]
TOP = f"lockpaths-{VERSION}"
SAMPLES = runpy.run_path(str(ROOT / "lockpaths" / "samples.py"))["SAMPLES"]
INCLUDE = (
    "README.md", ".gitignore", ".gitattributes", "lockpaths/*.py",
    "docs/*.md", "docs/*.svg", "tests/*.py", "tools/*.py",
)


def write_archive(destination, files):
    # Fixed timestamps, modes and path order keep rebuilds identical on a given zlib.
    with ZipFile(destination, "x") as archive:
        # Wheel tools expect the distribution metadata at the end of the archive.
        for name in sorted(files, key=lambda path: (".dist-info/" in path, path)):
            data = files[name]
            entry = ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    print(f"{sha256(destination.read_bytes()).hexdigest()}  {destination}")


def wheel_files(code):
    """Assemble a pure-Python wheel without downloading or invoking build tools."""
    files = dict(code)
    folder = f"{TOP}.dist-info"
    files[f"{folder}/METADATA"] = (
        "Metadata-Version: 2.1\n"
        "Name: lockpaths\n"
        f"Version: {VERSION}\n"
        "Summary: Offline Cargo.lock dependency reports and build comparisons\n"
        "Requires-Python: >=3.11\n"
        "Description-Content-Type: text/plain\n\n"
        "Run lockpaths demo for the synthetic walkthrough or lockpaths --help for commands.\n"
    ).encode()
    files[f"{folder}/WHEEL"] = (
        "Wheel-Version: 1.0\n"
        "Generator: lockpaths-release\n"
        "Root-Is-Purelib: true\n"
        "Tag: py3-none-any\n"
    ).encode()
    files[f"{folder}/entry_points.txt"] = (
        b"[console_scripts]\nlockpaths = lockpaths.__main__:entrypoint\n"
    )
    record = StringIO(newline="")
    rows = csv.writer(record, lineterminator="\n")
    for name, data in sorted(files.items()):
        digest = urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode("ascii")
        rows.writerow((name, "sha256=" + digest, len(data)))
    rows.writerow((f"{folder}/RECORD", "", ""))
    files[f"{folder}/RECORD"] = record.getvalue().encode("utf-8")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist",
                        help="output directory (existing archives are never overwritten)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    source = args.out / f"{TOP}.zip"
    app = args.out / f"{TOP}.pyz"
    wheel = args.out / f"{TOP}-py3-none-any.whl"
    for output in (source, app, wheel):
        if output.exists():
            parser.error(f"{output} already exists. Choose another --out directory.")
    files = {}
    for pattern in INCLUDE:
        for path in ROOT.glob(pattern):
            if path.is_symlink() or not path.is_file():
                parser.error(f"expected regular project file: {path}")
            files[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    for name in SAMPLES:
        key = f"examples/{name}.lock"
        path = ROOT / key
        if path.is_symlink() or not path.is_file():
            parser.error(f"missing regular example file: {key}")
        files[key] = path.read_bytes()
    write_archive(source, {f"{TOP}/{key}": value for key, value in files.items()})
    code = {key: value for key, value in files.items() if key.startswith("lockpaths/")}
    for name in SAMPLES:
        code[f"lockpaths/_examples/{name}.lock"] = files[f"examples/{name}.lock"]
    write_archive(wheel, wheel_files(code))
    code["__main__.py"] = b'import runpy\nrunpy.run_module("lockpaths", run_name="__main__")\n'
    write_archive(app, code)


if __name__ == "__main__":
    main()
