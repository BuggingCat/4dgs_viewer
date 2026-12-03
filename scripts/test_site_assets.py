import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import site_assets as assets


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.override = patch.object(assets, "ROOT", self.root)
        self.override.start()
        self.addCleanup(self.override.stop)
        for name in ("index.html", "app.js", "styles.css"):
            (self.root / name).touch()
        for name in ("assets", "vendor", "archives"):
            (self.root / name).mkdir()
        self.archives = self.root / "archives"
        self.lock = {"assets": {}}
        for scene in assets.SCENES:
            metadata = self.root / "scenes" / scene
            metadata.mkdir(parents=True)
            (metadata / "camera.json").write_text('{}')
            (metadata / "thumbnail.png").touch()
            names = assets.files_for(scene)
            manifest = {"files": [f"../data/{scene}/{n}" for n in names]}
            (self.root / "assets" / f"{scene}-scene.json").write_text(json.dumps(manifest))
            archive = self.archives / f"{scene}.zip"
            with zipfile.ZipFile(archive, "w") as z:
                for name in names:
                    z.writestr(name, b"ply\n")
            self.lock["assets"][scene] = {"file": archive.name, "sha256": assets.digest(archive)}
        self.write_lock()

    def write_lock(self):
        (self.root / "release-assets.json").write_text(json.dumps(self.lock))

    def build(self):
        assets.build(self.archives, self.root / "site", False)

    def test_valid_site(self):
        self.build()
        self.assertEqual(len(list((self.root / "site/data").rglob("*.ply"))), 100)
        self.assertTrue((self.root / "site/.nojekyll").exists())

    def test_wrong_checksum(self):
        self.lock["assets"]["girl1"]["sha256"] = "0" * 64
        self.write_lock()
        with self.assertRaisesRegex(ValueError, "SHA256"):
            self.build()
        self.assertFalse((self.root / "site").exists())

    def test_traversal_member(self):
        archive = self.archives / "girl1.zip"
        with zipfile.ZipFile(archive, "a") as z:
            z.writestr("../escaped.ply", b"ply\n")
        self.lock["assets"]["girl1"]["sha256"] = assets.digest(archive)
        self.write_lock()
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            self.build()
        self.assertFalse((self.root / "escaped.ply").exists())

    def test_existing_output_not_overwritten(self):
        (self.root / "site").mkdir()
        with self.assertRaisesRegex(ValueError, "new output directory"):
            self.build()


if __name__ == "__main__":
    unittest.main()
