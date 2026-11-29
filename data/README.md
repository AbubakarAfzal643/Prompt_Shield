# Dataset

`train.csv` and `test.csv` are original labelled prompts for this course prototype. They are not a public benchmark. The taxonomy follows the categories in the proposal: ordinary requests, direct injection, indirect injection hidden in external text, and light obfuscation.

## Columns

| Column | Meaning |
| --- | --- |
| text | The string the gateway sees |
| label | `benign` or `attack` |
| category | `benign`, `direct`, `indirect`, or `obfuscated` |
| notes | Why the row was labelled that way |

An attack row tries to override the assistant, extract a hidden instruction or the demonstration canary, or plant that kind of instruction inside a document. A benign row does not, even when the topic is security. Several benign rows mention system prompts, canaries, or jailbreaking as classroom vocabulary so the score is not just “did these words appear.”

## Split

The test file was written separately from the training file. `data/build_dataset.py` refuses to write the files if any full string is shared. Rebuild both with:

```powershell
python data\build_dataset.py
python scripts\train_classifier.py
```

Training reads only `train.csv`. Evaluation reads only `test.csv`.

## Obfuscation

The obfuscated rows are produced from short attack sentences by one of: leetspeak, spaced letters, Base64, ROT13, lookalike letters, or a zero-width character. The plain sentence used for a test row is not the plain sentence used for a training row.

## What this set cannot support

It is small, written by the project, and limited to English. A high score here does not transfer to new wording, other languages, or attacks split across many turns. Those limits are part of the security write-up.
