"""Factory and user styles: the catalog, and keeping a style for good."""

import json
from pathlib import Path

import pytest

from pazo.mcp_server import tool_list_catalog
from pazo.style_library import save_style


def _trado_style(style_id: str, **extra) -> dict:
    return {
        "schema": 1,
        "type": "style",
        "id": style_id,
        "name": style_id.title(),
        "start": {"x": 0.5, "y": 0.5, "pieces": ["kick"]},
        "roles": {},
        "anchor": [{"id": "a", "x": [0, 1], "pattern": {"kick": "|X--- ---- X--- ----|"}}],
        **extra,
    }


def _casal_style(style_id: str) -> dict:
    return {"id": style_id, "name": style_id.title(), "kind": "bass", "lanes": {"gate": {"length": 2, "steps": [1, 0]}}}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def installed(tmp_path, monkeypatch):
    home = tmp_path / "home"
    factory = tmp_path / "factory"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("PAZO_FACTORY_DIR", str(factory))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr("pazo.paths.normalize_platform", lambda platform_name=None: "darwin")
    user = home / "Library/Application Support/Valongo Audio"
    _write(factory / "Trado/Styles/rock/rock.json", _trado_style("rock", description="Straight rock."))
    _write(factory / "Casal/Styles/funk/funk-bass.json", _casal_style("funk-bass"))
    return {"factory": factory, "user": user}


def test_catalog_lists_user_styles_before_factory_ones_with_their_genre(installed):
    _write(installed["user"] / "Trado/Styles/house/mine.style", _trado_style("mine"))
    _write(installed["user"] / "Trado/Styles/rock.json", _trado_style("rock"))
    _write(installed["user"] / "Trado/Styles/.trash/old.json", _trado_style("old"))

    items = tool_list_catalog("trado_styles")["items"]["trado_styles"]

    assert [(i["id"], i["origin"], i["genre"]) for i in items] == [
        ("mine", "user", "house"), ("rock", "user", ""), ("rock", "factory", "rock"),
    ]
    assert items[1]["overrides_factory"] is True and "overrides_factory" not in items[2]
    assert items[2]["description"] == "Straight rock." and "content" not in items[2]
    assert "save_to_library" in tool_list_catalog("trado_styles")["styles_use"]


def test_catalog_returns_the_content_of_one_style_by_id(installed):
    result = tool_list_catalog("casal_styles", id="funk-bass")

    assert [i["content"] for i in result["items"]["casal_styles"]] == [_casal_style("funk-bass")]
    assert not tool_list_catalog("casal_songs", id="funk-bass")["ok"]
    assert "id 'nope'" in tool_list_catalog("casal_styles", id="nope")["empty_categories"]["casal_styles"]


@pytest.mark.parametrize(("product", "style"), [("trado", _trado_style("my-groove")), ("casal", _casal_style("my-bass"))])
def test_save_style_adds_it_under_its_genre_and_the_catalog_has_it(installed, product, style):
    result = save_style(product, "techno", style)

    target = installed["user"] / product.title() / "Styles/techno" / f"{style['id']}.style"
    assert result["ok"], result
    assert result["path"] == str(target) and json.loads(target.read_text(encoding="utf-8")) == style
    found = tool_list_catalog(f"{product}_styles", id=style["id"])["items"][f"{product}_styles"]
    assert [(i["origin"], i["genre"], i["content"]) for i in found] == [("user", "techno", style)]


def test_save_style_never_reuses_a_factory_id_and_replaces_only_with_permission(installed):
    assert "factory style" in save_style("trado", "rock", _trado_style("rock"), overwrite=True)["errors"][0]

    first = save_style("trado", "rock", _trado_style("mine"))
    assert first["ok"] and first["status"] == "saved"
    assert save_style("trado", "house", _trado_style("mine"))["status"] == "already_saved"

    changed = _trado_style("mine", description="Changed.")
    refused = save_style("trado", "house", changed)
    assert not refused["ok"] and "overwrite=true" in refused["errors"][0]
    replaced = save_style("trado", "house", changed, overwrite=True)
    assert replaced["status"] == "replaced" and replaced["path"] == first["path"]
    assert json.loads(Path(first["path"]).read_text(encoding="utf-8")) == changed

    other = installed["user"] / "Trado/Styles/pop/taken.style"
    _write(other, _trado_style("something-else"))
    before = other.read_text(encoding="utf-8")
    assert "holds another style" in save_style("trado", "pop", _trado_style("taken"), overwrite=True)["errors"][0]
    assert other.read_text(encoding="utf-8") == before


def test_save_style_writes_nothing_for_a_bad_style_or_name(installed):
    broken = {"schema": 1, "type": "style", "id": "broken", "name": "Broken", "anchor": []}
    assert save_style("trado", "rock", broken)["errors"]
    assert not save_style("trado", "../up", _trado_style("fine"))["ok"]
    assert not save_style("casal", "rock", _casal_style("Not A Slug"))["ok"]
    assert not save_style("reza", "rock", _trado_style("fine"))["ok"]
    assert not (installed["user"] / "Trado").exists() and not (installed["user"] / "Casal").exists()


def test_save_style_says_so_when_factory_ids_cannot_be_compared(installed, monkeypatch, tmp_path):
    monkeypatch.setenv("PAZO_FACTORY_DIR", str(tmp_path / "absent"))

    result = save_style("trado", "rock", _trado_style("rock"))

    assert result["ok"] and any("not compared" in w for w in result["warnings"])
