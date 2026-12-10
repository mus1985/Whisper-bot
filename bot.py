"""
Whisper - 18+ AI Companion Telegram Bot - v1 starter
Free: 10 text messages/day + 1 pic a day, pre-made characters only
Plus 499 Stars/mo: unlimited text, create own character
Premium 999 Stars/mo: + voice
Ultimate 1499 Stars/mo: + pics and 1-5 sec videos, 30 pics + 20 videos/mo included

Setup:
  1. Create bot in @BotFather, copy token
  2. cp .env.example .env and fill in TELEGRAM_TOKEN and OPENAI_API_KEY
  3. pip install -r requirements.txt
  4. python bot.py

This is a starter skeleton. Chat, limits, Stars payments and
voice/pic/video hooks are wired up, with TODOs for the AI provider.
"""
import os
import sqlite3
from datetime import date

from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

FREE_DAILY_LIMIT = 10
FREE_PICS_PER_DAY = 1

# Stars prices, matching the agreed plan
PRICES = {
    "plus": 499,      # unlimited text, create own
    "premium": 999,   # + voice
    "ultimate": 1499, # + pics and short videos
}

# Pre-made characters - all fictional adults, 18+
CHARACTERS = {
    "mia": {"name": "Mia", "desc": "Warm, playful, flirty. Loves music and late night chats.", "voice": "alloy", "pic": "characters/mia.webp"},
    "sofia": {"name": "Sofia", "desc": "Confident, teasing, direct. Loves travel and cooking.", "voice": "nova", "pic": "characters/sofia.webp"},
    "alex": {"name": "Alex", "desc": "Chilled, funny, easy to talk to. Loves films and gaming.", "voice": "onyx", "pic": "characters/alex.webp"},
    "luna": {"name": "Luna", "desc": "Sweet, curious, romantic. Loves books and stargazing.", "voice": "shimmer", "pic": "characters/luna.webp"},
}

