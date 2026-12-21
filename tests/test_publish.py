"""V3 étape 5 : publication sur GitHub (API simulée, aucun envoi réseau)."""

import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import publish  # noqa: E402
import release  # noqa: E402

REPO = "pseudo/Willow"
HEAD = "a" * 40


def make_dist(tmp_path, repo=REPO, bundle_repo=REPO, version="3.0.0"):
    bundle = tmp_path / f"Willow-{version}"
    (bundle / "python").mkdir(parents=True)
    (bundle / "python" / "pythonw.exe").write_bytes(b"MZ")
    (bundle / "app" / "willow").mkdir(parents=True)
    (bundle / "app" / "willow" / "__init__.py").write_text(
        f'__version__ = "{version}"\nGITHUB_REPO = "{bundle_repo}"\n')
    (bundle / "willow.json").write_text(json.dumps({"name": "Willow", "version": version}))
    out = tmp_path / "dist"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(release, "build", lambda: bundle)
        release.release(repo, rebuild=True, out=out)
    return out


class Response:
    def __init__(self, status, body=None):
        self.status = status
        self._raw = json.dumps(body).encode() if body is not None else b""

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeGitHub:
    """Rejoue l'API : dépôt public, commit poussé, version absente."""

    def __init__(self, private=False, pushed=True, existing=False, fail_upload=None):
        self.private, self.pushed, self.existing = private, pushed, existing
        self.fail_upload = fail_upload
        self.calls = []
        self.uploaded = {}

    def __call__(self, request, timeout):
        url, method = request.full_url, request.get_method()
        self.calls.append((method, url))
        assert request.get_header("Authorization") == "Bearer jeton"
        if method == "GET" and url.endswith(f"/repos/{REPO}"):
            return Response(200, {"private": self.private})
        if "/commits/" in url:
            return self._maybe(self.pushed, Response(200, {}))
        if "/releases/tags/" in url:
            return self._maybe(not self.existing, None, invert=True)
        if method == "POST" and url.endswith("/releases"):
            body = json.loads(request.data)
            assert body["draft"] is True and body["target_commitish"] == HEAD
            return Response(201, {"id": 7, "upload_url":
                                  f"https://uploads.github.com/repos/{REPO}/releases/7/assets{{?name,label}}"})
        if method == "POST" and url.startswith("https://uploads.github.com/"):
            name = url.split("?name=")[1]
            if name == self.fail_upload:
                raise urllib.error.HTTPError(url, 500, "erreur", {}, io.BytesIO())
            data = request.data.read()
            assert int(request.get_header("Content-length")) == len(data)
            self.uploaded[name] = data
            return Response(201, {"size": len(data)})
        if method == "PATCH":
            assert json.loads(request.data) == {"draft": False, "make_latest": "true"}
            return Response(200, {"html_url": f"https://github.com/{REPO}/releases/tag/v3.0.0"})
        if method == "DELETE":
            return Response(204)
        raise AssertionError(f"appel inattendu {method} {url}")

    def _maybe(self, ok, response, invert=False):
        if invert:  # 404 attendu quand la version n'existe pas
            if ok:
                raise urllib.error.HTTPError("", 404, "absent", {}, io.BytesIO())
            return Response(200, {})
        if ok:
            return response
        raise urllib.error.HTTPError("", 422, "absent", {}, io.BytesIO())


@pytest.fixture
def dist(tmp_path):
    return make_dist(tmp_path)


def test_collect_accepts_a_consistent_release(dist):
    rel = publish.collect(REPO, "3.0.0", dist)
    assert rel.tag == "v3.0.0" and rel.digest == release.sha256(rel.zip)
    assert [p.name for p, _ in rel.files] == [
        "Willow-3.0.0-win64.zip", "Willow-3.0.0-win64.zip.sha256", "install.ps1"]


@pytest.mark.parametrize("repo", ["", "Willow", "a/b/c", "pseudo/Wil low", "https://github.com/a/b"])
def test_collect_rejects_bad_repo(dist, repo):
    with pytest.raises(publish.PublishError, match="Dépôt"):
        publish.collect(repo, "3.0.0", dist)


def test_collect_needs_the_files(tmp_path):
    with pytest.raises(publish.PublishError, match="release.py"):
        publish.collect(REPO, "3.0.0", tmp_path)


