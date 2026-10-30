"""Lab 01 step 5: send six fixed prompts to /api/chat and print tokens, latency and variability.

Run from backend/ with the server running:  uv run python ../scripts/token_experiment.py --runs 3
"""

import argparse
import statistics
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "data" / "corpus" / "meridian" / "hr" / "remote_work_policy.txt"
SLOGAN = "Write a one-sentence slogan for a company that sells industrial safety equipment."
PALLET = (
    "This morning a pallet of boxed safety helmets fell from the second shelf level in the Rotterdam "
    "warehouse. Nobody was hurt, but the aisle is blocked and two boxes are damaged. What should the "
    "shift lead do first, who must be told, and what should be written down?"
)


def prompts() -> list[tuple[str, str, str, float]]:
    policy = POLICY.read_text(encoding="utf-8") if POLICY.exists() else "(remote_work_policy.txt not found)"
    return [
        ("P1", "short greeting", "Hi", 0.2),
        ("P2", "one-paragraph question", PALLET, 0.2),
        ("P3", "long pasted policy, 1 sentence", policy + "\n\nSummarise this in one sentence.", 0.2),
        ("P4", "detailed 10-step answer",
         "Explain in detail, in at least ten steps, how to inspect a fall-protection harness.", 0.2),
        ("P5", "slogan", SLOGAN, 0.0),
        ("P6", "slogan", SLOGAN, 1.0),
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()

    print(f"{'id':<4}{'description':<34}{'temp':>4}{'prompt_tok':>12}{'completion_tok':>16}"
          f"{'latency_ms':>12}{'distinct':>10}")
    with httpx.Client(base_url=args.base_url, timeout=70.0) as client:
        for pid, description, text, temperature in prompts():
            prompt_tok, completion_tok, latency, replies = [], [], [], []
            for _ in range(args.runs):
                body = {"messages": [{"role": "user", "content": text}], "temperature": temperature}
                start = time.perf_counter()
                response = client.post("/api/chat", json=body)
                elapsed = int((time.perf_counter() - start) * 1000)
                if response.status_code != 200:
                    code = response.json().get("detail", {}).get("code", response.status_code)
                    print(f"{pid:<4}{description:<34} request failed: {code}")
                    break
                data = response.json()
                prompt_tok.append(data["usage"]["prompt_tokens"])
                completion_tok.append(data["usage"]["completion_tokens"])
                latency.append(elapsed)
                replies.append(data["reply"].strip())
                time.sleep(1)
            if replies:
                print(f"{pid:<4}{description:<34}{temperature:>4}{statistics.median(prompt_tok):>12.0f}"
                      f"{statistics.median(completion_tok):>16.0f}{statistics.median(latency):>12.0f}"
                      f"{f'{len(set(replies))}/{len(replies)}':>10}")


if __name__ == "__main__":
    main()
