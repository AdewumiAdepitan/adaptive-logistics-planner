RUNNING GUIDE

This public repository supplies code, data, execution results and instructions.
It does not supply the unpublished main report or supplement.

Use Python 3.12 and install requirements.txt. For notebooks and plots, also
install requirements-notebook.txt. Open the planner directory.

python reproduce_paper.py          verifies saved benchmark records
python reproduce_paper.py --run    reruns all 120 combinations in a NEW folder
python analyze_paper.py            rebuilds result tables and selected decisions

Reproduce_Article.ipynb is an experiment-reproduction guide, not the manuscript.
Reusable_Logistics_Planner.ipynb runs the interactive six-method workflow.
Read planner/README.md and START_HERE.txt for setup and input instructions.
No Gurobi licence is needed. Keep assertions enabled; do not use Python -O.
