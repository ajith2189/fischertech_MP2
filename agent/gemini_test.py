"""
gemini_test.py - first test of the AI connection.

What it does:
  1. checks that the GEMINI_API_KEY environment variable is set
  2. lists the Gemini "flash" models your key can use
  3. asks one of them for a tiny piece of PLC code (Structured Text)
  4. prints the answer

Run it inside the agent's venv:
  cd C:\\Users\\ajith\\UNI\\Project_automation\\agent
  .\\.venv\\Scripts\\Activate.ps1
  python gemini_test.py

Optional: choose a model yourself
  python gemini_test.py gemini-2.5-flash
"""

import os
import sys

from google import genai


def pick_model(client: genai.Client) -> str:
    """Return a 'flash' model that can generate text (free tier models are flash models)."""
    names = []
    for model in client.models.list():
        actions = getattr(model, "supported_actions", None) or []
        if "flash" in model.name and "generateContent" in actions:
            names.append(model.name)

    print("Flash models available to your key:")
    for name in names:
        print("  ", name)

    if not names:
        sys.exit("No flash model found. Run again with a model name, e.g. python gemini_test.py gemini-2.5-flash")

    # prefer a plain model (no 'lite', 'preview', 'tts', 'image', 'live' variants)
    for name in names:
        if not any(word in name for word in ("lite", "preview", "tts", "image", "live", "audio")):
            return name
    return names[0]


def main() -> None:
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is not set. Run: setx GEMINI_API_KEY \"your-key\"  and open a NEW PowerShell window.")

    client = genai.Client()  # reads GEMINI_API_KEY by itself

    model = sys.argv[1] if len(sys.argv) > 1 else pick_model(client)
    print(f"\nUsing model: {model}\n")

    prompt = (
        "Write IEC 61131-3 Structured Text for CODESYS. "
        "A PROGRAM with a BOOL input bButton and a BOOL output bLamp. "
        "bLamp turns on 2 seconds after bButton becomes TRUE and turns off when bButton is FALSE. "
        "Use a TON timer. Return only the code, no explanation."
    )

    response = client.models.generate_content(model=model, contents=prompt)

    print("----- Gemini answer -----")
    print(response.text)
    print("-------------------------")


if __name__ == "__main__":
    main()
