#!/usr/bin/env bash
# Redraw the report's figures from the stored / replayed results (CPU, no network). Optional: not part of the
# reproduction gate. Needs matplotlib and pillow (in requirements-cpu.lock). Run after
#   python -m src.evaluate --config config/cpu.yaml --device cpu
# (the ablation figure reads experiments/results/report_replay.json).
# Output goes to desa/analysis/figures/; the figures as submitted with the report are kept in report/images/.
# Fonts: the report used Lato; without it matplotlib falls back to its default font, so the images differ in
# typography only.
set -euo pipefail
cd "$(dirname "$0")/.."
python desa/analysis/plot_desa_flowchart.py        # Figure 1  fig_desa_flowchart.png
python desa/analysis/plot_hyp_vs_spec.py           # Figure 2  fig_hyp_vs_spec.png       (Exp 3b vs 4b)
python desa/analysis/plot_spec_writer_roc.py       # Figure 3  fig_spec_writer_roc.png   (Exp 4b / 4c / 4d)
python desa/analysis/plot_desa_main_compact.py     # Figures 4, 6  fig_desa_main.png, fig_code_vs_execution.png
python desa/analysis/plot_trace_example.py         # Figure 5  fig_trace_example.png     (django-14404 traces)
python desa/analysis/plot_ablations_col.py         # Figure 7  fig_ablations_col.png