def test_collect_rejects_a_modified_zip(dist):
    with (dist / "Willow-3.0.0-win64.zip").open("ab") as handle:
        handle.write(b"x")
    with pytest.raises(publish.PublishError, match="sha256"):
        publish.collect(REPO, "3.0.0", dist)


def test_collect_rejects_install_script_for_another_repo(tmp_path):
    dist = make_dist(tmp_path, repo="autre/Willow", bundle_repo=REPO)
    with pytest.raises(publish.PublishError, match="install.ps1"):
        publish.collect(REPO, "3.0.0", dist)


def test_collect_rejects_a_bundle_without_the_repo(tmp_path):
    dist = make_dist(tmp_path, bundle_repo="")
    with pytest.raises(publish.PublishError, match="GITHUB_REPO"):
        publish.collect(REPO, "3.0.0", dist)


def test_collect_rejects_another_version(dist):
    with pytest.raises(publish.PublishError):
        publish.collect(REPO, "3.0.1", dist)


def test_check_remote_passes(dist):
    fake = FakeGitHub()
    publish.check_remote(publish.GitHub("jeton", fake), REPO, publish.collect(REPO, "3.0.0", dist), HEAD)
    assert all(method == "GET" for method, _ in fake.calls)


@pytest.mark.parametrize("fake, message", [
    (FakeGitHub(private=True), "privé"),
    (FakeGitHub(pushed=False), "git push"),
    (FakeGitHub(existing=True), "existe déjà"),
])
def test_check_remote_refuses(dist, fake, message):
    with pytest.raises(publish.PublishError, match=message):
        publish.check_remote(publish.GitHub("jeton", fake), REPO,
                             publish.collect(REPO, "3.0.0", dist), HEAD)


def test_bad_token_is_explained_without_showing_it(dist):
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "non", {}, io.BytesIO())

    with pytest.raises(publish.PublishError, match="jeton \(401\)") as caught:
        publish.GitHub("jeton-secret", opener).call("GET", f"{publish.API}/repos/{REPO}")
    assert "jeton-secret" not in str(caught.value)


def test_only_github_addresses(dist):
    with pytest.raises(publish.PublishError, match="inattendue"):
        publish.GitHub("jeton", FakeGitHub()).call("GET", "https://example.com/x")


def test_publish_uploads_then_makes_public(dist):
    fake = FakeGitHub()
    rel = publish.collect(REPO, "3.0.0", dist)
    url = publish.publish(publish.GitHub("jeton", fake), REPO, rel, HEAD, "notes", say=lambda _: None)
    assert url.endswith("/releases/tag/v3.0.0")
    assert fake.uploaded["Willow-3.0.0-win64.zip"] == rel.zip.read_bytes()
    assert set(fake.uploaded) == {"Willow-3.0.0-win64.zip", "Willow-3.0.0-win64.zip.sha256", "install.ps1"}
    methods = [m for m, _ in fake.calls]
    assert methods[0] == "POST" and methods[-1] == "PATCH"  # public seulement à la fin
    assert "DELETE" not in methods


def test_failed_upload_deletes_the_draft(dist):
    fake = FakeGitHub(fail_upload="install.ps1")
    rel = publish.collect(REPO, "3.0.0", dist)
    with pytest.raises(publish.PublishError, match="install.ps1"):
        publish.publish(publish.GitHub("jeton", fake), REPO, rel, HEAD, "notes", say=lambda _: None)
    methods = [m for m, _ in fake.calls]
    assert methods[-1] == "DELETE" and "PATCH" not in methods


def test_default_notes_give_the_one_liner():
    notes = publish.default_notes(REPO, "3.0.0")
    assert f"irm https://github.com/{REPO}/releases/latest/download/install.ps1 | iex" in notes


def test_published_release_is_what_the_updater_expects(dist):
    """Les noms envoyés sont ceux que updates.parse_release cherche."""
    from willow.core import updates

    rel = publish.collect(REPO, "3.0.0", dist)
    assets = [{"name": p.name, "size": p.stat().st_size,
               "browser_download_url": f"https://github.com/{REPO}/releases/download/v3.0.0/{p.name}"}
              for p, _ in rel.files]
    info = updates.parse_release({"tag_name": rel.tag, "draft": False, "prerelease": False,
                                  "body": "", "assets": assets})
    assert info is not None and info.version == "3.0.0"
    assert info.size == rel.zip.stat().st_size
