"""Manual smoke script -- NOT an automated test.

Run explicitly, e.g. `python manual/smoke_ai.py`. It may call a live AI
provider / read your real ANTON config. Automated tests live in tests/
and run offline with `pytest`.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


from main import load_config
from ai_client import generate_text


def main():
    config = load_config()
    response = generate_text(
        config, "Explain what a Python function is in two sentences."
    )
    print("\nANTON AI RESPONSE:\n")
    print(response)


if __name__ == "__main__":
    main()
