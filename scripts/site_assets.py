"""Pack Release assets or assemble Pages; uses only Python's standard library."""
import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENES = {"apple": range(4, 53), "girl1": range(49)}


def files_for(scene):
    return ["background.ply"] + [f"foreground/{i:04d}.ply" for i in SCENES[scene]]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pack(destination, tag):
    destination.mkdir(parents=True, exist_ok=True)
    lock = {"repository": "BuggingCat/4dgs_viewer", "tag": tag, "assets": {}}
    for scene in SCENES:
        archive = destination / f"{scene}.zip"
        # Exclusive creation avoids silently replacing an existing release package.
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for name in files_for(scene):
                source = ROOT / "data" / scene / name
                with source.open("rb") as stream:
                    if stream.read(4) != b"ply\n":
                        raise ValueError(f"Not a PLY: {source}")
                info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                # Read the symlink target, never archive the local symlink itself.
                with source.open("rb") as src, z.open(info, "w", force_zip64=True) as dst:
                    shutil.copyfileobj(src, dst)
        lock["assets"][scene] = {"file": archive.name, "sha256": digest(archive)}
        print(f"Packed {archive} ({archive.stat().st_size / 2**20:.1f} MiB)")
    (destination / "release-assets.json").write_text(json.dumps(lock, indent=2) + "\n")


def build(archives, destination, download):
    lock = json.loads((ROOT / "release-assets.json").read_text())
    if destination.exists():
        raise ValueError(f"Use a new output directory: {destination}")
    if download:
        archives.mkdir(parents=True, exist_ok=True)
        for asset in lock["assets"].values():
            subprocess.run(["gh", "release", "download", lock["tag"], "--repo", lock["repository"],
                            "--pattern", asset["file"], "--dir", str(archives)], check=True)
    # Validate every archive before assembling anything.
    for scene in SCENES:
        asset = lock["assets"][scene]
        archive = archives / asset["file"]
        if digest(archive) != asset["sha256"]:
            raise ValueError(f"SHA256 mismatch: {archive}")
        with zipfile.ZipFile(archive) as z:
            names = z.namelist()
            if len(names) != 50 or set(names) != set(files_for(scene)):
                raise ValueError(f"Unexpected/missing/duplicate files: {archive}")
            for info in z.infolist():
                if info.file_size > 512 * 2**20 or (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError(f"Invalid archive member: {info.filename}")
            if z.testzip() is not None:
                raise ValueError(f"Corrupt ZIP: {archive}")
    destination.mkdir(parents=True)
    for name in ("index.html", "app.js", "styles.css"):
        shutil.copy2(ROOT / name, destination / name)
    for name in ("assets", "scenes", "vendor"):
        shutil.copytree(ROOT / name, destination / name)
    for scene in SCENES:
        target = destination / "data" / scene
        target.mkdir(parents=True)
        with zipfile.ZipFile(archives / lock["assets"][scene]["file"]) as z:
            # Only fixed allowlisted names are extracted; no archive-controlled paths.
            for name in files_for(scene):
                output = target / name
                output.parent.mkdir(parents=True, exist_ok=True)
                with z.open(name) as src, output.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
        manifest = json.loads((destination / "assets" / f"{scene}-scene.json").read_text())
        expected = {f"../data/{scene}/{name}" for name in files_for(scene)}
        if len(manifest["files"]) != 50 or set(manifest["files"]) != expected:
            raise ValueError(f"Manifest does not match archive: {scene}")
        json.loads((destination / "scenes" / scene / "camera.json").read_text())
        assert (destination / "scenes" / scene / "thumbnail.png").is_file()
    (destination / ".nojekyll").touch()
    paths = list(destination.rglob("*"))
    if any(p.is_symlink() for p in paths):
        raise ValueError("Pages output must not contain symlinks")
    size = sum(p.stat().st_size for p in paths if p.is_file())
    if size >= 1_000_000_000:
        raise ValueError("Site exceeds the 1 GB Pages limit")
    print(f"Validated Pages site: {destination} ({size / 2**20:.1f} MiB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pack", help="Create two ZIPs and a generated release-assets.json lock")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--tag", default="viewer-assets-v1")
    b = sub.add_parser("build", help="Validate Release ZIPs and assemble the Pages site")
    b.add_argument("--archives", type=Path, required=True)
    b.add_argument("--output", type=Path, required=True)
    b.add_argument("--download", action="store_true", help="Download pinned assets with gh CLI")
    args = parser.parse_args()
    if args.command == "pack":
        pack(args.output.resolve(), args.tag)
    else:
        build(args.archives.resolve(), args.output.resolve(), args.download)
