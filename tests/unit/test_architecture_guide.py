from html.parser import HTMLParser
from importlib.resources import files
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[2]
SOURCE_PREFIX = "https://github.com/jaydestro/sre-agent-cosmosdb-memory/blob/main/"


class GuideMarkup(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.elements = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.chdir(ROOT / "tests")
    settings = Settings(_env_file=None, allow_azure_use=False)  # type: ignore[call-arg]
    with TestClient(create_app(settings)) as browser:
        yield browser


def test_dashboard_navigation_serves_packaged_guide_and_relative_stylesheet(client):
    dashboard = GuideMarkup(client.get("/").text)
    link = next(
        attrs["href"]
        for tag, attrs in dashboard.elements
        if tag == "a" and attrs.get("href") == "/static/architecture.html"
    )
    response = client.get(link)
    assert response.status_code == 200
    assert response.content == files("app").joinpath("web", "architecture.html").read_bytes()
    markup = GuideMarkup(response.text)
    styles = [
        attrs["href"]
        for tag, attrs in markup.elements
        if tag == "link" and attrs.get("rel") == "stylesheet"
    ]
    assert styles
    for stylesheet in styles:
        path = urljoin(link, stylesheet)
        assert path.startswith("/static/")
        css = client.get(path)
        assert css.status_code == 200
        assert css.content == files("app").joinpath("web", Path(path).name).read_bytes()
    assert any(tag == "a" and attrs.get("href") == "/" for tag, attrs in markup.elements)


def test_every_diagram_node_has_accessible_text_destination_and_valid_source_links(client):
    source = client.get("/static/architecture.html").text
    markup = GuideMarkup(source)
    identifiers = [attrs["id"] for _, attrs in markup.elements if "id" in attrs]
    assert len(identifiers) == len(set(identifiers))
    ids = set(identifiers)
    sections = {attrs["id"] for tag, attrs in markup.elements if tag == "section"}
    for tag, attrs in markup.elements:
        href = attrs.get("href", "")
        if href.startswith("#"):
            assert href[1:] in ids
        if href.startswith(SOURCE_PREFIX):
            relative = urlsplit(href).path.split("/blob/main/", 1)[1]
            assert (ROOT / Path(relative)).is_file(), href
        if tag == "section":
            assert attrs["aria-labelledby"] in ids

    svg = ElementTree.fromstring(source[source.index("<svg ") : source.index("</svg>") + 6])
    namespace = {"svg": "http://www.w3.org/2000/svg"}
    assert svg.attrib["viewBox"]
    assert "width" not in svg.attrib
    assert "height" not in svg.attrib
    for label in svg.attrib["aria-labelledby"].split():
        assert svg.find(f".//*[@id='{label}']", namespace) is not None
    nodes = svg.findall("svg:a", namespace)
    assert nodes
    for node in nodes:
        assert node.attrib["href"].removeprefix("#") in sections
        assert node.attrib["tabindex"] == "0"
        assert node.attrib["aria-label"].strip()
        title = node.find("svg:title", namespace)
        assert title is not None and title.text and title.text.strip()
        assert node.findall("svg:text", namespace)
    # The linear flow provides equivalent navigation outside the SVG accessibility tree.
    ordinary_targets = {
        attrs.get("href")
        for tag, attrs in GuideMarkup(source[source.index("</svg>") + 6 :]).elements
        if tag == "a"
    }
    assert {node.attrib["href"] for node in nodes} <= ordinary_targets


def test_guide_cannot_execute_code_or_require_relaxed_csp(client):
    response = client.get("/static/architecture.html")
    policy = response.headers["Content-Security-Policy"]
    assert "script-src 'self'" in policy
    assert "style-src 'self'" in policy
    assert "'unsafe-inline'" not in policy
    for tag, attrs in GuideMarkup(response.text).elements:
        assert tag not in {"script", "style", "iframe", "object", "embed", "foreignobject"}
        assert "style" not in attrs
        assert not any(name.lower().startswith("on") for name in attrs)
        for name in ("href", "src"):
            assert not attrs.get(name, "").lower().startswith(("javascript:", "data:"))
    assert response.headers["X-Content-Type-Options"] == "nosniff"
