"""EverFit.ai multi-user support: accounts, sessions, workspaces and database connections.

Everything here is shared by the FastAPI backend (turbo_api.py), the monitoring agent
(which loads its per-run context from the application database) and the account
setup script (scripts/manage_users.py).
"""
