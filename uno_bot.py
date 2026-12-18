import os
import random
import threading
import logging
from flask import Flask
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultCachedSticker,
    InlineQueryResultArticle,
    InputTextMessageContent,
)
from telegram.ext import (
    Application,
    CommandHandler,
    InlineQueryHandler,
    ChosenInlineResultHandler,
    ContextTypes,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ==================== CONFIG ====================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
PORT = int(os.environ.get("PORT", 10000))

# Admin / Owner IDs (सिर्फ यही /admin और DM ON/OFF चला सकते हैं)
ADMIN_IDS = {8707763476}

# DM में गेम खेलने का ग्लोबल स्विच (Default: ON)
bot_dm_enabled = True

# आपकी चारों कलर स्टिकर IDs
COLOR_STICKERS = {
    "RED": "CAACAgUAAxkBAAEJurdrJUPjDjVdUSUzQ8AGzl1_DQyi3AAChicAAjyEMVVc2N8Bx2EVZz0E",
    "GREEN": "CAACAgUAAxkBAAEJurtrJUQFvHoqavXLXsIj1PecBoLjTwACOiUAApRSKFWlJNS-IIKryj0E",
    "BLUE": "CAACAgUAAxkBAAEJur9rJUQZ3QwNA1rHQ5a88MXfKPg-4AACIyYAAi6eMFU0EPQtyOtnQD0E",
    "YELLOW": "CAACAgUAAxkBAAEJusVrJUQxb7NkWDvbRsHksQzitwbeLAACQyMAAmefKFWkdi6YQVQ1xz0E",
}

COLOR_EMOJIS = {
    "RED": "🔴",
    "GREEN": "🟢",
    "BLUE": "🔵",
    "YELLOW": "🟡",
    "WILD": "🌈",
}

# Flask Keep-Alive Server (Render के लिए)
app_flask = Flask(__name__)

@app_flask.route("/")
def home():
    return "UNO Bot is running!"

def run_flask():
    app_flask.run(host="0.0.0.0", port=PORT)

# ==================== GAME ENGINE ====================
games = {}

def is_private_chat(update: Update) -> bool:
    return update.effective_chat and update.effective_chat.type == "private"

def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS

def create_deck():
    colors = ["RED", "GREEN", "BLUE", "YELLOW"]
    values = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "SKIP", "REVERSE", "+2"]
    deck = []
    for c in colors:
        for v in values:
            deck.append((c, v))
            if v != "0":
                deck.append((c, v))
    for _ in range(4):
        deck.append(("WILD", "WILD"))
        deck.append(("WILD", "+4"))
    random.shuffle(deck)
    return deck

def card_to_str(card):
    c, v = card
    emoji = COLOR_EMOJIS.get(c, "🃏")
    return f"{emoji} {c} {v}" if c != "WILD" else f"{emoji} {v}"

def is_playable(card, top_card, current_color):
    c, v = card
    tc, tv = top_card
    if c == "WILD":
        return True
    if c == current_color or v == tv:
        return True
    return False

def get_current_player(game):
    return game["players"][game["turn_idx"]]

def next_turn(game, steps=1):
    n = len(game["players"])
    game["turn_idx"] = (game["turn_idx"] + steps * game["direction"]) % n
    game["has_drawn"] = False

def find_user_active_game(user_id):
    for cid, g in games.items():
        if g["started"] and any(p["id"] == user_id for p in g["players"]):
            return cid, g
    return None, None

def build_turn_keyboard(game):
    if game.get("picking_color"):
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🎨 Choose your Color (Inline)", switch_inline_query_current_chat="color")]
        ])
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🃏 Play / Draw / Pass", switch_inline_query_current_chat="")]
    ])

# ==================== ADMIN COMMANDS (HIDDEN FROM NORMAL USERS) ====================
async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return  # Normal users ko kuch nahi dikhega
    dm_status = "ON ✅" if bot_dm_enabled else "OFF 🛑"
    await update.message.reply_text(
        f"🔐 **Admin Panel**\n"
        f"Bot DM Play: **{dm_status}**\n\n"
        f"**Admin Commands:**\n"
        f"/bot_dm_on - Allow playing in bot DM\n"
        f"/bot_dm_off - Disable playing in bot DM"
    )

async def bot_dm_on_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global bot_dm_enabled
    user = update.effective_user
    if not is_admin(user.id):
        return
    bot_dm_enabled = True
    await update.message.reply_text("✅ **Bot DM Play is now ON!**\nAb bot ke DM mein bhi game khela ja sakta hai.")

