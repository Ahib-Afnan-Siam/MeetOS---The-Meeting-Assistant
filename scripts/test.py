import os
import logging
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("groq-test")

api_key = os.getenv("GROQ_API_KEY")
model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

if not api_key:
    raise ValueError("Missing GROQ_API_KEY")

client = Groq(api_key=api_key)

def run_test():
    log.info(f"Using model: {model}")
    log.info("Sending request to Groq...")

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "user", "content": "Reply with OK only"}
        ],
        temperature=0,
        max_tokens=5,
    )

    print(resp.choices[0].message.content)

if __name__ == "__main__":
    run_test()