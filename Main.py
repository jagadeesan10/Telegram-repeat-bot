import os
import json
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import (
    Application, CommandHandler, MessageHandler, ContextTypes, filters
)

logging.basicConfig(level=logging.INFO)
TOKEN = os.environ["BOT_TOKEN"]
DATA_FILE = "data.json"


def load():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE) as f:
            return json.load(f)
    return {}


def save(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f)


DATA = load()


def cfg(chat_id):
    key = str(chat_id)
    if key not in DATA:
        DATA[key] = {
            "text": "",
            "photo": None,
            "button_text": None,
            "button_url": None,
            "interval": 3600,
            "pin": False,
            "mention": False,
            "users": {},
            "last_msg": None,
            "running": False,
        }
    return DATA[key]


async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    chat = update.effective_chat
    user = update.effective_user
    if chat.type == "private":
        return True
    member = await context.bot.get_chat_member(chat.id, user.id)
    return member.status in ("administrator", "creator")


def parse_time(s: str) -> int:
    s = s.lower().strip()
    unit = s[-1]
    num = int(s[:-1])
    return num * {"s": 1, "m": 60, "h": 3600}[unit]


async def send_repeat(context: ContextTypes.DEFAULT_TYPE):
    chat_id = context.job.chat_id
    c = cfg(chat_id)
    if not c["running"]:
        return

    # delete previous repeat message so the group stays clean
    if c["last_msg"]:
        try:
            await context.bot.delete_message(chat_id, c["last_msg"])
        except Exception:
            pass

    text = c["text"] or " "
    if c["mention"] and c["users"]:
        mentions = " ".join(
            f'<a href="tg://user?id={uid}">{name}</a>'
            for uid, name in c["users"].items()
        )
        text = f"{text}\n\n{mentions}"

    markup = None
    if c["button_text"] and c["button_url"]:
        markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton(c["button_text"], url=c["button_url"])]]
        )

    if c["photo"]:
        msg = await context.bot.send_photo(
            chat_id, c["photo"], caption=text[:1024],
            parse_mode=ParseMode.HTML, reply_markup=markup,
        )
    else:
        msg = await context.bot.send_message(
            chat_id, text, parse_mode=ParseMode.HTML, reply_markup=markup,
            disable_web_page_preview=True,
        )

    c["last_msg"] = msg.message_id
    save(DATA)

    if c["pin"]:
        try:
            await context.bot.pin_chat_message(
                chat_id, msg.message_id, disable_notification=True
            )
        except Exception:
            pass


def reschedule(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    for job in context.job_queue.get_jobs_by_name(str(chat_id)):
        job.schedule_removal()
    c = cfg(chat_id)
    if c["running"]:
        context.job_queue.run_repeating(
            send_repeat, interval=c["interval"], first=1,
            chat_id=chat_id, name=str(chat_id),
        )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Repeat Bot commands (admins only):\n"
        "/settext <message>\n"
        "/setphoto (reply to a photo)\n"
        "/removephoto\n"
        "/setbutton <button text> | <url>\n"
        "/removebutton\n"
        "/settime <10s | 5m | 12h | 24h>\n"
        "/pin on|off\n"
        "/mention on|off\n"
        "/startrepeat\n"
        "/stoprepeat\n"
        "/status"
    )


async def settext(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    text = update.message.text_html.partition(" ")[2].strip()
    if not text:
        await update.message.reply_text("Usage: /settext your message")
        return
    cfg(update.effective_chat.id)["text"] = text
    save(DATA)
    await update.message.reply_text("Text saved.")


async def setphoto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    reply = update.message.reply_to_message
    if not reply or not reply.photo:
        await update.message.reply_text("Reply to a photo with /setphoto")
        return
    cfg(update.effective_chat.id)["photo"] = reply.photo[-1].file_id
    save(DATA)
    await update.message.reply_text("Photo saved.")


async def removephoto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    cfg(update.effective_chat.id)["photo"] = None
    save(DATA)
    await update.message.reply_text("Photo removed.")


async def setbutton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    raw = update.message.text.partition(" ")[2]
    if "|" not in raw:
        await update.message.reply_text("Usage: /setbutton Button text | https://link")
        return
    label, url = [p.strip() for p in raw.split("|", 1)]
    c = cfg(update.effective_chat.id)
    c["button_text"], c["button_url"] = label, url
    save(DATA)
    await update.message.reply_text("Button saved.")


async def removebutton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    c = cfg(update.effective_chat.id)
    c["button_text"] = c["button_url"] = None
    save(DATA)
    await update.message.reply_text("Button removed.")


async def settime(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    try:
        secs = parse_time(context.args[0])
        if secs < 10:
            raise ValueError
    except Exception:
        await update.message.reply_text("Usage: /settime 10s or 5m or 12h (minimum 10s)")
        return
    chat_id = update.effective_chat.id
    cfg(chat_id)["interval"] = secs
    save(DATA)
    reschedule(context, chat_id)
    await update.message.reply_text(f"Interval set to {context.args[0]}.")


async def pin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    on = bool(context.args) and context.args[0].lower() == "on"
    cfg(update.effective_chat.id)["pin"] = on
    save(DATA)
    await update.message.reply_text(f"Pin {'on' if on else 'off'}.")


async def mention(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    on = bool(context.args) and context.args[0].lower() == "on"
    cfg(update.effective_chat.id)["mention"] = on
    save(DATA)
    await update.message.reply_text(f"Mention all {'on' if on else 'off'}.")


async def startrepeat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    chat_id = update.effective_chat.id
    cfg(chat_id)["running"] = True
    save(DATA)
    reschedule(context, chat_id)
    await update.message.reply_text("Repeating started.")


async def stoprepeat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    chat_id = update.effective_chat.id
    cfg(chat_id)["running"] = False
    save(DATA)
    reschedule(context, chat_id)
    await update.message.reply_text("Repeating stopped.")


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    c = cfg(update.effective_chat.id)
    await update.message.reply_text(
        f"Running: {c['running']}\n"
        f"Interval: {c['interval']} seconds\n"
        f"Photo: {bool(c['photo'])}\n"
        f"Button: {c['button_text']}\n"
        f"Pin: {c['pin']}\n"
        f"Mention all: {c['mention']}\n"
        f"Known users: {len(c['users'])}"
    )


async def track_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user and not user.is_bot and update.effective_chat.type != "private":
        c = cfg(update.effective_chat.id)
        c["users"][str(user.id)] = user.first_name
        save(DATA)


async def post_init(app: Application):
    for chat_id, c in DATA.items():
        if c.get("running"):
            app.job_queue.run_repeating(
                send_repeat, interval=c["interval"], first=5,
                chat_id=int(chat_id), name=chat_id,
            )


def main():
    app = Application.builder().token(TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("settext", settext))
    app.add_handler(CommandHandler("setphoto", setphoto))
    app.add_handler(CommandHandler("removephoto", removephoto))
    app.add_handler(CommandHandler("setbutton", setbutton))
    app.add_handler(CommandHandler("removebutton", removebutton))
    app.add_handler(CommandHandler("settime", settime))
    app.add_handler(CommandHandler("pin", pin))
    app.add_handler(CommandHandler("mention", mention))
    app.add_handler(CommandHandler("startrepeat", startrepeat))
    app.add_handler(CommandHandler("stoprepeat", stoprepeat))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, track_users), group=1)
    app.run_polling()


if __name__ == "__main__":
    main()