async def bot_dm_off_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global bot_dm_enabled
    user = update.effective_user
    if not is_admin(user.id):
        return
    bot_dm_enabled = False
    await update.message.reply_text("🛑 **Bot DM Play is now OFF!**\nAb bot ke DM mein naya game nahi khela ja sakega.")

# ==================== GAME COMMANDS ====================
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🃏 **Privacy Hub UNO Bot**\n\n"
        "**Game Commands:**\n"
        "/new - Start a new lobby\n"
        "/join - Join the game\n"
        "/startgame - Start the game\n"
        "/status - Check current turn\n"
        "/leave - Leave the game\n"
        "/kill - Stop the game"
    )

async def new_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id
    user = update.effective_user

    if is_private_chat(update) and not bot_dm_enabled:
        await update.message.reply_text("🛑 **DM Play abhi OFF hai!**")
        return

    if cid in games:
        await update.message.reply_text("⚠️ Is chat mein pehle se ek game chal raha hai! /join karein ya /kill.")
        return

    games[cid] = {
        "started": False,
        "players": [{"id": user.id, "name": user.first_name}],
        "hands": {},
        "deck": [],
        "discard": [],
        "turn_idx": 0,
        "direction": 1,
        "current_color": None,
        "has_drawn": False,
        "picking_color": False,
    }
    await update.message.reply_text(
        f"🎮 **New UNO Game Created!**\n"
        f"Host: {user.first_name}\n\n"
        f"Join karne ke liye `/join` type karein.\n"
        f"Game shuru karne ke liye `/startgame` dabayein."
    )

async def join_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id
    user = update.effective_user

    if is_private_chat(update) and not bot_dm_enabled:
        await update.message.reply_text("🛑 **DM Play abhi OFF hai!**")
        return

    g = games.get(cid)
    if not g:
        await update.message.reply_text("Koi lobby nahi hai. `/new` se naya game banayein.")
        return
    if g["started"]:
        await update.message.reply_text("Game pehle hi start ho chuka hai!")
        return
    if any(p["id"] == user.id for p in g["players"]):
        await update.message.reply_text("Aap pehle hi join kar chuke hain!")
        return

    g["players"].append({"id": user.id, "name": user.first_name})
    await update.message.reply_text(f"✅ **{user.first_name}** joined! Total players: {len(g['players'])}")

async def startgame_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id

    if is_private_chat(update) and not bot_dm_enabled:
        await update.message.reply_text("🛑 **DM Play abhi OFF hai!**")
        return

    g = games.get(cid)
    if not g:
        await update.message.reply_text("Pehle `/new` se lobby banayein.")
        return
    if g["started"]:
        await update.message.reply_text("Game already started!")
        return

    min_players = 1 if is_private_chat(update) else 2
    if len(g["players"]) < min_players:
        await update.message.reply_text("Kam se kam 2 players chahiye!")
        return

    g["deck"] = create_deck()
    for p in g["players"]:
        g["hands"][p["id"]] = [g["deck"].pop() for _ in range(7)]

    first_card = g["deck"].pop()
    while first_card[0] == "WILD":
        g["deck"].insert(0, first_card)
        first_card = g["deck"].pop()

    g["discard"].append(first_card)
    g["current_color"] = first_card[0]
    g["started"] = True
    g["turn_idx"] = 0
    g["has_drawn"] = False
    g["picking_color"] = False

    cp = get_current_player(g)
    await update.message.reply_text(
        f"🔥 **UNO Game Started!**\n\n"
        f"Top Card: **{card_to_str(first_card)}**\n"
        f"Current Turn: **{cp['name']}**",
        reply_markup=build_turn_keyboard(g),
    )

async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id
    g = games.get(cid)
    if not g or not g["started"]:
        await update.message.reply_text("Abhi koi active game nahi hai.")
        return

    cp = get_current_player(g)
    top = g["discard"][-1]
    await update.message.reply_text(
        f"📊 **Game Status**\n"
        f"Top Card: **{card_to_str(top)}**\n"
        f"Active Color: {COLOR_EMOJIS.get(g['current_color'], '')} **{g['current_color']}**\n"
        f"Current Turn: **{cp['name']}**",
        reply_markup=build_turn_keyboard(g),
    )

async def leave_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id
    user = update.effective_user
    g = games.get(cid)
    if not g:
        return
    g["players"] = [p for p in g["players"] if p["id"] != user.id]
    g["hands"].pop(user.id, None)
    await update.message.reply_text(f"👋 {user.first_name} left the game.")
    if len(g["players"]) < 1 and g["started"]:
        del games[cid]
        await update.message.reply_text("Players kam ho gaye, game band kar diya gaya.")

