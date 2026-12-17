from nesting.maxrects import MaxRectsHeuristic, maxrects_pack


def test_maxrects_basic():
    parts = [
        (100, 100, False, "p1"),
        (100, 100, False, "p2"),
        (100, 100, False, "p3"),
        (100, 100, False, "p4"),
    ]

    placements = maxrects_pack(
        parts=parts,  # type: ignore[arg-type]
        bin_width=300,
        bin_height=300,
        gap=0,
    )

    assert len(placements) == 4

    positions = [(p.x, p.y) for p in placements]
    assert len(set(positions)) == 4


def test_maxrects_with_gap():
    parts = [
        (100, 100, False, "p1"),
        (100, 100, False, "p2"),
    ]

    placements = maxrects_pack(
        parts=parts,  # type: ignore[arg-type]
        bin_width=250,
        bin_height=150,
        gap=10,
    )

    assert len(placements) == 2

    for p in placements:
        assert p.x + 100 + 10 <= 250 or p.x == placements[-1].x
        assert p.y + 100 + 10 <= 150 or p.y == placements[-1].y


def test_maxrects_rotation():
    parts = [
        (200, 100, True, "p1"),
    ]

    placements = maxrects_pack(
        parts=parts,  # type: ignore[arg-type]
        bin_width=150,
        bin_height=250,
        gap=0,
    )

    assert len(placements) == 1
    assert placements[0].rotated is True


def test_maxrects_no_rotation():
    parts = [
        (200, 100, False, "p1"),
    ]

    placements = maxrects_pack(
        parts=parts,  # type: ignore[arg-type]
        bin_width=150,
        bin_height=250,
        gap=0,
    )

    assert len(placements) == 0


def test_maxrects_heuristics():
    parts = [
        (100, 150, True, "p1"),
        (80, 120, True, "p2"),
        (60, 90, True, "p3"),
    ]

    for heuristic in MaxRectsHeuristic:
        placements = maxrects_pack(
            parts=parts,  # type: ignore[arg-type]
            bin_width=300,
            bin_height=300,
            gap=5,
            heuristic=heuristic,
        )
        assert len(placements) == 3, f"Heuristic {heuristic.name} failed"


def test_maxrects_contact_point():
    parts = [
        (50, 50, False, "p1"),
        (50, 50, False, "p2"),
        (50, 50, False, "p3"),
        (50, 50, False, "p4"),
    ]

    placements = maxrects_pack(
        parts=parts,  # type: ignore[arg-type]
        bin_width=200,
        bin_height=200,
        gap=0,
        heuristic=MaxRectsHeuristic.CONTACT_POINT,
    )

    assert len(placements) == 4

    for i, p1 in enumerate(placements):
        for j, p2 in enumerate(placements):
            if i >= j:
                continue

            x1_max = p1.x + 50
            x2_max = p2.x + 50
            y1_max = p1.y + 50
            y2_max = p2.y + 50
            overlaps = not (p1.x >= x2_max or p2.x >= x1_max or p1.y >= y2_max or p2.y >= y1_max)
            assert not overlaps, f"Parts {i} and {j} overlap"
