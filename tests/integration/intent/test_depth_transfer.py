def test_integration_with_ast_to_removal():
    """Test DepthMode integrates correctly with ast_to_removal depth resolution."""
    from adapters.ast_to_removal import _resolve_depth
    from layout_ast.layout import Feature

    feature = Feature(type="profile", depth_mm=0.0, is_through=True)
    result = _resolve_depth(feature, sheet_thickness_mm=19.0)
    assert result == 19.0

    feature = Feature(type="pocket", depth_mm=6.0)
    result = _resolve_depth(feature, sheet_thickness_mm=19.0)
    assert result == 6.0