async def kill_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id
    if cid in games:
        del games[cid]
        await update.message.reply_text("🛑 Game terminated.")
    else:
        await update.message.reply_text("Koi game nahi chal raha.")

# ==================== INLINE HANDLER ====================
async def inline_query_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.inline_query.from_user
    cid, g = find_user_active_game(user.id)

    if not g:
        await update.inline_query.answer(
            results=[
                InlineQueryResultArticle(
                    id="no_game",
                    title="❌ No Active UNO Game",
                    description="Group ya DM mein /new aur /startgame karein",
                    input_message_content=InputTextMessageContent("No active UNO game found."),
                )
            ],
            cache_time=0,
            is_personal=True,
        )
        return

    cp = get_current_player(g)
    if cp["id"] != user.id:
        hand = g["hands"].get(user.id, [])
        results = [
            InlineQueryResultArticle(
                id="not_turn",
                title=f"⏳ Wait! It's {cp['name']}'s turn",
                description=f"You have {len(hand)} cards",
                input_message_content=InputTextMessageContent(f"⏳ Waiting for {cp['name']}'s turn..."),
            )
        ]
        await update.inline_query.answer(results=results, cache_time=0, is_personal=True)
        return

    if g.get("picking_color"):
        results = []
        for color_name, sticker_id in COLOR_STICKERS.items():
            results.append(
                InlineQueryResultCachedSticker(
                    id=f"color_{color_name}",
                    sticker_file_id=sticker_id,
                    input_message_content=InputTextMessageContent(
                        f"{COLOR_EMOJIS[color_name]} **{user.first_name}** chose **{color_name}**!"
                    ),
                )
            )
        await update.inline_query.answer(results=results, cache_time=0, is_personal=True)
        return

    results = []
    top_card = g["discard"][-1]
    current_color = g["current_color"]
    hand = g["hands"].get(user.id, [])

    if not g["has_drawn"]:
        results.append(
            InlineQueryResultArticle(
                id="action_draw",
                title="➕ Draw Card",
                description="Draw 1 card from the deck",
                input_message_content=InputTextMessageContent(f"🃏 {user.first_name} drew a card!"),
            )
        )
    else:
        results.append(
            InlineQueryResultArticle(
                id="action_pass",
                title="⏭ Pass Turn",
                description="Already drew a card. Pass to next player.",
                input_message_content=InputTextMessageContent(f"⏭ {user.first_name} passed their turn!"),
            )
        )

    for idx, card in enumerate(hand):
        playable = is_playable(card, top_card, current_color)
        title_prefix = "✨ " if playable else "🚫 "
        status_text = "Tap to play" if playable else "Cannot play this card"
        msg_text = (
            f"🃏 {user.first_name} played **{card_to_str(card)}**!"
            if playable
            else f"⚠️ {card_to_str(card)} cannot be played on {card_to_str(top_card)}!"
        )
        results.append(
            InlineQueryResultArticle(
                id=f"card_{idx}" if playable else f"disabled_{idx}",
                title=f"{title_prefix}{card_to_str(card)}",
                description=status_text,
                input_message_content=InputTextMessageContent(msg_text),
            )
        )

    await update.inline_query.answer(results=results, cache_time=0, is_personal=True)

