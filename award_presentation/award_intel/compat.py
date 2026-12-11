"""compat.py - small shims so the app runs on older and newer Streamlit versions."""
import streamlit as st

_v = tuple(int(x) for x in st.__version__.split(".")[:2] if x.isdigit())
# Streamlit >= 1.46 prefers width="stretch"; older versions only know use_container_width.
W = {"width": "stretch"} if _v >= (1, 46) else {"use_container_width": True}
