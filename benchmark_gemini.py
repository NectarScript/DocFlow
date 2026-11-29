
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
        timeout=15000,
        retry_options=types.HttpRetryOptions(
            attempts=1
        )
    )
)

models = [
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.8-flash"
]

try:
    for model in models:

        print(f"\nTesting: {model}", flush=True)

        start = time.perf_counter()

        try:
            response = client.models.generate_content(
                model=model,
                contents="Reply with exactly: OK"
            )

            elapsed = time.perf_counter() - start

            print(f"SUCCESS: {elapsed:.2f} seconds")
            print("Response:", response.text)

        except Exception as e:
            elapsed = time.perf_counter() - start

            print(f"FAILED: {elapsed:.2f} seconds")
            print("Error:", repr(e))

finally:
    client.close()
