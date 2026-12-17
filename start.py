# start.py

import subprocess
import sys

print("=== Running test.py ===")

result = subprocess.run(
    ["python", "test.py"],
    capture_output=True,
    text=True
)

print(result.stdout)
print(result.stderr)

print("=== Starting terminal ===")

subprocess.run(["python", "terminal.py"])
