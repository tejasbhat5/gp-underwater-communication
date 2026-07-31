"""conftest.py — project-wide pytest configuration.

Forces matplotlib to use the non-interactive 'Agg' backend so that
plotting.py functions (which call plt.subplots / plt.savefig) work in
headless CI environments and the terminal sandbox without needing a
display or Tk installation.
"""
import matplotlib
matplotlib.use("Agg")
