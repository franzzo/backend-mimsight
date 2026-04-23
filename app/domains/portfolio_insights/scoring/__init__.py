"""Portfolio Insights — scoring package.

All modules except weights.py are pure functions: dataclass inputs, dataclass outputs, no DB access.
weights.py is the sole DB-touching module (tenant config resolver).
"""
