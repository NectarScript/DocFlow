
import os
import time
from dotenv import load_dotenv
from google import genai

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("Gemini API key not found.")

client = genai.Client(api_key=api_key)

start = time.perf_counter()
first_text = True

try:
    print("Sending request...", flush=True)

    stream = client.interactions.create(
        model="gemini-3.8-flash",
        input="Reply with only: Hello DocFlow!",
        stream=True,
        store=False
    )

    for event in stream:
        elapsed = time.perf_counter() - start

        print(
            f"\n[{elapsed:.2f}s] Event: {event.event_type}",
            flush=True
        )

        if event.event_type == "step.delta":
            if getattr(event.delta, "type", None) == "text":
                if first_text:
                    print("FIRST TEXT RECEIVED:", flush=True)
                    first_text = False

                print(event.delta.text, end="", flush=True)

        elif event.event_type == "error":
            print("ERROR:", event, flush=True)

        elif event.event_type == "interaction.completed":
            print(f"\nCompleted in {elapsed:.2f} seconds.")

finally:
    client.close()
