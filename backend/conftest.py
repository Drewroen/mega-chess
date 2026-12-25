import os

os.environ.setdefault("TURN_SECONDS", "0.05")
os.environ.setdefault("RESET_SECONDS", "0.05")
os.environ.setdefault("BOTS_ENABLED", "0")  # bots off by default in tests; bot tests opt in
