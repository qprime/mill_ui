import subprocess
import sys


def test_cli_parse_and_format(tmp_path):

    pml = """
Sheet:
  width: 400mm
  height: 600mm
  thickness: 19mm

children:
  - Rect:
      id: outer
      feature:
        type: profile
        side: outside
        depth: through
      children:
        - Frame:
            width: 50mm
            children:
              - Rect:
                  id: inner
                  feature:
                    type: pocket
                    depth: 6mm
"""

    input_file = tmp_path / "input.pml.yml"
    input_file.write_text(pml)
    result = subprocess.run(
        [sys.executable, "-m", "cli.parse_compositional_pml", input_file],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, f"CLI failed: {result.stderr}"
    assert "✓ Parse successful" in result.stderr
    assert "Sheet:" in result.stdout


def test_cli_error_on_missing_file():

    result = subprocess.run(
        [sys.executable, "-m", "cli.parse_compositional_pml", "/nonexistent/file.pml.yml"],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "not found" in result.stderr


def test_cli_error_on_invalid_pml(tmp_path):

    pml = "invalid pml syntax"

    input_file = tmp_path / "input.pml.yml"
    input_file.write_text(pml)
    result = subprocess.run(
        [sys.executable, "-m", "cli.parse_compositional_pml", input_file],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "Parse Error" in result.stderr or "error" in result.stderr.lower()


def test_cli_gold_exemplar(tmp_path):

    pml = """
Sheet:
  width: 1200mm
  height: 1200mm
  thickness: 19mm

project: acceptance_test_grid_panels

components:
  GridPanel:
    body:
      - Rect:
          id: panel_outer
          feature:
            type: profile
            side: outside
            depth: through
          children:
            - Frame:
                width: 40mm
                children:
                  - Grid:
                      rows: 2
                      cols: 2
                      gap: 10mm
                      children:
                        - Cell:
                            children:
                              - Rect:
                                  feature:
                                    type: pocket
                                    depth: 5mm

children:
  - Place:
      layout:
        Grid:
          rows: 2
          cols: 2
          gap: 100mm
      children:
        - UseComponent:
            name: GridPanel
        - UseComponent:
            name: GridPanel
        - UseComponent:
            name: GridPanel
        - UseComponent:
            name: GridPanel
"""

    input_file = tmp_path / "input.pml.yml"
    input_file.write_text(pml)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "cli.parse_compositional_pml",
            input_file,
            "--format",
            "yaml",
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, f"CLI failed: {result.stderr}"
    assert "✓ Parse successful" in result.stderr
    assert "components:" in result.stdout
    assert "UseComponent:" in result.stdout
