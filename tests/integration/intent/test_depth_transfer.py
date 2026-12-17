from pathlib import Path

from adapters.ast_to_removal import ast_to_removal_intents
from cam.compilation import prepare_face_input
from pml import parse_pml


def test_plate_features_reach_their_planner_operations():
    source = (Path(__file__).parents[2] / "fixtures" / "plate.pml.yml").read_text()
    ast = parse_pml(source)
    intents = ast_to_removal_intents(ast)
    observed = sorted(
        (i.original_id, i.hint_type, i.depth_mm(), (i.bounds.x_min, i.bounds.y_min, i.bounds.x_max, i.bounds.y_max))
        for i in intents
    )
    assert observed == [
        ("plate", "profile", 19, (20, 20, 200, 140)),
        ("plate_hole", "hole", 10, (37, 37, 43, 43)),
        ("plate_recess", "pocket", 3, (60, 50, 160, 110)),
    ]
    planner = prepare_face_input(ast, intents, kerf_mm=6.35)
    assert (planner.units, planner.kerf_width_mm) == ("mm", 6.35)
    (profile,) = planner.profiles
    (hole,) = planner.holes
    (pocket,) = planner.pockets
    assert (profile.id, profile.side, profile.depth_mm, profile.center_xy_mm) == ("plate", "outside", 19, (110, 80))
    assert (hole.id, hole.shape, hole.depth_mm, hole.center_xy_mm) == ("plate_hole", "Circle", 10, (40, 40))
    assert (pocket.id, pocket.shape, pocket.depth_mm, pocket.center_xy_mm) == ("plate_recess", "Rect", 3, (110, 80))
    assert not (planner.engraves or planner.edge_features or planner.heightfields)
