"""New versions from GitHub: what counts as one, and that only the checked file is ever kept."""
import hashlib
import io
import os
import zipfile

import pytest

from crow import updates

REPO = "someone/tachi"
AT = f"https://github.com/{REPO}/releases/download/v9.1.0/"


def release(**more):
    return {"tag_name": "v9.1.0", "body": "New things", "assets": [{"name": "Tachi-Setup-9.1.0.exe", "browser_download_url": AT + "Tachi-Setup-9.1.0.exe"}, {"name": "checksums.txt", "browser_download_url": AT + "checksums.txt"}], **more}


class Page(io.BytesIO):
    headers = {"Content-Length": "4"}


def test_a_new_release():
    u = updates.read_release(release(), REPO)
    assert u["version"] == "9.1.0" and u["notes"] == "New things" and u["url"].endswith("Tachi-Setup-9.1.0.exe")


@pytest.mark.parametrize("bad", [release(tag_name="v0.9.0"), release(tag_name="v1.0.0"), release(tag_name="new"), release(draft=True), release(prerelease=True), release(assets=[]), release(assets=release()["assets"][:1]), None, [], {},
                                 release(assets=[{"name": a["name"], "browser_download_url": a["browser_download_url"].replace("github.com", "example.com")} for a in release()["assets"]]),
                                 release(assets=[{"name": a["name"], "browser_download_url": a["browser_download_url"].replace("someone", "other")} for a in release()["assets"]])])
def test_what_is_not_offered(bad):
    assert updates.read_release(bad, REPO, "1.0.0") is None


def test_without_an_address_nothing_is_asked(monkeypatch):
    monkeypatch.setattr(updates, "get", lambda *a, **k: 1 / 0)
    assert updates.latest("") is None


def test_only_the_right_file_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(updates.tempfile, "mkdtemp", lambda prefix: str(tmp_path))
    u, body = updates.read_release(release(), REPO), b"good"
    sums = lambda sha: lambda url: f"{sha}  Tachi-Setup-9.1.0.exe\n".encode()
    got = updates.download(u, read=sums(hashlib.sha256(body).hexdigest()), opener=lambda *a, **k: Page(body))
    assert open(got, "rb").read() == body
    with pytest.raises(updates.Refused):
        updates.download(u, read=sums(hashlib.sha256(b"other").hexdigest()), opener=lambda *a, **k: Page(body))
    assert not os.path.exists(got)
    with pytest.raises(updates.Refused):
        updates.download(u, read=lambda url: b"abc  something.exe", opener=lambda *a, **k: 1 / 0)


def test_backup(tmp_path, monkeypatch):
    monkeypatch.setenv("CROW_DATA", str(tmp_path))
    for n in ("settings.json", "routines.json", "state_1.json"):
        (tmp_path / n).write_text("{}")
    p = updates.backup()
    assert sorted(zipfile.ZipFile(p).namelist()) == ["routines.json", "settings.json", "state_1.json"]


def test_the_build_makes_the_name_the_app_looks_for():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    iss = open(os.path.join(root, "packaging", "setup.iss"), encoding="utf-8").read()
    assert "OutputBaseFilename={#AppId}-Setup-{#AppVersion}" in iss and updates.setup_name("1.2.3") == "Tachi-Setup-1.2.3.exe" and "PrivilegesRequired=lowest" in iss