DB_PATH = "bot.db"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            is_adult INTEGER DEFAULT 0,
            tier TEXT DEFAULT 'free',
            character TEXT DEFAULT 'mia',
            messages_today INTEGER DEFAULT 0,
            last_day TEXT,
            credits INTEGER DEFAULT 0,
            pics_left INTEGER DEFAULT 0,
            videos_left INTEGER DEFAULT 0,
            pics_today INTEGER DEFAULT 0
        )"""
    )
    # migrate old DBs that don't have pics_today yet
    try:
        conn.execute("ALTER TABLE users ADD COLUMN pics_today INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        conn.execute("ALTER TABLE users ADD COLUMN custom_name TEXT")
    except Exception:
        pass
    try:
        conn.execute("ALTER TABLE users ADD COLUMN custom_desc TEXT")
    except Exception:
        pass
    conn.commit()
    conn.close()


def get_user(user_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        today = str(date.today())
        conn.execute(
            "INSERT INTO users (user_id, last_day) VALUES (?, ?)", (user_id, today)
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    # reset daily count on a new day
    if row["last_day"] != str(date.today()):
        conn.execute(
            "UPDATE users SET messages_today=0, pics_today=0, last_day=? WHERE user_id=?",
            (str(date.today()), user_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return dict(row)


def can_chat(user):
    if user["tier"] != "free":
        return True
    return user["messages_today"] < FREE_DAILY_LIMIT


def bump_count(user_id):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "UPDATE users SET messages_today=messages_today+1 WHERE user_id=?", (user_id,)
    )
    conn.commit()
    conn.close()


async def get_ai_reply(character, user_text, custom_name=None, custom_desc=None):
    """Real OpenAI chat reply. Fictional adult characters only, 18+."""
    if character == "custom" and custom_name:
        char = {"name": custom_name, "desc": custom_desc or "A custom AI companion."}
    else:
        char = CHARACTERS.get(character, CHARACTERS["mia"])
    if not OPENAI_API_KEY:
        return f"[{char['name']}] AI key is not set yet. Add OPENAI_API_KEY and restart the bot."
    try:
        import httpx
        from openai import AsyncOpenAI
        # Pass our own httpx client to avoid the openai/httpx 'proxies' clash
        http_client = httpx.AsyncClient(timeout=60)
        client = AsyncOpenAI(api_key=OPENAI_API_KEY, http_client=http_client)
        resp = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": f"You are {char['name']}, a fictional adult AI companion for adults 18+. {char['desc']} Stay in character, be warm, flirty and natural, reply in 1-3 short messages worth of text. Never mention you are an AI model, never break character."},
                {"role": "user", "content": user_text},
            ],
            max_tokens=300,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        return f"Sorry, I had a little hiccup replying just now. Try again in a moment. ({e})"


async def generate_pic(character):
    """Generate 1 portrait pic of the character. Free pic is a clothed taster pic."""
    char = CHARACTERS.get(character, CHARACTERS["mia"])
    if not OPENAI_API_KEY:
        return None
    import httpx
    from openai import AsyncOpenAI
    http_client = httpx.AsyncClient(timeout=120)
    client = AsyncOpenAI(api_key=OPENAI_API_KEY, http_client=http_client)
    resp = await client.images.generate(
        model="dall-e-3",
        prompt=f"Photorealistic portrait of a fictional adult woman, {char['name']}, {char['desc']} Fully clothed, stylish outfit, warm smile, looking at camera, soft lighting, high quality photo.",
        size="1024x1024",
        n=1,
    )
    return resp.data[0].url


# --- Telegram handlers (python-telegram-bot v20+) ---
# Imported lazily so the file can be read without the lib installed
try:
    from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice
    from telegram.ext import (
        Application,
        CommandHandler,
        MessageHandler,
        CallbackQueryHandler,
        PreCheckoutQueryHandler,
        filters,
        ContextTypes,
    )

    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = get_user(update.effective_user.id)
        if not user["is_adult"]:
            kb = [[InlineKeyboardButton("Yes, I am 18+", callback_data="adult_yes")],
                  [InlineKeyboardButton("No, I am under 18", callback_data="adult_no")]]
            await update.message.reply_text(
                "This bot is 18+ only. Are you 18 or older?",
                reply_markup=InlineKeyboardMarkup(kb),
            )
            return
        await show_characters(update, context)

    async def show_characters(update: Update, context: ContextTypes.DEFAULT_TYPE):
        kb = [
            [InlineKeyboardButton(f"{c['name']} - {c['desc'][:40]}...", callback_data=f"char_{key}")]
            for key, c in CHARACTERS.items()
        ]
        kb.append([InlineKeyboardButton("See plans / Upgrade", callback_data="plans")])
        text = "Pick a character to chat with:\n\nFree: 10 messages a day + 1 pic a day. Send /pic to get your free pic.\nPlus 499 Stars/mo: unlimited + create your own.\nPremium 999 Stars/mo: + voice.\nUltimate 1499 Stars/mo: + pics and short videos."
        if update.callback_query:
            await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb))
        else:
            await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb))

    async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
        q = update.callback_query
        await q.answer()
        user_id = update.effective_user.id
        if q.data == "adult_yes":
            conn = sqlite3.connect(DB_PATH)
            conn.execute("UPDATE users SET is_adult=1 WHERE user_id=?", (user_id,))
            conn.commit(); conn.close()
            await show_characters(update, context)
        elif q.data == "adult_no":
            await q.edit_message_text("Sorry, this bot is 18+ only.")
        elif q.data.startswith("char_"):
            char_key = q.data.replace("char_", "")
            conn = sqlite3.connect(DB_PATH)
            conn.execute("UPDATE users SET character=? WHERE user_id=?", (char_key, user_id))
            conn.commit(); conn.close()
            char = CHARACTERS[char_key]
            # Intro: send character pic + intro message. 3 pics on intro is the goal -
            # 1 pic is in the repo now, 2 more per character are being made next.
            # For now send the portrait pic, then the intro text.
            try:
                with open(char["pic"], "rb") as f:
                    await context.bot.send_photo(chat_id=user_id, photo=f, caption=f"Hi, I'm {char['name']}. {char['desc']}")
            except Exception:
                pass
            await q.edit_message_text(f"You picked {char['name']}. Just send a message to start chatting. Send /pic for a pic of her/him, and /create to make your own character.")
        elif q.data == "plans":
            kb = [
                [InlineKeyboardButton("Plus - 499 Stars/mo", callback_data="buy_plus")],
                [InlineKeyboardButton("Premium - 999 Stars/mo", callback_data="buy_premium")],
                [InlineKeyboardButton("Ultimate - 1499 Stars/mo", callback_data="buy_ultimate")],
            ]
            await q.edit_message_text("Choose a plan (paid in Telegram Stars):", reply_markup=InlineKeyboardMarkup(kb))
        elif q.data.startswith("buy_"):
            tier = q.data.replace("buy_", "")
            price = PRICES[tier]
            # Telegram Stars: currency XTR, no provider token
            await context.bot.send_invoice(
                chat_id=user_id,
                title=f"{tier.title()} - 1 month",
                description=f"AI companion {tier} plan, 1 month",
                payload=f"sub_{tier}",
                provider_token="",
                currency="XTR",
                prices=[LabeledPrice(f"{tier} plan", price)],
            )

    async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = get_user(update.effective_user.id)
        if not user["is_adult"]:
            await update.message.reply_text("Please tap /start and confirm you are 18+ first.")
            return
        # /create flow: next message after /create is the character description
        if context.user_data.get("awaiting_create"):
            context.user_data["awaiting_create"] = False
            parts = [p.strip() for p in update.message.text.split(",")]
            name = parts[0] if parts else "My Character"
            desc = update.message.text
            conn = sqlite3.connect(DB_PATH)
            conn.execute("UPDATE users SET character='custom', custom_name=?, custom_desc=? WHERE user_id=?", (name, desc, update.effective_user.id))
            conn.commit(); conn.close()
            await update.message.reply_text(f"Done, your character {name} is ready. Just chat now and I'll reply as {name}.")
            return
        if not can_chat(user):
            await update.message.reply_text(
                "You've used your 10 free messages for today. Upgrade to Plus (499 Stars/mo) for unlimited chat - tap /start then See plans."
            )
            return
        bump_count(update.effective_user.id)
        reply = await get_ai_reply(user["character"], update.message.text, user.get("custom_name"), user.get("custom_desc"))
        await update.message.reply_text(reply)
        # TODO Premium/Ultimate: if tier is premium/ultimate, also send voice
        # with TTS in the user's chosen voice, and if ultimate, offer pics/videos
        # using credits (pic 5 credits, video 20 credits).

    async def create_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = get_user(update.effective_user.id)
        if user["tier"] == "free":
            await update.message.reply_text("Creating your own character is on Plus (499 Stars/mo). Free users can pick from Mia, Sofia, Alex and Luna. Tap /start then See plans to upgrade.")
            return
        context.user_data["awaiting_create"] = True
        await update.message.reply_text("Let's make your character. Send me one message like this:\nEmma, blonde hair, playful and caring, loves music\n\nName first, then look, then personality.")

    async def pic_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = get_user(update.effective_user.id)
        if not user["is_adult"]:
            await update.message.reply_text("Please tap /start and confirm you are 18+ first.")
            return
        # Free: 1 pic a day. Ultimate: use monthly pics_left. Plus/Premium: need Ultimate for pics.
        if user["tier"] == "free":
            if user.get("pics_today", 0) >= FREE_PICS_PER_DAY:
                await update.message.reply_text("You've used your 1 free pic for today. Upgrade to Ultimate (1499 Stars/mo) for 30 pics a month - tap /start then See plans.")
                return
        elif user["tier"] == "ultimate":
            if user.get("pics_left", 0) <= 0:
                await update.message.reply_text("You've used your pics for this month. Buy extra credits to get more.")
                return
        else:
            await update.message.reply_text("Pics are on Ultimate (1499 Stars/mo). Free users get 1 pic a day - tap /start then See plans to upgrade.")
            return
        await update.message.reply_text("Making your pic, one sec...")
        url = await generate_pic(user["character"])
        if not url:
            await update.message.reply_text("Sorry, I couldn't make a pic just now. Try again in a moment.")
            return
        conn = sqlite3.connect(DB_PATH)
        if user["tier"] == "free":
            conn.execute("UPDATE users SET pics_today=pics_today+1 WHERE user_id=?", (update.effective_user.id,))
        else:
            conn.execute("UPDATE users SET pics_left=pics_left-1 WHERE user_id=?", (update.effective_user.id,))
        conn.commit(); conn.close()
        await update.message.reply_photo(photo=url, caption=f"Here's {CHARACTERS.get(user['character'], CHARACTERS['mia'])['name']} for you.")

    async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
        # Telegram Stars payment succeeded - upgrade tier in DB
        payload = update.message.successful_payment.invoice_payload  # e.g. sub_plus
        tier = payload.replace("sub_", "") if payload.startswith("sub_") else "plus"
        if tier not in PRICES:
            tier = "plus"
        conn = sqlite3.connect(DB_PATH)
        if tier == "ultimate":
            conn.execute("UPDATE users SET tier=?, pics_left=30, videos_left=20 WHERE user_id=?", (tier, update.effective_user.id))
        else:
            conn.execute("UPDATE users SET tier=? WHERE user_id=?", (tier, update.effective_user.id))
        conn.commit(); conn.close()
        await update.message.reply_text(f"Thank you! You're now on {tier.title()}. Enjoy unlimited chat" + (" + voice" if tier in ("premium", "ultimate") else "") + (" + pics and videos" if tier == "ultimate" else "") + ".")

    async def precheckout(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.pre_checkout_query.answer(ok=True)

    def main():
        init_db()
        app = Application.builder().token(TELEGRAM_TOKEN).build()
        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("pic", pic_command))
        app.add_handler(CommandHandler("create", create_command))
        app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
        app.add_handler(CallbackQueryHandler(on_button))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
        app.add_handler(PreCheckoutQueryHandler(precheckout))
        # TODO: successful_payment handler to set tier in DB
        print("Bot running. Open it in Telegram and send /start")
        app.run_polling()

    if __name__ == "__main__":
        main()

except ImportError:
    print("Install requirements first: pip install -r requirements.txt")
