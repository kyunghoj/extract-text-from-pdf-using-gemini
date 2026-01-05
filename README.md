# extract-text-from-pdf

Utility scripts for working with PDF content.

## Requirements

- Python 3
- `pdftk` (only for chapter splitting)
- Google Cloud credentials (only for Gemini extraction)

## Gemini-based PDF text extraction

`main.py` can pull PDFs from a GCS bucket and extract full text to Markdown via
Vertex AI Gemini.

Setup (once):

```bash
gcloud auth application-default login
gcloud config set project gemini-code-assist-448014
```

Run:

```bash
python main.py
```

Output:

- Markdown files are written under the folder configured in `LOCAL_SAVE_DIR`
  (currently the same as `SOURCE_PREFIX`).

Notes:

- The script currently sleeps between files to avoid rate limits.

## Configuration

Edit these values in `main.py` before running Gemini extraction:

- `GOOGLE_CLOUD_PROJECT`
- `GOOGLE_CLOUD_LOCATION`
- `BUCKET_NAME`
- `SOURCE_PREFIX`
- `MODEL_NAME`

## Split a PDF by chapter

Requires `pdftk` available on your PATH.

Example (Chapter 1–13 only):

```bash
python main.py --split-pdf database_reliability_engineering.pdf --output-dir dbre/chapters --first-chapter 1 --last-chapter 13
```

If `pdftk` is missing, the script will print an install hint and exit.
