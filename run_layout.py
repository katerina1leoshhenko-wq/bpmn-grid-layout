# -*- coding: utf-8 -*-
"""Local runner for the grid-based BPMN-DI layout tool."""
from pathlib import Path

from bpmn_grid_layout import apply_layout


BASE_DIR = Path(__file__).resolve().parent

input_bpmn = BASE_DIR / "examples" / "as-is" / "input.bpmn"
layout_yaml = BASE_DIR / "examples" / "as-is" / "layout.yaml"
output_bpmn = BASE_DIR / "examples" / "as-is" / "output-local.bpmn"

apply_layout(input_bpmn, layout_yaml, output_bpmn)

print("Done:")
print(output_bpmn)
