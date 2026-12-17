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
