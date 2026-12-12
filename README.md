# Quiz Excel Bot

Telegram bot that converts a text quiz into an Excel workbook with a fixed eight-column template.

## Input format

Each new question can start with a number followed by a dot or a closing parenthesis. Options use Latin or Cyrillic labels A–E / А–Е. Answer labels can be English or Russian.

Example:

    1. What is the capital of Kazakhstan?
    A) Almaty
    B) Astana
    Correct answer: B

    2) Which numbers are even?
    а) 2
    б) 3
    в) 4
    Ответ: а, в

Question and option text can continue on the next line. Up to five options are supported. Correct answers for choice questions can be option letters or one-based option numbers, separated by commas.

Supported answer labels: Answer, Correct answer, Ответ, Правильный ответ.

Questions without options are exported as open-ended questions, or as fill-in-the-blank questions when an answer is supplied. Questions with options and no correct answer are exported as polls. Multiple correct choices become checkbox questions.

## Bot commands

- /start or /help — show the accepted input format.
- /preview — preview a quiz before exporting. Paste the quiz after the command, or reply to a quiz message with /preview.
- Send a quiz as a text message — receive quiz.xlsx.

## Deploy on Render

1. Create a Web Service from this repository and use its Dockerfile.
2. Set the required environment variables:
   - BOT_TOKEN — token from BotFather.
   - WEBHOOK_URL — the public HTTPS base URL of the service, for example https://your-service.onrender.com. Do not include a custom path.
3. Optionally set WEBHOOK_SECRET to a Telegram-compatible secret token to validate incoming webhook requests.
4. Deploy the service. The app listens on the port supplied by the hosting platform; PORT defaults to 10000.

The webhook URL is passed to python-telegram-bot, which registers it when the service starts.

## Run locally

Install the dependencies with python -m pip install -r requirements.txt, set BOT_TOKEN and WEBHOOK_URL, then run python main.py. Webhook mode requires a public HTTPS URL that can receive Telegram requests.

On PowerShell:

    $env:BOT_TOKEN = "your-token"
    $env:WEBHOOK_URL = "https://your-public-service.example"
    python main.py

## Excel output

The workbook keeps the template columns in this order:

1. Question Text
2. Question Type
3. Option 1
4. Option 2
5. Option 3
6. Option 4
7. Option 5
8. Correct Answer

User-provided values are written as text, so formula-like quiz content remains literal text in Excel. Quiz text is not written to application logs.
