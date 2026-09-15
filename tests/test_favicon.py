"""Favicon and app icons: the TEN Capital icon is referenced by the page and served without authentication."""

from __future__ import annotations

import importlib
import json
import re

import pytest
from fastapi.testclient import TestClient

ICON_TYPES = {".ico": "image/x-icon", ".png": "image/png"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TV_ENGINE", "rules")
    monkeypatch.setenv("TV_OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("TV_APP_PASSWORD", "secret")  # icons must load even when the app itself requires a login
    import traction_validation.app as app_module

    importlib.reload(app_module)
    yield TestClient(app_module.app)
    monkeypatch.delenv("TV_APP_PASSWORD")
    importlib.reload(app_module)


def test_page_references_every_icon(client):
    page = client.get("/", auth=("user", "secret")).text
    links = re.findall(r'<link rel="(?:icon|apple-touch-icon)"[^>]*href="([^"]+)"', page)
    assert {"favicon.ico", "public/favicon-32x32.png", "public/favicon-16x16.png", "public/icon-192.png",
            "public/apple-touch-icon.png"} <= set(links)
    assert '<link rel="manifest" href="public/site.webmanifest">' in page
    for href in links:
        response = client.get("/" + href)
        suffix = href[href.rfind("."):]
        assert response.status_code == 200, href
        assert response.headers["content-type"].startswith(ICON_TYPES[suffix]), href
        assert response.content[:4] in (b"\x00\x00\x01\x00", b"\x89PNG"), href


def test_favicon_route_and_manifest_icons_are_public(client):
    assert client.get("/").status_code == 401, "the page itself stays protected"
    ico = client.get("/favicon.ico")
    assert ico.status_code == 200 and ico.content[:4] == b"\x00\x00\x01\x00"
    manifest = json.loads(client.get("/public/site.webmanifest").text)
    for icon in manifest["icons"]:
        response = client.get(icon["src"])
        assert response.status_code == 200 and response.content[:4] == b"\x89PNG", icon["src"]
