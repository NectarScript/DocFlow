
import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("Gemini API key not found.")

client = genai.Client(
    api_key=api_key,
    http_options=types.HttpOptions(
        timeout=30000
    )
)

try:
    print("1. Sending standard Gemini API request...", flush=True)

    start = time.perf_counter()

    response = client.models.generate_content(
        model="gemini-3.8-flash",
        contents="Reply with only: Hello DocFlow!"
    )

    elapsed = time.perf_counter() - start

    print("\n2. Response received:", flush=True)
    print(response.text, flush=True)
    print(f"\n3. Total time: {elapsed:.2f} seconds")

except Exception as e:
    print("\nREQUEST FAILED:", repr(e), flush=True)

finally:
    client.close()
    print("\nConnection closed.", flush=True)
