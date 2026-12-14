"""Apply the optional advisor to a clean copy of the pinned release, offline."""
import argparse
import hashlib
import io
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHA256 = "fda3744343651be38eb1eb40aa036d98ad600eb2be3544f2a5ca933a064865df"


def patch(root, name, insertions):
    file = root / name
    original = file.read_bytes()
    newline = "\r\n" if b"\r\n" in original else "\n"
    text = original.decode("utf-8").replace("\r\n", "\n")
    for anchor, replacement in insertions:
        if text.count(anchor) != 1:
            raise ValueError(f"Incompatible {name}: expected one {anchor!r}")
        text = text.replace(anchor, replacement)
    file.write_bytes(text.replace("\n", newline).encode("utf-8"))


def integrate(root):
    for name in ("cloud_advisor.py", "web/cloud.css", "web/cloud.js",
                 "test_cloud_advisor.py", "tests/test_cloud_web.cjs"):
        dest = root / name
        dest.parent.mkdir(exist_ok=True)
        with dest.open("xb") as f:
            f.write((HERE / name).read_text(encoding="utf-8").encode("utf-8"))
    patch(root, "server.py", [
        ("- POST /api/ocr ", "- POST /api/cloud-test、/api/cloud-recommend  可选：测试模型或按文字摘要生成建议\n- POST /api/ocr "),
        ("import icon_match\n", "import cloud_advisor\nimport icon_match\n"),
        ('        self.send_header("Content-Type", ctype)\n',
         '        self.send_header("Content-Type", ctype)\n'
         '        self.send_header("X-Frame-Options", "DENY")\n'),
        ("        path = url.path\n",
         '        path = url.path\n'
         '        if path in ("/api/cloud-test", "/api/cloud-recommend"):\n'
         '            return cloud_advisor.handle(self, test=path == "/api/cloud-test")\n'),
    ])
    card = (HERE / "web/cloud.html").read_text(encoding="utf-8")
    tempo = '    <div class="card" id="tempoCard">'
    patch(root, "web/index.html", [
        ("</head>", '<link rel="stylesheet" href="cloud.css">\n</head>'),
        (tempo, card.rstrip("\n") + "\n" + tempo),
        ("</body>", '<script src="cloud.js"></script>\n</body>'),
    ])
    patch(root, "web/app.js", [
        ("function newGame() {\n",
         'function newGame() {\n  document.dispatchEvent(new Event("jcc:new-game"));\n'),
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="v2026.12.14.2 jcc-helper-collect.zip")
    parser.add_argument("output", type=Path, help="new directory (must not exist)")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Output already exists; please use a fresh directory.")
    archive = args.archive.read_bytes()
    if hashlib.sha256(archive).hexdigest() != SHA256:
        parser.error("Unexpected release SHA-256. Please use the original v2026.12.14.2 ZIP.")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            z.extractall(tmp)
        root = Path(tmp) / "金铲铲助手_采集版"
        integrate(root)
        root.rename(args.output)
    print("Ready:", args.output)


if __name__ == "__main__":
    main()
