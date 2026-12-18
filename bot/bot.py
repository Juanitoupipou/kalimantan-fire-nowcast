"""Telegram bot for the Kalimantan fire-risk demo.

Users share their location; the bot answers with the next-day risk level for their 28 km cell and can
send alerts to subscribers. The data are the past test days exported by the notebook (docs/data), so a
"demo date" replaces "today". In a live version, /alerts would run automatically every evening.

Run:  TELEGRAM_TOKEN=xxx python bot.py      (optional: RISK_DATA=../docs/data  ADMIN_IDS=12345)
"""
import json
import logging
import os
from pathlib import Path

from telegram import KeyboardButton, ReplyKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from risk_lookup import RiskData

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
DATA = RiskData(os.environ.get("RISK_DATA", Path(__file__).resolve().parent.parent / "docs" / "data"))
SUBS_FILE = Path(os.environ.get("SUBSCRIBERS", Path(__file__).resolve().parent / "subscribers.json"))
ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()}
DEFAULT_DATE = DATA.demo_dates[0] if DATA.demo_dates else DATA.dates[0]

LOCATION_KEYBOARD = ReplyKeyboardMarkup([[KeyboardButton("📍 Share my location", request_location=True)]],
                                        resize_keyboard=True)


def load_subs():
    return json.loads(SUBS_FILE.read_text()) if SUBS_FILE.exists() else {}


def save_subs(subs):
    SUBS_FILE.write_text(json.dumps(subs, indent=1))


def user_date(context):
    return context.chat_data.get("date", DEFAULT_DATE)


async def reply(update: Update, text: str, **kw):
    await update.effective_message.reply_text(text, parse_mode=ParseMode.MARKDOWN, **kw)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply(update,
                "🔥 *Kalimantan Fire Risk*\n\n"
                "I tell you the fire risk for the next day around your location in Borneo "
                "(Low, Moderate, High or Extreme), with the main reasons.\n\n"
                "1. Tap *Share my location* below (or send `/risk -2.5 115.0`).\n"
                "2. Send /subscribe to receive alerts when your area reaches High or Extreme.\n\n"
                f"Demo mode: the data are past days. Current demo day: *{user_date(context)}*. "
                "Change it with `/date 2023-09-15`, see good examples with /demo.\n\n"
                f"_{DATA.disclaimer}_",
                reply_markup=LOCATION_KEYBOARD)


async def on_location(update: Update, context: ContextTypes.DEFAULT_TYPE):
    loc = update.effective_message.location
    cell = DATA.cell_at(loc.latitude, loc.longitude)
    context.chat_data["cell"] = cell
    await reply(update, DATA.message(cell, user_date(context)))
    if cell is not None:
        await reply(update, "Send /subscribe to get an alert when this area reaches High or Extreme risk.")


async def risk_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) == 2:
        try:
            lat, lon = float(context.args[0]), float(context.args[1])
        except ValueError:
            return await reply(update, "Usage: `/risk <latitude> <longitude>`, e.g. `/risk -2.5 115.0`")
        context.chat_data["cell"] = DATA.cell_at(lat, lon)
    if "cell" not in context.chat_data:
        return await reply(update, "Share your location first, or send `/risk -2.5 115.0`.", reply_markup=LOCATION_KEYBOARD)
    await reply(update, DATA.message(context.chat_data["cell"], user_date(context)))


async def date_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        return await reply(update, f"Current demo day: *{user_date(context)}*. Change it with `/date 2023-09-15`.")
    d = DATA.nearest_date(context.args[0])
    context.chat_data["date"] = d
    note = "" if d == context.args[0] else " (nearest available dry-season day)"
    await reply(update, f"Demo day set to *{d}*{note}.")
    if context.chat_data.get("cell") is not None:
        await reply(update, DATA.message(context.chat_data["cell"], d))


async def demo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not DATA.demo_dates:
        return await reply(update, "No suggested days in the data.")
    await reply(update, "Days with many fires, most of them flagged the day before:\n" +
                "\n".join(f"• `/date {d}`" for d in DATA.demo_dates))


async def subscribe(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cell = context.chat_data.get("cell")
    if cell is None:
        return await reply(update, "Share a location inside Borneo first.", reply_markup=LOCATION_KEYBOARD)
    subs = load_subs()
    subs[str(update.effective_chat.id)] = cell
    save_subs(subs)
    lat, lon = DATA.cells[cell]
    await reply(update, f"✅ Subscribed for the cell {lat:.2f}°, {lon:.2f}°. You will get an alert when it reaches High or Extreme risk. /unsubscribe to stop.")


async def unsubscribe(update: Update, context: ContextTypes.DEFAULT_TYPE):
    subs = load_subs()
    subs.pop(str(update.effective_chat.id), None)
    save_subs(subs)
    await reply(update, "Unsubscribed.")


async def alerts_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Simulates the evening job: alert every subscriber whose cell is High or Extreme on the given day."""
    if ADMIN_IDS and update.effective_user.id not in ADMIN_IDS:
        return await reply(update, "Only the demo admin can send alerts.")
    d = DATA.nearest_date(context.args[0]) if context.args else user_date(context)
    sent = 0
    for chat_id, cell in load_subs().items():
        if DATA.risk(cell, d)["level"] >= 2:
            await context.bot.send_message(int(chat_id), "⚠️ *Fire risk alert*\n\n" + DATA.message(cell, d),
                                           parse_mode=ParseMode.MARKDOWN)
            sent += 1
    await reply(update, f"Alerts for {d}: sent to {sent} subscriber(s) in High or Extreme cells.")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply(update, "/risk – risk at your location\n/date YYYY-MM-DD – change the demo day\n/demo – suggested days\n"
                        "/subscribe – receive alerts\n/unsubscribe – stop alerts\n/alerts [YYYY-MM-DD] – send the alerts of a day (admin)")


def main():
    app = Application.builder().token(os.environ["TELEGRAM_TOKEN"]).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("risk", risk_cmd))
    app.add_handler(CommandHandler("date", date_cmd))
    app.add_handler(CommandHandler("demo", demo_cmd))
    app.add_handler(CommandHandler("subscribe", subscribe))
    app.add_handler(CommandHandler("unsubscribe", unsubscribe))
    app.add_handler(CommandHandler("alerts", alerts_cmd))
    app.add_handler(MessageHandler(filters.LOCATION, on_location))
    logging.info("bot running; demo day %s; %d cells", DEFAULT_DATE, len(DATA.cells))
    app.run_polling()


if __name__ == "__main__":
    main()
