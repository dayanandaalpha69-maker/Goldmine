# Goldmine

Goldmine is a Streamlit app for researching B2B leads from public web sources, with a Gemini/Groq chat and terminal chat also available. Lead research uses Gemini with Google Search grounding to find company websites and checks those sites for publicly listed business contact details.

Gemini is the default provider. Groq remains available by setting `PROVIDER=groq`.

## Features
- Terminal-based conversational AI
- LangChain integration
- Gemini-powered language model
- Reads configuration from `.env`
- Interactive chat loop
- B2B lead research by industry and location
- Public company website crawling with source links and CSV export
- Secure secret handling using `.gitignore`

## Tech Stack
- Python
- LangChain
- Google Gemini
- Groq (optional)
- VS Code
- GitHub

## Project Structure
- `app.py` — chatbot logic
- `leads.py` — Gemini Google Search and public company website research
- `streamlit_app.py` — lead research and chat browser UI
- `.env` — stores local environment variables, including the API key
- `.gitignore` — prevents sensitive files from being committed
- `README.md` — project documentation

## Prerequisites
Before you run the app, make sure you have:
- Python 3.10 or newer
- A valid Gemini API key
- A project virtual environment configured

## Installation
1. Open the project folder in VS Code
2. Create and activate a virtual environment
3. Install the required dependencies:

```bash
pip install -r requirements.txt
```

4. Create a `.env` file in the project root
5. Add your Gemini key:

```env
PROVIDER=gemini
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-3.8-flash
```

Lead research uses the same `GEMINI_API_KEY`; you do not need a separate Tavily or search API key. In the Streamlit app, choose **Lead research**, enter an industry and/or location, and click **Find leads**. The app searches for up to 20 companies, visits public company pages when permitted by `robots.txt`, and extracts role-based business emails and listed phone numbers. It shows cited search sources and contact pages for results and supports CSV export. Personal email addresses are not collected. Crawling is limited to public HTTP(S) pages, 1 MB per page, and at most a home page plus one contact/about page per company, with a one-second pause between page requests.

Google currently documents 5,000 free Google Search grounding requests per month for Gemini 3+ models, then usage may be billed. Google controls model availability, quota, and pricing, which can change; check your Google AI Studio project’s current limits and billing before using it at scale. Search requires a Gemini model that supports Google Search grounding.

## Run the App

Launch the browser chat UI:

```bash
streamlit run streamlit_app.py
```

Streamlit will print a local URL, usually `http://localhost:8501`.

For Streamlit Community Cloud, add the following under **App settings > Secrets**:

```toml
PROVIDER = "gemini"
GEMINI_API_KEY = "your_api_key_here"
GEMINI_MODEL = "gemini-3.8-flash"
```

For the terminal version:

```bash
python app.py
```

Then type your question in the terminal, for example:

```
What is the capital of India?
```

To exit the app, type:

```
exit
```

## VS Code Environment Setup
If VS Code does not load variables from `.env` automatically, enable:

```json
"python.terminal.useEnvFile": true
```

This ensures terminal sessions can read the values from the `.env` file.

## Security
Do not commit your `.env` file to GitHub. Keep your API key local and safe.

The project includes `.gitignore` entries such as:

```
.env
.venv/
__pycache__/
*.pyc
```

## GitHub Repository
https://github.com/dayanandaalpha69-maker/Goldmine.git

## Notes
This project is intended for learning, experimentation, and quick chatbot development in a local environment.

---

## Examples
Run a quick question from the command line (non-interactive):

```bash
echo "What is the capital of India?" | python app.py
```

Override model selection in `.env`:

```env
# Gemini configuration
PROVIDER=gemini
GEMINI_MODEL=gemini-3.8-flash

# Optional Groq mode
# PROVIDER=groq
# GROQ_MODEL=openai/gpt-oss-20b
```

## Badges
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-SEE_REPO-lightgrey)

## Development
Create and activate the virtual environment and install dependencies:

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Run tests:

```bash
python -m unittest test_app.py
```
