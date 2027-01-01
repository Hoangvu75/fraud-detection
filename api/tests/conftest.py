import os

os.environ.setdefault("MODEL_ENDPOINT", "fraud")
os.environ.setdefault("MODEL_VERSION", "1")
os.environ.setdefault("ASK_ABOVE", "0.02")
os.environ.setdefault("BLOCK_ABOVE", "0.27")
os.environ.setdefault("ASK_ONE_IN", "20")
os.environ.setdefault("RULE_AMOUNT", "2000000")
os.environ.setdefault("RULE_PAYMENTS", "4")
