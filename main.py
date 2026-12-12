import logging
import os
import re
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from telegram import InputFile, Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)


BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
MAX_TEXT_LENGTH = 4096
MAX_OPTIONS = 5

QUESTION_RE = re.compile(r"^\s*\d+\s*[.)]\s*(.*?)\s*$")
OPTION_RE = re.compile(r"^\s*([A-EА-Е])\s*[).]\s*(.*?)\s*$", re.IGNORECASE)
ANSWER_RE = re.compile(
    r"^(?:correct\s+answer|answer|правильный\s+ответ|ответ)\s*[:\-]\s*(.*?)\s*$",
    re.IGNORECASE,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

FORMAT_HELP = (
    "Отправьте тест обычным текстом. Пример:\n\n"
    "1. Столица Казахстана?\n"
    "а) Алматы\n"
    "б) Астана\n"
    "Ответ: б\n\n"
    "Поддерживаются варианты A–E / А–Е и ответы буквами или номерами "
    "от 1 до 5. Несколько правильных ответов укажите через запятую."
)


def _parse_correct_answer(
    raw_answer: str,
    option_count: int,
    question_number: int,
) -> str:
    if not raw_answer:
        return ""

    # For open-ended questions, the answer is free text rather than an option index.
    if option_count == 0:
        return raw_answer.strip()

    index_map = {
        "а": 1,
        "б": 2,
        "в": 3,
        "г": 4,
        "д": 5,
        "a": 1,
        "b": 2,
        "c": 3,
        "d": 4,
        "e": 5,
    }
    tokens = [token for token in re.split(r"[,;/\s]+", raw_answer.strip()) if token]
    indexes = []

    for token in tokens:
        normalized = token.casefold().strip(".()")
        if normalized in index_map:
            index = index_map[normalized]
        elif normalized.isdigit():
            index = int(normalized)
        else:
            raise ValueError(
                f"В вопросе {question_number} не распознан правильный ответ "
                f"«{token}». Укажите букву варианта или номер."
            )

        if not 1 <= index <= option_count:
            raise ValueError(
                f"В вопросе {question_number} ответ {index} не соответствует "
                f"числу вариантов ({option_count})."
            )
        if index not in indexes:
            indexes.append(index)

    return ",".join(str(index) for index in indexes)


def parse_quiz(text: str) -> list[list[str]]:
    """Parse numbered questions and their options into the Excel row format."""
    questions = []
    current = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        question_match = QUESTION_RE.match(line)
        if question_match:
            if current is not None:
                questions.append(current)
            current = {
                "text": [question_match.group(1).strip()],
                "options": [],
                "answer": "",
            }
            continue

        if current is None:
            # Also accept a single unnumbered question.
            current = {"text": [line], "options": [], "answer": ""}
            continue

        answer_match = ANSWER_RE.match(line)
        if answer_match:
            current["answer"] = answer_match.group(1).strip()
            continue

        option_match = OPTION_RE.match(line)
        if option_match:
            current["options"].append(option_match.group(2).strip())
            continue

        # Preserve wrapped question and option text instead of treating every
        # unlabelled line as a new answer choice.
        target = current["options"] if current["options"] else current["text"]
        if target:
            target[-1] = f"{target[-1]} {line}".strip()
        else:
            target.append(line)

    if current is not None:
        questions.append(current)

    parsed = []
    for question_number, question in enumerate(questions, start=1):
        question_text = " ".join(part for part in question["text"] if part).strip()
        options = question["options"]

        if not question_text:
            raise ValueError(f"У вопроса {question_number} отсутствует текст.")
        if len(options) > MAX_OPTIONS:
            raise ValueError(
                f"В вопросе {question_number} найдено больше "
                f"{MAX_OPTIONS} вариантов ответа."
            )

        correct_answer = _parse_correct_answer(
            question["answer"],
            len(options),
            question_number,
        )

        if not options:
            question_type = "Fill-in-the-Blank" if correct_answer else "Open-Ended"
        elif not correct_answer:
            question_type = "Poll"
        elif "," in correct_answer:
            question_type = "Checkbox"
        else:
            question_type = "Multiple Choice"

        padded_options = options + [""] * (MAX_OPTIONS - len(options))
        parsed.append(
            [question_text, question_type, *padded_options, correct_answer]
        )

    return parsed


def create_excel(questions: list[list[str]]) -> BytesIO:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Quiz"
    worksheet.append(
        [
            "Question Text",
            "Question Type",
            "Option 1",
            "Option 2",
            "Option 3",
            "Option 4",
            "Option 5",
            "Correct Answer",
        ]
    )

    header_fill = PatternFill(fill_type="solid", fgColor="2F5597")
    for cell in worksheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )

    # Force all generated values to remain text in Excel, including cells that
    # begin with '=' and would otherwise be interpreted as formulas by openpyxl.
    for row_number, question in enumerate(questions, start=2):
        for column_number, value in enumerate(question, start=1):
            cell = worksheet.cell(
                row=row_number,
                column=column_number,
                value=value,
            )
            if isinstance(value, str):
                cell.data_type = "s"
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions
    worksheet.row_dimensions[1].height = 30
    for column, width in {
        "A": 55,
        "B": 22,
        "C": 32,
        "D": 32,
        "E": 32,
        "F": 32,
        "G": 32,
        "H": 18,
    }.items():
        worksheet.column_dimensions[column].width = width

    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return buffer


