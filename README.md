# Azure OpenAI TPM test

**Does a high `max_completion_tokens` use up your Azure OpenAI tokens-per-minute (TPM) limit, even when the answer is short?**

In my test, no: long prompts hit the limit, and the max output setting didn't.

Two Microsoft pages give different answers:

- The [quota guide](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/quota) says only actual input and generated tokens count.
- The [Dev Proxy page on LLM rate limits](https://learn.microsoft.com/en-us/microsoft-cloud/dev/dev-proxy/concepts/llm-rate-limits) says the full `max_tokens` value counts.

This script lets you check your own deployment.

## What it does

It runs two tests. Each one sends 5 calls, 12 seconds apart, with no retries.

| Test | Max output | Prompt | If max output counts | If only real tokens count |
|---|---|---|---|---|
| 1 | 2 x your TPM limit | Tiny | 429 | All pass |
| 2 | 1,000 | About 60% of your TPM limit | 429 | 429 |

Test 2 is the control. It shows that the limit really is enforced.

## My results

`gpt-5-mini` (2025-08-07), 10,000 TPM, December 7, 2026.

**Test 1: max output 20,000, tiny prompt**

5 of 5 passed, about 30 tokens each. Remaining TPM was 9,985 every time.

**Test 2: max output 1,000, long prompt**

| Call | Status | Tokens used | Remaining TPM |
|---|---|---|---|
| 1 | 200 | 6,022 | 3,989 |
| 2 | 200 | 6,022 | -63 |
| 3 | 200 | 6,021 | -4,078 |
| 4 | **429** | - | -2,081 |
| 5 | **429** | - | -74 |

**What I take from it**

- Long prompts hit the limit. The max output setting did not.
- The balance refilled by about 2,000 tokens every 12 seconds, which is 10,000 per minute.
- The balance went below zero before calls were blocked. It looks like a call is accepted while any balance is left. That is my reading of the numbers, not documented behaviour.

I ran the two tests separately, with an earlier version of this script that sent the same requests.

## Run it

You need Python 3.9 or later. There is nothing to install.

1. Create a **separate** test deployment with a low limit, such as 10K TPM. Use Standard or Global Standard. Do not use a deployment that an app depends on, because test 2 triggers 429s on purpose.
2. Run the script:

   ```
   python tpm_test.py --deployment tpm-test --tpm 10000
   ```

3. Enter your endpoint (`https://<resource>.openai.azure.com`) and API key when asked. The key is hidden and is not saved.
4. Delete the test deployment when you finish.

It takes about 4 minutes. At 10K TPM, it sends up to about 30,000 input tokens.

### Options

| Option | Default | Meaning |
|---|---|---|
| `--deployment` | `tpm-test` | Deployment name |
| `--tpm` | `10000` | TPM limit of the deployment |
| `--reasoning` | `minimal` | Reasoning effort. Use `off` for non-reasoning models |
| `--gap` | `12` | Seconds between calls |
| `--wait` | `120` | Seconds between tests |

You can also set `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` as environment variables.

Results are saved to `tpm_results.csv`. Error messages in that file can include your deployment name and region, so check it before sharing.

## Limits of this test

- My results are from one model and one deployment on one day. Yours may differ.
- It tests long prompts, not long outputs.
- Microsoft can change this behaviour at any time.

If you run it on another model or region, open an issue with your results.
