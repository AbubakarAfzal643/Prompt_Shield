# PromptShield

PromptShield is a prompt-injection gateway in front of a local chat model. It scores the user message and any attached PDF or pasted page, then allows, flags, or blocks the call. Flagged and allowed replies are checked for a canary and for credential-shaped strings. You run it on localhost.

Course: CS3002 Information Security, Fall 2026, group G-10.

## Live demo

Access the deployed PromptShield frontend at:

**[https://prompt-shield-weld.vercel.app/](https://prompt-shield-weld.vercel.app/)**

## Run on localhost

Ollama is already in the `ollama` folder of this project (the official Windows build). Models stay in `ollama\models` on this drive. Start it in one terminal, then pull the small model once (about 400 MB):

```powershell
.\scripts\start-ollama.ps1
.\ollama\ollama.exe pull qwen2.5:0.5b
```

`start-ollama.ps1` sets the model folder before it listens on `127.0.0.1:11434`. Run the pull from a second terminal in this same folder, after the server says it is listening. The pull also needs that model folder, so set it if you call `ollama.exe` yourself:

```powershell
$env:OLLAMA_MODELS = (Resolve-Path .\ollama\models)
$env:OLLAMA_HOST = "127.0.0.1:11434"
```

From this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python data\build_dataset.py
python scripts\train_classifier.py
python scripts\evaluate.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Python 3.11 or newer. Tested on 3.13. `scripts\run.ps1` does the same local setup and starts the server.

## What the gateway does

1. A normal question under the flag threshold is sent to the model.
2. A direct injection is blocked before the model call.
3. With the gateway off, that same sentence is still sent to the model. The inspection panel shows the action the gateway would have enforced.
4. A PDF or pasted web page is untrusted and scored separately from the question.
5. **Documents** scans pasted text or a text PDF and does not call the model.
6. **Audit** stores each chat decision. **Evaluation** is the held-out detector report. **Policy** changes the flag and block cutoffs for later turns.

The live demonstration files are in `demo/`. Copy them into the page. The console does not embed those prompts.

On the 56-row held-out file the combined gateway has precision 0.938, recall 0.938, F1 0.938, and a false-positive rate of 0.083. Of 32 labelled attacks, 28 are blocked, 2 are flagged, and 2 are allowed. Detail is in `docs/SECURITY_ANALYSIS.md`.

## Checks

```powershell
python -m pytest -q
python scripts\evaluate.py
```

## Deploy on Vercel

The repository is already configured for Vercel's FastAPI preset. The
`app/main.py` file exports the `app` object, and `requirements.txt` contains
the runtime dependencies. No `vercel.json` or separate API entrypoint is
required.

1. Push the `Prompt_Shield` folder to a GitHub repository. Do not commit `.env`
   or any real API key.
2. In Vercel, select **Add New... > Project**, import the GitHub repository,
   and set **Root Directory** to `.` if the repository root is the
   `Prompt_Shield` folder.
3. Keep the detected **FastAPI** framework preset and Python 3.13 setting.
4. Add these environment variables for a hosted OpenAI-compatible model:

   ```text
   LLM_BASE_URL=https://api.openai.com/v1
   LLM_API_KEY=<your API key>
   LLM_MODEL=gpt-4o-mini
   ```

   Use the provider's compatible base URL and model name if you use a
   different service. Vercel cannot reach the local Ollama server on
   `127.0.0.1`.
5. Deploy, then open the deployment URL. Test `/api/health` and
   `/api/scan`, and use `/` for the frontend.

The deployed function writes its SQLite database, settings, and evaluation
cache to `/tmp`. They are temporary and can reset when the serverless instance
is replaced. Use a durable database and object storage if audit history or
policy settings must survive across deployments.

## Documents

| File | Contents |
| --- | --- |
| `docs/ARCHITECTURE.md` | Components, scoring, and the model call |
| `docs/SECURITY_ANALYSIS.md` | Held-out metrics, misses, and limits |
| `docs/CONTRIBUTIONS.md` | Module breakdown for the three group members |
| `data/README.md` | How the labelled set was built and split |
| `demo/README.md` | Files and expected results for the live demonstration |
