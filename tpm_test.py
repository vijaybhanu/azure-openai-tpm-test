"""
Does a high max_completion_tokens use up your Azure OpenAI TPM limit?

Test 1: huge max output, tiny prompt   (max output = 2 x your TPM limit)
Test 2: small max output, long prompt  (prompt = about 60% of your TPM limit)

Each test sends 5 calls within a minute, with no retries, so every 429 is visible.
Python 3.9+ only. No packages to install.

    python tpm_test.py --deployment tpm-test --tpm 10000
"""
import argparse
import csv
import getpass
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import urlsplit

CALLS = 5
SHORT_PROMPT = "Reply with one short sentence about the weather."
OUTPUT_FILE = "tpm_results.csv"
FIELDS = ["test", "call", "time", "max_output", "status", "input_tokens",
          "output_tokens", "total_tokens", "limit_tokens", "remaining_tokens",
          "finish_reason", "error"]


def base_url(endpoint):
    """Keep only https://host, whatever form of the endpoint was pasted."""
    parts = urlsplit(endpoint.strip().strip('"'))
    local = parts.hostname in ("localhost", "127.0.0.1")
    if not parts.hostname or (parts.scheme != "https" and not local):
        raise SystemExit("The endpoint should start with https://")
    return f"{parts.scheme}://{parts.netloc}"


def send(url, key, deployment, prompt, max_output, reasoning):
    body = {
        "model": deployment,
        "messages": [{"role": "user", "content": prompt}],
        "max_completion_tokens": max_output,
    }
    if reasoning != "off":
        body["reasoning_effort"] = reasoning
    request = urllib.request.Request(
        url + "/openai/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "api-key": key})
    try:
        with urllib.request.urlopen(request, timeout=60) as r:
            return r.status, r.headers, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode("utf-8", "replace")
    except OSError as e:
        raise SystemExit(f"\nCould not connect: {e}")


def to_row(test, call, max_output, status, headers, text):
    try:
        data = json.loads(text)
    except ValueError:
        data = {}
    usage = data.get("usage") or {}
    choices = data.get("choices") or [{}]
    error = data.get("error")
    message = error.get("message", "") if isinstance(error, dict) else str(error or "")
    if status != 200 and not message:
        message = text
    return {
        "test": test, "call": call, "time": datetime.now().strftime("%H:%M:%S"),
        "max_output": max_output, "status": status,
        "input_tokens": usage.get("prompt_tokens", ""),
        "output_tokens": usage.get("completion_tokens", ""),
        "total_tokens": usage.get("total_tokens", ""),
        "limit_tokens": headers.get("x-ratelimit-limit-tokens", ""),
        "remaining_tokens": headers.get("x-ratelimit-remaining-tokens", ""),
        "finish_reason": choices[0].get("finish_reason", ""),
        "error": " ".join(message.split())[:300],
    }


def conclusion(rows):
    first = [r for r in rows if r["test"] == 1]
    second = [r for r in rows if r["test"] == 2]
    blocked_1 = [r for r in first if r["status"] == 429]
    blocked_2 = [r for r in second if r["status"] == 429]
    if any(r["status"] not in (200, 429) for r in rows):
        return "Unclear: there were errors other than 429."
    if any("token" not in r["error"].lower() for r in blocked_1 + blocked_2):
        return "Unclear: a 429 was not about tokens. Try a larger --gap."
    if blocked_1:
        return ("Test 1 was blocked although it used few tokens. "
                "This suggests the max output setting counts.")
    if not blocked_2:
        return ("Unclear: test 2 never hit the limit. "
                "Check that --tpm matches your deployment.")
    return ("Long prompts hit the limit. The max output setting did not. "
            "This suggests max output is not reserved against TPM.")


def main():
    p = argparse.ArgumentParser(description="Test how Azure OpenAI counts tokens against TPM.")
    p.add_argument("--deployment", default="tpm-test", help="deployment name")
    p.add_argument("--tpm", type=int, default=10000, help="TPM limit of the deployment")
    p.add_argument("--reasoning", default="minimal",
                   help='reasoning effort, or "off" for non-reasoning models')
    p.add_argument("--gap", type=float, default=12, help="seconds between calls")
    p.add_argument("--wait", type=float, default=120, help="seconds between tests")
    args = p.parse_args()

    url = base_url(os.environ.get("AZURE_OPENAI_ENDPOINT") or input("Endpoint: "))
    key = (os.environ.get("AZURE_OPENAI_API_KEY")
           or getpass.getpass("API key (hidden): ")).strip()

    long_prompt = "weather " * int(args.tpm * 0.6) + "Reply with one word."
    tests = [
        (1, "huge max output, tiny prompt", SHORT_PROMPT, args.tpm * 2),
        (2, "small max output, long prompt", long_prompt, 1000),
    ]

    rows = []
    for number, title, prompt, max_output in tests:
        if rows:
            print(f"\nWaiting {args.wait:g} seconds for the limit to refill...")
            time.sleep(args.wait)
        print(f"\nTEST {number}: {title} (max_completion_tokens = {max_output})")
        print(f"{'call':<6}{'status':<8}{'used':<8}remaining TPM")
        for call in range(1, CALLS + 1):
            started = time.monotonic()
            row = to_row(number, call, max_output,
                         *send(url, key, args.deployment, prompt, max_output, args.reasoning))
            rows.append(row)
            print(f"{call:<6}{row['status']:<8}{str(row['total_tokens'] or '-'):<8}"
                  f"{row['remaining_tokens'] or '-'}")
            if row["error"]:
                print("      " + row["error"])
            if row["status"] in (400, 401, 403, 404):
                raise SystemExit("\nStopped: this is a setup problem, not a rate limit.")
            if call < CALLS:
                time.sleep(max(0, args.gap - (time.monotonic() - started)))

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    print("\nRESULT")
    for number, title, _, _ in tests:
        statuses = [r["status"] for r in rows if r["test"] == number]
        print(f"Test {number} ({title}): {statuses.count(200)} passed, {statuses.count(429)} got 429")
    print(conclusion(rows))
    print(f"\nSaved: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
