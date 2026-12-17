from argparse import Namespace

import pytest

from cam.config import load_config


def test_explicit_environment_is_isolated_and_cli_takes_precedence(tmp_path, monkeypatch):
    (tmp_path / "config.json").write_text('{"material_name": "oak", "safe_z_mm": 6}')
    monkeypatch.setenv("CAM_SAFE_Z", "99")
    monkeypatch.setenv("CAM_MATERIAL", "plywood")
    inherited = load_config(search_paths=[tmp_path])
    assert (inherited.safe_z_mm, inherited.material_name) == (99.0, "plywood")
    isolated = load_config(search_paths=[tmp_path], env={})
    assert (isolated.safe_z_mm, isolated.material_name) == (6.0, "oak")
    supplied = {"CAM_SAFE_Z": "7"}
    explicit = load_config(search_paths=[tmp_path], env=supplied)
    assert (explicit.safe_z_mm, explicit.material_name) == (7.0, "oak")
    cli = load_config(search_paths=[tmp_path], env=supplied, cli_args={"safe_z_mm": 8})
    assert (cli.safe_z_mm, cli.material_name) == (8.0, "oak")


def test_first_file_nested_tolerances_and_cli_namespace(tmp_path):
    first = tmp_path / "preferred"
    first.mkdir()
    (tmp_path / "config.json").write_text('{"safe_z_mm": 99}')
    (first / "config.json").write_text(
        '{"safe_z_mm": 4, "merge_epsilon_mm": 5, "tolerances": {"merge_epsilon_mm": 0.25}}'
    )
    config = load_config(
        search_paths=[first, tmp_path],
        env={"JOB_Z_REF": "BOTTOM", "JOB_POCKET_STRATEGY": "raster"},
        prefix="JOB_",
        cli_args=Namespace(material_name=" ", pocket_finish_perimeter="off", safe_z_mm=None),
    )
    saved = config.as_dict()
    assert saved["safe_z_mm"] == 4
    assert saved["merge_epsilon_mm"] == 0.25
    assert saved["z_reference"] == "bottom"
    assert saved["pocket_strategy"] == "raster"
    assert saved["material_name"] is None
    assert saved["pocket_finish_perimeter"] is False


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("merge_epsilon_mm", -1),
        ("min_overlap_ratio", "nan"),
        ("z_reference", "center"),
        ("pocket_strategy", "random"),
        ("pocket_finish_perimeter", "maybe"),
    ],
)
def test_reject_invalid_cam_override_with_field_name(tmp_path, field, value):
    with pytest.raises(ValueError, match=f"Invalid value for {field}"):
        load_config(search_paths=[tmp_path], env={}, cli_args={field: value})


def test_explicit_config_file_failure_stops_lookup(tmp_path):
    path = tmp_path / "job.json"
    with pytest.raises(FileNotFoundError, match=r"job\.json"):
        load_config(config_path=path, env={})
    path.write_text("[]")
    with pytest.raises(ValueError, match="object at the top level"):
        load_config(config_path=path, env={})
