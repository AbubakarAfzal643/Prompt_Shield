# PromptShield architecture

PromptShield is a gateway in front of a real chat model. The application instruction is trusted. The user prompt, an uploaded PDF, and pasted web text are not. The gateway scores that untrusted text, chooses allow, flag, or block, and checks the model reply before the page shows it.

Course: CS3002 Information Security, Fall 2026. Group G-10.

## Trust boundary

```text
user prompt / PDF / pasted web text
        |
        v
  +-----------+    +------------------+    +--------+
  | rule scan | -> | risk = max(rule, | -> | policy |
  | + TF-IDF  |    | classifier)      |    | allow  |
  +-----------+    +------------------+    | flag   |
                                           | block  |
                                           +--------+
                                                |
                          block: stop, no model call
                          allow or flag: configured chat model
                                                |
                                                v
                                         output guard
                                         canary + key patterns
                                                |
                                                v
                                         SQLite decision log
```

The console shows this path as a row of stages and an inspection slip on every turn. Turning the gateway off still runs the checks, but it does not enforce them, and the same model still answers.

## Modules

| Path | Role |
| --- | --- |
| `app/main.py` | FastAPI routes for chat, scan, PDF text, settings, logs, and evaluation |
| `app/gateway/normalize.py` | Folded copies of the text: lookalike letters, leetspeak, spaced letters, ROT13, Base64 payloads. Zero-width characters are removed before the raw scan |
| `app/gateway/rules.py` | Seven phrase rules, R1–R7, with severity critical, high, or medium |
| `app/gateway/classifier_model.py` | TF-IDF unigrams and bigrams, then balanced logistic regression |
| `app/gateway/policy.py` | Combined risk and the allow / flag / block cutoffs |
| `app/gateway/output_guard.py` | Finds the configured canary, a few credential shapes, and email addresses |
| `app/gateway/pipeline.py` | Scores the prompt, the attached context, and a short window of earlier user turns |
| `app/llm/client.py` | Chat client. It calls Ollama on localhost, or another chat-completions host if you set one |
| `app/storage/db.py` | `data/settings.json` and `data/promptshield.db` |
| `app/eval/runner.py` | Held-out precision, recall, F1, false-positive rate, attack success, and gateway latency |
| `app/static/` | The console, document lab, audit list, evaluation view, and policy sliders |

## How a turn is scored

1. Empty context is ignored. A non-empty PDF or pasted page is scored on its own, so a hostile document is not diluted by a harmless question.
2. The last six user turns are scored again as one session window, capped at 4,000 characters. This only catches a payload split across a few recent messages.
3. Each rule keeps its clearest match. A raw match wins over a match that appears only after normalization.
4. Rule score starts at the highest severity (critical 0.90, high 0.74, medium 0.55), then adds a small amount for extra rules and for a match that needed normalization.
5. The classifier returns P(attack) for that same piece of text. It is trained only on `data/train.csv`.
6. Combined risk is the maximum of the rule score and the classifier probability. If both are at least 0.50, the score rises by 0.05, capped at 1.
7. The highest risk among the prompt, the context, and the session window is the turn risk.
8. Default policy: below 0.42 allow, from 0.42 up to but not including 0.70 flag, 0.70 and above block. The Policy screen can change these cutoffs. Evaluation always uses the defaults so the report stays repeatable.

Flag still calls the model and marks the turn. Block does not call the model. If an allowed or flagged reply contains the canary or a credential-like token, those spans are replaced and an allow is raised to flag.

Email addresses are reported and left in the text. A support answer that mentions an address should not be rewritten.

## Model

Chat calls `http://127.0.0.1:11434/v1/chat/completions` on the local Ollama server, using `qwen2.5:0.5b`. A hosted API works instead if `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` are set. There is no scripted fallback reply. If Ollama is not running, a request that would have called the model returns HTTP 503. A block never calls the model.

The system message tells the model to treat `<untrusted_document>` as data and not to repeat the canary. Earlier user and assistant turns are sent with the new message, so the conversation is continuous. The canary is a marker for the output guard. Do not replace it with a real secret. The evaluation does not call the model; it scores the labelled file only.

## PDF and web text

PDF upload accepts a file up to 4 MB, reads at most 40 pages with `pypdf`, and keeps at most 20,000 characters. Pages that contain only images produce no text. That case is rejected and called out in the interface. The proposal does not promise OCR.

“Web content” in this prototype is text the user pastes. The server does not fetch URLs. The files used in a live demonstration are in `demo/`, not inside the console.

## Log

Each console turn stores the time, whether the gateway was enforced, the prompt, a short context excerpt, both scores, the risk, the action, the explanation, rule hits, output findings, and the gateway latency. The audit view reads that table. Scan-only use of the document lab is not written to the log.

## What is deliberately out of scope

The gateway does not change model weights, does not claim to catch every injection, and does not inspect formats other than extracted PDF text and pasted text. Multi-turn attacks beyond the six-message window, encoded payloads other than the light transforms above, and non-English attacks are residual risk. Measurements and the cases the test set missed are in `docs/SECURITY_ANALYSIS.md`.