async def start_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    if update.message:
        await update.message.reply_text(FORMAT_HELP)


async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    if not update.message or not update.message.text:
        return

    text = update.message.text
    if len(text) > MAX_TEXT_LENGTH:
        await update.message.reply_text(
            f"Текст слишком длинный. Максимум — {MAX_TEXT_LENGTH} символов."
        )
        return

    try:
        questions = parse_quiz(text)
    except ValueError as error:
        await update.message.reply_text(f"❌ {error}\n\n{FORMAT_HELP}")
        return

    if not questions:
        await update.message.reply_text(FORMAT_HELP)
        return

    logger.info("Распознано вопросов: %s", len(questions))
    excel_file = create_excel(questions)
    await update.message.reply_document(
        document=InputFile(excel_file, filename="quiz.xlsx"),
        caption=f"✅ Ваш тест готов! Всего вопросов: {len(questions)}",
    )


def _preview_text(update: Update) -> str:
    message = update.message
    if message is None:
        return ""

    replied_message = message.reply_to_message
    if replied_message and replied_message.text:
        return replied_message.text

    parts = (message.text or "").split(maxsplit=1)
    return parts[1] if len(parts) == 2 else ""


async def preview_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    if update.message is None:
        return

    text = _preview_text(update)
    if not text:
        await update.message.reply_text(
            "Добавьте текст после /preview или ответьте этой командой на сообщение с тестом."
        )
        return

    if len(text) > MAX_TEXT_LENGTH:
        await update.message.reply_text(
            f"Текст слишком длинный. Максимум — {MAX_TEXT_LENGTH} символов."
        )
        return

    try:
        questions = parse_quiz(text)
    except ValueError as error:
        await update.message.reply_text(f"❌ {error}\n\n{FORMAT_HELP}")
        return

    if not questions:
        await update.message.reply_text(FORMAT_HELP)
        return

    preview_lines = [f"✅ Распознано вопросов: {len(questions)}", ""]
    for index, question in enumerate(questions[:5], start=1):
        preview_lines.append(f"{index}. {question[0]}")
        preview_lines.append(f"   Тип: {question[1]}")
    if len(questions) > 5:
        preview_lines.append("…")

    await update.message.reply_text("\n".join(preview_lines))


def main() -> None:
    if not BOT_TOKEN:
        raise ValueError("Не задана переменная окружения BOT_TOKEN.")
    if not WEBHOOK_URL:
        raise ValueError(
            "Не задана WEBHOOK_URL — укажите публичный HTTPS-адрес сервиса."
        )

    application: Application = ApplicationBuilder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", start_command))
    application.add_handler(CommandHandler("preview", preview_command))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message)
    )

    logger.info("Запуск webhook")
    application.run_webhook(
        listen="0.0.0.0",
        port=int(os.environ.get("PORT", 10000)),
        webhook_url=WEBHOOK_URL,
        secret_token=WEBHOOK_SECRET or None,
    )


if __name__ == "__main__":
    main()