# ==================== CHOSEN RESULT HANDLER ====================
async def chosen_inline_result_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    result = update.chosen_inline_result
    user = result.from_user
    rid = result.result_id

    cid, g = find_user_active_game(user.id)
    if not g:
        return
    cp = get_current_player(g)
    if cp["id"] != user.id:
        return

    if rid.startswith("color_") and g.get("picking_color"):
        chosen_color = rid.replace("color_", "")
        g["current_color"] = chosen_color
        g["picking_color"] = False

        top_card = g["discard"][-1]
        if top_card[1] == "+4" and len(g["players"]) > 1:
            next_idx = (g["turn_idx"] + g["direction"]) % len(g["players"])
            next_p = g["players"][next_idx]
            for _ in range(4):
                if not g["deck"]:
                    g["deck"] = create_deck()
                g["hands"][next_p["id"]].append(g["deck"].pop())
            next_turn(g, steps=2)
            msg = (
                f"{COLOR_EMOJIS[chosen_color]} **{user.first_name}** chose **{chosen_color}**!\n"
                f"💥 **{next_p['name']}** drew **4 cards** and was skipped!\n\n"
                f"Next Turn: **{get_current_player(g)['name']}**"
            )
        else:
            next_turn(g, steps=1)
            msg = (
                f"{COLOR_EMOJIS[chosen_color]} **{user.first_name}** chose **{chosen_color}**!\n\n"
                f"Next Turn: **{get_current_player(g)['name']}**"
            )

        await context.bot.send_message(chat_id=cid, text=msg, reply_markup=build_turn_keyboard(g))
        return

    if rid == "action_draw":
        if g["has_drawn"]:
            return
        if not g["deck"]:
            g["deck"] = create_deck()
        drawn_card = g["deck"].pop()
        g["hands"][user.id].append(drawn_card)
        g["has_drawn"] = True

        can_play = is_playable(drawn_card, g["discard"][-1], g["current_color"])
        note = "Ye card khel sakte hain! Dobara inline open karein." if can_play else "Playable card nahi hai, inline open karke **Pass** karein."
        await context.bot.send_message(
            chat_id=cid,
            text=f"🃏 **{user.first_name}** ne ek card draw kiya! ({note})",
            reply_markup=build_turn_keyboard(g),
        )
        return

    if rid == "action_pass":
        next_turn(g, steps=1)
        await context.bot.send_message(
            chat_id=cid,
            text=f"⏭ **{user.first_name}** ne turn pass kar diya.\nNext Turn: **{get_current_player(g)['name']}**",
            reply_markup=build_turn_keyboard(g),
        )
        return

    if rid.startswith("card_"):
        idx = int(rid.split("_")[1])
        hand = g["hands"][user.id]
        if idx >= len(hand):
            return
        card = hand.pop(idx)
        g["discard"].append(card)
        g["has_drawn"] = False

        if len(hand) == 0:
            del games[cid]
            await context.bot.send_message(
                chat_id=cid,
                text=f"🏆 **WINNER!** **{user.first_name}** ne saare cards khatam karke UNO jeet liya! 🎉",
            )
            return

        c, v = card
        if c == "WILD":
            g["picking_color"] = True
            await context.bot.send_message(
                chat_id=cid,
                text=f"🌈 **{user.first_name}** played **{v}**!\nNiche button dabakar apna **Color** chunein:",
                reply_markup=build_turn_keyboard(g),
            )
            return

        g["current_color"] = c

        if v == "SKIP":
            next_turn(g, steps=2 if len(g["players"]) > 1 else 1)
            extra = "⏭ Agla player skip ho gaya!"
        elif v == "REVERSE":
            g["direction"] *= -1
            next_turn(g, steps=2 if len(g["players"]) == 2 else 1)
            extra = "🔄 Direction reverse ho gaya!"
        elif v == "+2" and len(g["players"]) > 1:
            next_idx = (g["turn_idx"] + g["direction"]) % len(g["players"])
            next_p = g["players"][next_idx]
            for _ in range(2):
                if not g["deck"]:
                    g["deck"] = create_deck()
                g["hands"][next_p["id"]].append(g["deck"].pop())
            next_turn(g, steps=2)
            extra = f"💥 **{next_p['name']}** drew **2 cards**!"
        else:
            next_turn(g, steps=1)
            extra = ""

        uno_alert = "\n🔥 **UNO!** (1 card left!)" if len(hand) == 1 else ""
        await context.bot.send_message(
            chat_id=cid,
            text=(
                f"Top Card: **{card_to_str(card)}** {extra}{uno_alert}\n"
                f"Next Turn: **{get_current_player(g)['name']}**"
            ),
            reply_markup=build_turn_keyboard(g),
        )

# ==================== MAIN ====================
def main():
    threading.Thread(target=run_flask, daemon=True).start()
    application = Application.builder().token(BOT_TOKEN).build()

    # Admin commands (hidden from /start)
    application.add_handler(CommandHandler("admin", admin_cmd))
    application.add_handler(CommandHandler("bot_dm_on", bot_dm_on_cmd))
    application.add_handler(CommandHandler("bot_dm_off", bot_dm_off_cmd))

    # Game commands
    application.add_handler(CommandHandler("start", start_cmd))
    application.add_handler(CommandHandler("new", new_cmd))
    application.add_handler(CommandHandler("join", join_cmd))
    application.add_handler(CommandHandler("startgame", startgame_cmd))
    application.add_handler(CommandHandler("status", status_cmd))
    application.add_handler(CommandHandler("leave", leave_cmd))
    application.add_handler(CommandHandler("kill", kill_cmd))

    application.add_handler(InlineQueryHandler(inline_query_handler))
    application.add_handler(ChosenInlineResultHandler(chosen_inline_result_handler))

    logger.info("UNO Bot is starting...")
    application.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
