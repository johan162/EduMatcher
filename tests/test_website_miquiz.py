from pathlib import Path

import pytest

from web_site import build


@pytest.fixture
def website(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    project = tmp_path / "miquiz"
    project.mkdir()
    (project / "pyproject.toml").write_text('[project]\nversion = "1.2.3"\n')
    site = tmp_path / "web_site"
    site.mkdir()
    monkeypatch.setattr(build, "REPO", tmp_path)
    monkeypatch.setattr(build, "SITE", site)
    return project


def test_miquiz_handbook_downloads_are_copied_with_their_own_version(
    website: Path,
) -> None:
    dist = website / "dist" / "docs"
    dist.mkdir(parents=True)
    names = (
        "miquiz-handbook_a4-1.2.3.pdf",
        "miquiz-handbook_b5-1.2.3.pdf",
        "miquiz-handbook_dark_a4-1.2.3.pdf",
        "miquiz-handbook_dark_b5-1.2.3.pdf",
        "miquiz-handbook-1.2.3.epub",
        "miquiz-handbook-bundle-1.2.3.zip",
    )
    for name in names:
        (dist / name).write_bytes(b"handbook")
    downloads = build.Downloads("local", "9.8.7")
    links = build.miquiz_downloads_html(downloads)
    downloads.write_sums()
    for name in names:
        assert f'href="downloads/miquiz/{name}"' in links
        assert (downloads.local_dir / "miquiz" / name).read_bytes() == b"handbook"
        assert f"miquiz/{name}" in (downloads.local_dir / "SHA256SUMS.txt").read_text()
    assert not downloads.missing


def test_miquiz_release_links_only_advertise_shipped_formats(website: Path) -> None:
    downloads = build.Downloads("release", "9.8.7")
    links = build.miquiz_downloads_html(downloads)
    assert links.count('class="na"') == 4
    assert "releases/download/v9.8.7/miquiz-handbook-1.2.3.epub" in links
    assert "releases/download/v9.8.7/miquiz-handbook-bundle-1.2.3.zip" in links
    assert "releases/download/v9.8.7/miquiz-handbook_a4-1.2.3.pdf" not in links


def test_missing_local_handbook_never_links_to_unpublished_pdf(website: Path) -> None:
    downloads = build.Downloads("auto", "9.8.7")
    links = build.miquiz_downloads_html(downloads)
    assert links.count('class="na"') == 4
    assert "releases/download/v9.8.7/miquiz-handbook-1.2.3.epub" in links
    assert "miquiz-handbook_a4-1.2.3.pdf" in downloads.missing
