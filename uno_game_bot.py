import asyncio
import json
import os
import random
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultCachedSticker,
    InlineQueryResultsButton,
    InputTextMessageContent,
    Update,
)
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    ChosenInlineResultHandler,
    CommandHandler,
    ContextTypes,
    InlineQueryHandler,
)

# ================= CONFIG =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "9285363924:AAHnGT_1eiv9JVkx0eIDFp0-KY7btrBIpP0")
OWNER_ID = 8707763476
OWNER_USERNAME = "rabithakurx"
STICKERS_FILE = "stickers.json"
LEADERBOARD_FILE = "leaderboard.json"
COLORS = ["red", "yellow", "green", "blue"]
COLOR_EMOJI = {"red": "🔴", "yellow": "🟡", "green": "🟢", "blue": "🔵"}
VALUES = [str(i) for i in range(10)] + ["skip", "reverse", "draw2"]
BOT_PLAYER_ID = -999999

# Hardcoded exact Action Button Sticker IDs (Not game cards)
ACTION_STICKERS = {
    "draw": "CAACAgQAAxkBAAEJuE9rJRQGqtp1WtlbJXTgbtfyTZprUwACAgQAAkY0dA2Not5oFgTizz0E",
    "pass": "CAACAgQAAxkBAAEJuQFrJSBk0Gizbg892yUSbKYRpD_l0AACAwQAAkY0dA3HKSiX3hMVHT0E",
    "call_bluff": "CAACAgQAAxkBAAEJuQVrJSCDT4yMUsg3Ib65Z59jMbC7pgACCAQAAkY0dA1--U2pXdS83j0E",
    "info": "CAACAgQAAxkBAAEJuFFrJRQi0Dn-9L4zjW--qbleMUUIRwACCgQAAkY0dA1NfCVzzXLqNz0E",
}

AUTHORIZED_USERS = set()

# ================= SMALL CAPS CONVERTER =================
SMALL_CAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)

def sc(text: str) -> str:
    words = text.split(" ")
    out = []
    for w in words:
        if not w or w.startswith("/") or w.startswith("@") or w.startswith("http"):
            out.append(w)
        else:
            out.append(w[0].upper() + w[1:].translate(SMALL_CAPS_MAP))
    return " ".join(out)

def mention_html(user_id: int, name: str) -> str:
    safe_name = name.replace("<", "&lt;").replace(">", "&gt;")
    if user_id == BOT_PLAYER_ID:
        return f"<b>{sc(safe_name)}</b>"
    return f'<a href="tg://user?id={user_id}">{sc(safe_name)}</a>'

def is_authorized(user) -> bool:
    if user.id == OWNER_ID:
        return True
    uname = (user.username or "").lower()
    return uname in AUTHORIZED_USERS

# ================= LOAD / SAVE DATA =================
def load_stickers() -> Dict[str, str]:
    if not os.path.exists(STICKERS_FILE):
        raise FileNotFoundError(f"{STICKERS_FILE} nahi mili!")
    with open(STICKERS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

STICKERS = load_stickers()

def get_sticker(label: str, disabled: bool = False) -> Optional[str]:
    if label in ACTION_STICKERS:
        return ACTION_STICKERS[label]
    if disabled:
        return STICKERS.get(f"{label}_disabled") or STICKERS.get(label)
    return STICKERS.get(label)

def load_leaderboard() -> Dict[str, dict]:
    if os.path.exists(LEADERBOARD_FILE):
        try:
            with open(LEADERBOARD_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_leaderboard(data: Dict[str, dict]) -> None:
    with open(LEADERBOARD_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

LEADERBOARD = load_leaderboard()

def record_game_result(winner_id: int, all_players: List["Player"]):
    for p in all_players:
        if p.is_bot:
            continue
        uid = str(p.user_id)
        if uid not in LEADERBOARD:
            LEADERBOARD[uid] = {"name": p.name, "wins": 0, "games": 0, "points": 0}
        LEADERBOARD[uid]["name"] = p.name
        LEADERBOARD[uid]["games"] += 1
        if p.user_id == winner_id:
            LEADERBOARD[uid]["wins"] += 1
            LEADERBOARD[uid]["points"] += 50
        else:
            LEADERBOARD[uid]["points"] += 10
    save_leaderboard(LEADERBOARD)

def format_leaderboard_html() -> str:
    if not LEADERBOARD:
        return (
            f"<blockquote>🏆 <b>{sc('uno leaderboard')}</b>\n"
            f"{sc('no games played yet!')}</blockquote>"
        )
    ranked = sorted(LEADERBOARD.values(), key=lambda x: (x["wins"], x["points"]), reverse=True)[:10]
    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for i, entry in enumerate(ranked):
        m = medals[i] if i < 3 else f"<code>{i+1}.</code>"
        lines.append(
            f"{m} <b>{sc(entry['name'])}</b> — {sc('wins')}: <code>{entry['wins']}</code> | {sc('pts')}: <code>{entry['points']}</code>"
        )
    return f"<blockquote>🏆 <b>{sc('uno leaderboard')}</b>\n\n" + "\n".join(lines) + "</blockquote>"

# ================= GAME MODEL =================
def create_deck() -> List[str]:
    deck = []
    for c in COLORS:
        deck.append(f"{c}_0")
        for v in VALUES[1:]:
            deck.extend([f"{c}_{v}", f"{c}_{v}"])
    for _ in range(4):
        deck.append("wild")
        deck.append("wild_draw4")
    random.shuffle(deck)
    return deck

def parse_card(card: str):
    if card in ("wild", "wild_draw4"):
        return None, card
    parts = card.split("_", 1)
    return parts[0], parts[1]

@dataclass
class Player:
    user_id: int
    name: str
    hand: List[str] = field(default_factory=list)
    is_bot: bool = False
    afk_strikes: int = 0

@dataclass
class Game:
    chat_id: int
    host_id: int
    started: bool = False
    closed: bool = False
    players: List[Player] = field(default_factory=list)
    deck: List[str] = field(default_factory=list)
    discard: List[str] = field(default_factory=list)
    current_idx: int = 0
    direction: int = 1
    current_color: Optional[str] = None
    has_drawn: bool = False
    waiting_color_from: Optional[int] = None
    pending_wild4_card: bool = False
    last_wd4_player_id: Optional[int] = None
    last_wd4_target_id: Optional[int] = None
    last_wd4_prev_color: Optional[str] = None
    turn_token: int = 0
    timer_task: Optional[asyncio.Task] = None

    def current_player(self) -> Player:
        return self.players[self.current_idx]

    def get_player(self, user_id: int) -> Optional[Player]:
        for p in self.players:
            if p.user_id == user_id:
                return p
        return None

    def top_card(self) -> str:
        return self.discard[-1]

    def draw_one(self) -> str:
        if not self.deck:
            top = self.discard.pop()
            self.deck = self.discard[:]
            random.shuffle(self.deck)
            self.discard = [top]
        return self.deck.pop()

    def can_play(self, card: str) -> bool:
        if card in ("wild", "wild_draw4"):
            return True
        c, v = parse_card(card)
        top_c, top_v = parse_card(self.top_card())
        if c == self.current_color:
            return True
        if top_c is not None and v == top_v:
            return True
        return False

    def next_turn(self, skip: int = 1):
        self.current_idx = (self.current_idx + self.direction * skip) % len(self.players)
        self.has_drawn = False

    def cancel_timer(self):
        if self.timer_task and not self.timer_task.done():
            self.timer_task.cancel()
        self.timer_task = None

GAMES: Dict[int, Game] = {}
USER_ACTIVE_GAME: Dict[int, int] = {}

def get_game_info_text(game: Game) -> str:
    color_txt = f"{COLOR_EMOJI.get(game.current_color, '')} {sc(game.current_color)}" if game.current_color else sc("any")
    dir_txt = sc("clockwise") if game.direction == 1 else sc("counter-clockwise")
    lines = [
        f"🎮 <b>{sc('uno game info')}</b>",
        "━━━━━━━━━━━━━━━",
        f"🃏 {sc('top card')}: <code>{sc(game.top_card().replace('_', ' '))}</code>",
        f"🎨 {sc('color')}: {color_txt}",
        f"🔄 {sc('direction')}: {dir_txt}",
        "━━━━━━━━━━━━━━━",
        f"👥 {sc('players')}:",
    ]
    cur_id = game.current_player().user_id
    for p in game.players:
        mark = "👉" if p.user_id == cur_id else "•"
        lines.append(f"{mark} {mention_html(p.user_id, p.name)} — <code>{len(p.hand)}</code> {sc('cards')}")
    return "<blockquote>" + "\n".join(lines) + "</blockquote>"


def get_start_text(is_owner_dm: bool = False) -> str:
    text = (
        f"<blockquote>"
        f"🃏 <b>ᴘʜ Uɴᴏ Bᴏᴛ &lt;//&gt;</b>\n\n"
        f"/new — {sc('Create a new game')}\n"
        f"/join — {sc('Join current game')}\n"
        f"/start — {sc('Start the game')}\n"
        f"/leave — {sc('Leave the game')}\n"
        f"/leaderboard — {sc('Top players')}\n"
        f"/close — {sc('Close lobby (host only)')}\n"
        f"/open — {sc('Open lobby (host only)')}\n"
        f"/skip — {sc('Skip current player')}\n"
        f"/kill — {sc('Terminate game (host only)')}\n"
        f"/help — {sc('All commands')}"
    )
    if is_owner_dm:
        text += f"\n\n👑 {sc('Owner')}: /admin | /addbot"
    text += "</blockquote>"
    return text

def get_help_text() -> str:
    return (
        f"<blockquote>"
        f"📖 <b>ᴘʜ Uɴᴏ Bᴏᴛ &lt;//&gt; — {sc('Help & Guide')}</b>\n"
        f"━━━━━━━━━━━━━━━\n"
        f"🎮 <b>{sc('How To Play')}:</b>\n"
        f"1. {sc('Send /new in a group to create a lobby')}\n"
        f"2. {sc('Friends tap /join to enter')}\n"
        f"3. {sc('Host sends /start to deal 7 cards')}\n"
        f"4. {sc('Tap Play Card button to open your inline hand')}\n"
        f"5. {sc('Glowing cards are playable; dull cards are locked')}\n"
        f"6. {sc('Use Draw, Pass, Call Bluff & Info buttons inside the popup')}\n"
        f"7. {sc('First player to finish all cards wins!')}"
        f"</blockquote>\n\n"
        f"<blockquote>"
        f"⚙️ <b>{sc('Commands')}:</b>\n"
        f"/new — {sc('Create new game')}\n"
        f"/join — {sc('Join game')}\n"
        f"/start — {sc('Start game (host)')}\n"
        f"/leave — {sc('Leave game')}\n"
        f"/leaderboard — {sc('Top players')}\n"
        f"/close — {sc('Close lobby (host)')}\n"
        f"/open — {sc('Open lobby (host)')}\n"
        f"/skip — {sc('Skip current player')}\n"
        f"/kill — {sc('End game (host)')}\n\n"
        f"{sc('For any help or issue, tap Contact Owner below.')}"
        f"</blockquote>"
    )

def help_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                f"🔙 {sc('Back')}",
                callback_data="uno:back",
                api_kwargs={"style": "primary"},
            ),
            InlineKeyboardButton(
                f"{sc('Contact Owner')}",
                url=f"https://t.me/{OWNER_USERNAME}",
                api_kwargs={"style": "primary"},
            ),
        ]
    ])

def start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            f"📖 {sc('Help & Guide')}",
            callback_data="uno:help",
            api_kwargs={"style": "primary"},
        )]
    ])

# ================= UI / KEYBOARD =================
def play_inline_keyboard(game: Game) -> InlineKeyboardMarkup:
    if game.waiting_color_from:
        return InlineKeyboardMarkup([
            [
                InlineKeyboardButton(f"🔴 {sc('red')}", callback_data="uno:color:red"),
                InlineKeyboardButton(f"🟡 {sc('yellow')}", callback_data="uno:color:yellow"),
            ],
            [
                InlineKeyboardButton(f"🟢 {sc('green')}", callback_data="uno:color:green"),
                InlineKeyboardButton(f"🔵 {sc('blue')}", callback_data="uno:color:blue"),
            ],
        ])
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🃏 {sc('play card')}", switch_inline_query_current_chat="")]
    ])

# ================= TURN TIMER =================
async def _turn_timeout_worker(context: ContextTypes.DEFAULT_TYPE, chat_id: int, token: int, user_id: int, seconds: int):
    try:
        await asyncio.sleep(seconds)
    except asyncio.CancelledError:
        return

    game = GAMES.get(chat_id)
    if not game or not game.started or game.turn_token != token or game.waiting_color_from:
        return

    cur = game.current_player()
    if cur.user_id != user_id:
        return

    if cur.afk_strikes == 0:
        cur.afk_strikes = 1
        game.next_turn(1)
        note = f"<blockquote>⏳ {mention_html(cur.user_id, cur.name)} {sc('skipped')}</blockquote>"
        await send_turn_prompt(context, game, note=note)
    else:
        kicked_name = cur.name
        kicked_id = cur.user_id
        idx = game.players.index(cur)
        game.players.remove(cur)
        USER_ACTIVE_GAME.pop(kicked_id, None)

        if len(game.players) < 2:
            game.cancel_timer()
            if len(game.players) == 1:
                winner = game.players[0]
                record_game_result(winner.user_id, game.players)
                USER_ACTIVE_GAME.pop(winner.user_id, None)
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=(
                        f"<blockquote>🚪 {mention_html(kicked_id, kicked_name)} {sc('kicked')}\n"
                        f"🏆 {mention_html(winner.user_id, winner.name)} {sc('won the game!')}</blockquote>"
                    ),
                    parse_mode="HTML",
                )
            else:
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=f"<blockquote>🛑 {sc('game ended')}</blockquote>",
                    parse_mode="HTML",
                )
            GAMES.pop(chat_id, None)
            return

        game.current_idx = idx % len(game.players)
        note = f"<blockquote>🚪 {mention_html(kicked_id, kicked_name)} {sc('kicked')}</blockquote>"
        await send_turn_prompt(context, game, note=note)

async def send_turn_prompt(context: ContextTypes.DEFAULT_TYPE, game: Game, note: str = ""):
    game.cancel_timer()
    game.turn_token += 1
    token = game.turn_token

    cur = game.current_player()
    if cur.is_bot:
        await run_bot_turn(context, game, note=note)
        return

    timeout_sec = 60 if cur.afk_strikes == 0 else 30

    text = f"{note + chr(10) if note else ''}<blockquote>{mention_html(cur.user_id, cur.name)}, {sc('now its your turn')}</blockquote>"
    await context.bot.send_message(
        chat_id=game.chat_id,
        text=text,
        parse_mode="HTML",
        reply_markup=play_inline_keyboard(game),
    )
    game.timer_task = asyncio.create_task(
        _turn_timeout_worker(context, game.chat_id, token, cur.user_id, timeout_sec)
    )

# ================= CORE BACKGROUND ACTIONS =================
async def execute_play_card(context: ContextTypes.DEFAULT_TYPE, game: Game, player: Player, card: str):
    if card not in player.hand or not game.can_play(card):
        return

    game.cancel_timer()
    player.afk_strikes = 0
    prev_color = game.current_color
    player.hand.remove(card)
    game.discard.append(card)
    game.has_drawn = False
    game.last_wd4_target_id = None

    if not player.hand:
        record_game_result(player.user_id, game.players)
        for p in game.players:
            USER_ACTIVE_GAME.pop(p.user_id, None)
        GAMES.pop(game.chat_id, None)
        await context.bot.send_message(
            chat_id=game.chat_id,
            text=f"<blockquote>🏆 {mention_html(player.user_id, player.name)} <b>{sc('won the game!')}</b></blockquote>",
            parse_mode="HTML",
        )
        return

    uno_note = f"<blockquote>🔥 {mention_html(player.user_id, player.name)}: <b>{sc('uno!')}</b></blockquote>\n" if len(player.hand) == 1 else ""

    if card == "wild":
        game.waiting_color_from = player.user_id
        game.pending_wild4_card = False
        await context.bot.send_message(
            chat_id=game.chat_id,
            text=f"{uno_note}<blockquote>🌈 {mention_html(player.user_id, player.name)} {sc('pick a color')}</blockquote>",
            parse_mode="HTML",
            reply_markup=play_inline_keyboard(game),
        )
        return

    if card == "wild_draw4":
        game.waiting_color_from = player.user_id
        game.pending_wild4_card = True
        game.last_wd4_player_id = player.user_id
        game.last_wd4_prev_color = prev_color
        await context.bot.send_message(
            chat_id=game.chat_id,
            text=f"{uno_note}<blockquote>💥 {mention_html(player.user_id, player.name)} {sc('pick a color')}</blockquote>",
            parse_mode="HTML",
            reply_markup=play_inline_keyboard(game),
        )
        return

    c, v = parse_card(card)
    game.current_color = c

    if v == "skip":
        game.next_turn(1)
        skipped = game.current_player()
        game.next_turn(1)
        await send_turn_prompt(context, game, note=f"{uno_note}<blockquote>⏭ {mention_html(skipped.user_id, skipped.name)} {sc('was skipped')}</blockquote>")
    elif v == "reverse":
        if len(game.players) == 2:
            game.next_turn(1)
            skipped = game.current_player()
            game.next_turn(1)
            await send_turn_prompt(context, game, note=f"{uno_note}<blockquote>🔄 {mention_html(skipped.user_id, skipped.name)} {sc('was skipped')}</blockquote>")
        else:
            game.direction *= -1
            game.next_turn(1)
            await send_turn_prompt(context, game, note=f"{uno_note}<blockquote>🔄 {sc('direction reversed')}</blockquote>")
    elif v == "draw2":
        game.next_turn(1)
        victim = game.current_player()
        victim.hand.extend([game.draw_one(), game.draw_one()])
        game.next_turn(1)
        await send_turn_prompt(context, game, note=f"{uno_note}<blockquote>➕ {mention_html(victim.user_id, victim.name)} {sc('drew 2 cards')}</blockquote>")
    else:
        game.next_turn(1)
        await send_turn_prompt(context, game, note=uno_note.strip())

async def execute_call_bluff(context: ContextTypes.DEFAULT_TYPE, game: Game, player: Player):
    if game.last_wd4_target_id != player.user_id or not game.last_wd4_player_id:
        return
    game.cancel_timer()
    player.afk_strikes = 0
    offender = game.get_player(game.last_wd4_player_id)
    prev_color = game.last_wd4_prev_color
    had_matching = any(parse_card(c)[0] == prev_color for c in offender.hand if c not in ("wild", "wild_draw4"))
    game.last_wd4_target_id = None
    if had_matching:
        for _ in range(4):
            offender.hand.append(game.draw_one())
        note = f"<blockquote>🚨 {sc('bluff caught!')} {mention_html(offender.user_id, offender.name)} {sc('drew 4 cards')}</blockquote>"
    else:
        for _ in range(2):
            player.hand.append(game.draw_one())
        note = f"<blockquote>❌ {sc('no bluff!')} {mention_html(player.user_id, player.name)} {sc('drew 2 cards')}</blockquote>"
    await send_turn_prompt(context, game, note=note)

# ================= BOT AI =================
async def run_bot_turn(context: ContextTypes.DEFAULT_TYPE, game: Game, note: str = ""):
    bot_p = game.current_player()
    if note:
        await context.bot.send_message(chat_id=game.chat_id, text=note, parse_mode="HTML")

    await asyncio.sleep(1.0)
    playable = [c for c in bot_p.hand if game.can_play(c)]

    if playable:
        normal = [c for c in playable if c not in ("wild", "wild_draw4")]
        chosen_card = random.choice(normal) if normal else ("wild" if "wild" in playable else "wild_draw4")
    else:
        drawn = game.draw_one()
        bot_p.hand.append(drawn)
        game.has_drawn = True
        game.last_wd4_target_id = None
        if game.can_play(drawn):
            chosen_card = drawn
        else:
            game.next_turn(1)
            await send_turn_prompt(context, game, note=f"<blockquote>🤖 <b>{sc(bot_p.name)}</b> {sc('drew 1 card & passed')}</blockquote>")
            return

    prev_color = game.current_color
    bot_p.hand.remove(chosen_card)
    game.discard.append(chosen_card)
    game.has_drawn = False
    game.last_wd4_target_id = None

    st_id = get_sticker(chosen_card)
    if st_id:
        await context.bot.send_sticker(chat_id=game.chat_id, sticker=st_id)

    if not bot_p.hand:
        record_game_result(bot_p.user_id, game.players)
        for p in game.players:
            USER_ACTIVE_GAME.pop(p.user_id, None)
        GAMES.pop(game.chat_id, None)
        await context.bot.send_message(
            chat_id=game.chat_id,
            text=f"<blockquote>🏆 <b>{sc(bot_p.name)}</b> {sc('won the game!')}</blockquote>",
            parse_mode="HTML",
        )
        return

    uno_note = f"<blockquote>🔥 <b>{sc(bot_p.name)}: {sc('uno!')}</b></blockquote>\n" if len(bot_p.hand) == 1 else ""

    if chosen_card in ("wild", "wild_draw4"):
        counts = {c: 0 for c in COLORS}
        for h in bot_p.hand:
            hc, _ = parse_card(h)
            if hc in counts:
                counts[hc] += 1
        best_color = max(counts, key=counts.get)
        game.current_color = best_color

        if chosen_card == "wild_draw4":
            game.last_wd4_player_id = bot_p.user_id
            game.last_wd4_prev_color = prev_color
            game.next_turn(1)
            target = game.current_player()
            game.last_wd4_target_id = target.user_id
            for _ in range(4):
                target.hand.append(game.draw_one())
            await send_turn_prompt(
                context, game,
                note=f"{uno_note}<blockquote>💥 <b>{sc(bot_p.name)}</b> → {COLOR_EMOJI[best_color]} | {mention_html(target.user_id, target.name)} {sc('drew 4 cards')}</blockquote>",
            )
        else:
            game.next_turn(1)
            await send_turn_prompt(
                context, game,
                note=f"{uno_note}<blockquote>🌈 <b>{sc(bot_p.name)}</b> → {COLOR_EMOJI[best_color]}</blockquote>",
            )
        return

    c, v = parse_card(chosen_card)
    game.current_color = c

    if v == "skip":
        game.next_turn(1)
        skipped = game.current_player()
        game.next_turn(1)
        await send_turn_prompt(context, game, note=f"{uno_note}<blockquote>⏭ {mention_html(skipped.user_id, skipped.name)} {sc('was skipped')}</blockquote>")
    elif v == "reverse":
        if len(game.players) == 2:
            game.next_turn(1)
            skipped = game.current_player()
            game.next_turn(1)
            await send_turn_prompt(context, game, note=f"{uno_note}<blockquote>🔄 {mention_html(skipped.user_id, skipped.name)} {sc('was skipped')}</blockquote>")
        else:
            game.direction *= -1
            game.next_turn(1)
            await send_turn_prompt(context, game, note=f"{uno_note}<blockquote>🔄 {sc('direction reversed')}</blockquote>")
    elif v == "draw2":
        game.next_turn(1)
        victim = game.current_player()
        victim.hand.extend([game.draw_one(), game.draw_one()])
        game.next_turn(1)
        await send_turn_prompt(context, game, note=f"{uno_note}<blockquote>➕ {mention_html(victim.user_id, victim.name)} {sc('drew 2 cards')}</blockquote>")
    else:
        game.next_turn(1)
        await send_turn_prompt(context, game, note=uno_note.strip())

# ================= INLINE MODE (STICKER BUTTONS -> TEXT ACTIONS) =================
async def inline_query_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    iq = update.inline_query
    user_id = iq.from_user.id
    chat_id = USER_ACTIVE_GAME.get(user_id)
    game = GAMES.get(chat_id) if chat_id else None

    if not game or not game.started:
        await iq.answer(
            [],
            cache_time=0,
            is_personal=True,
            button=InlineQueryResultsButton(text=sc("no active game"), start_parameter="new"),
        )
        return

    player = game.get_player(user_id)
    if not player:
        await iq.answer([], cache_time=0, is_personal=True)
        return

    is_my_turn = (game.current_player().user_id == user_id) and (not game.waiting_color_from)
    results = []

    # Hamesha active player ko Draw (pehle) aur Pass (draw ke baad) dikhe
    if is_my_turn or (game.current_player().user_id == user_id):
        if game.has_drawn:
            results.append(
                InlineQueryResultCachedSticker(
                    id=f"ACT:pass:{uuid.uuid4().hex[:6]}",
                    sticker_file_id=ACTION_STICKERS["pass"],
                    input_message_content=InputTextMessageContent(
                        f"<blockquote>{mention_html(user_id, player.name)} {sc('passed')}</blockquote>",
                        parse_mode="HTML",
                    ),
                )
            )
        else:
            results.append(
                InlineQueryResultCachedSticker(
                    id=f"ACT:draw:{uuid.uuid4().hex[:6]}",
                    sticker_file_id=ACTION_STICKERS["draw"],
                    input_message_content=InputTextMessageContent(
                        f"<blockquote>{mention_html(user_id, player.name)} {sc('drew 1 card')}</blockquote>",
                        parse_mode="HTML",
                    ),
                )
            )

        # 2. Call Bluff button (looks like sticker, sends text action)
        if game.last_wd4_target_id == user_id:
            results.append(
                InlineQueryResultCachedSticker(
                    id=f"ACT:bluff:{uuid.uuid4().hex[:6]}",
                    sticker_file_id=ACTION_STICKERS["call_bluff"],
                    input_message_content=InputTextMessageContent(
                        f"<blockquote>{mention_html(user_id, player.name)} {sc('bluffed')}</blockquote>",
                        parse_mode="HTML",
                    ),
                )
            )

    # 3. Actual Game Cards
    for card in player.hand:
        playable = is_my_turn and game.can_play(card)
        st_id = get_sticker(card, disabled=not playable)
        if not st_id:
            continue
        results.append(
            InlineQueryResultCachedSticker(
                id=(f"CARD:{card}:{uuid.uuid4().hex[:6]}" if playable else f"LOCK:{card}:{uuid.uuid4().hex[:6]}"),
                sticker_file_id=st_id,
            )
        )

    # 4. Info (!) button (looks like sticker, sends formatted quote text)
    results.append(
        InlineQueryResultCachedSticker(
            id=f"ACT:info:{uuid.uuid4().hex[:6]}",
            sticker_file_id=ACTION_STICKERS["info"],
            input_message_content=InputTextMessageContent(
                get_game_info_text(game),
                parse_mode="HTML",
            ),
        )
    )

    await iq.answer(results[:50], cache_time=0, is_personal=True)

async def chosen_inline_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cir = update.chosen_inline_result
    if not cir:
        return
    user_id = cir.from_user.id
    result_id = cir.result_id
    chat_id = USER_ACTIVE_GAME.get(user_id)
    game = GAMES.get(chat_id) if chat_id else None
    if not game or not game.started:
        return

    if result_id.startswith("ACT:info:") or result_id.startswith("LOCK:"):
        return

    if game.waiting_color_from:
        return

    player = game.get_player(user_id)
    if not player or game.current_player().user_id != user_id:
        return

    if result_id.startswith("ACT:draw:"):
        game.cancel_timer()
        player.afk_strikes = 0
        player.hand.append(game.draw_one())
        game.has_drawn = True
        game.last_wd4_target_id = None
        await send_turn_prompt(context, game)
    elif result_id.startswith("ACT:pass:"):
        game.cancel_timer()
        player.afk_strikes = 0
        game.next_turn(1)
        await send_turn_prompt(context, game)
    elif result_id.startswith("ACT:bluff:"):
        await execute_call_bluff(context, game, player)
    elif result_id.startswith("CARD:"):
        card = result_id.split(":")[1]
        if card in player.hand and game.can_play(card):
            await execute_play_card(context, game, player, card)

# ================= CALLBACK HANDLER =================
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query:
        return
    data = query.data
    user = query.from_user
    chat_id = query.message.chat_id

    if data == "uno:back":
        await query.answer()
        is_owner_dm = (user.id == OWNER_ID and query.message.chat.type == "private")
        await query.edit_message_text(
            get_start_text(is_owner_dm=is_owner_dm),
            parse_mode="HTML",
            reply_markup=start_keyboard(),
        )
        return

    if data == "uno:help":
        await query.answer()
        await query.edit_message_text(
            get_help_text(),
            parse_mode="HTML",
            reply_markup=help_keyboard(),
        )
        return

    if data == "uno:admin:refresh" and user.id == OWNER_ID:
        await query.answer()
        auth_list = ", ".join(f"@{u}" for u in AUTHORIZED_USERS) if AUTHORIZED_USERS else sc("none")
        await query.edit_message_text(
            f"<blockquote>👑 <b>{sc('owner admin panel')}</b>\n"
            "━━━━━━━━━━━━━━━\n"
            f"• <code>/authorize @username</code>\n"
            f"• <code>/unauthorize @username</code>\n"
            f"• <code>/authlist</code>\n"
            f"• <code>/addbot</code>\n\n"
            f"✅ {sc('authorized')}: {auth_list}</blockquote>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(sc("🔄 refresh"), callback_data="uno:admin:refresh")]]),
        )
        return

    if data.startswith("uno:color:"):
        game = GAMES.get(chat_id)
        if not game or user.id != game.waiting_color_from:
            await query.answer(sc("not your choice!"), show_alert=True)
            return
        await query.answer()
        chosen = data.split(":")[2]
        game.current_color = chosen
        game.waiting_color_from = None
        was_wd4 = game.pending_wild4_card
        game.pending_wild4_card = False

        await query.edit_message_text(
            f"<blockquote>🎨 <b>{sc('color')}:</b> {COLOR_EMOJI[chosen]} {sc(chosen)}</blockquote>",
            parse_mode="HTML",
        )
        if was_wd4:
            game.next_turn(1)
            target = game.current_player()
            game.last_wd4_target_id = target.user_id
            for _ in range(4):
                target.hand.append(game.draw_one())
            await send_turn_prompt(context, game, note=f"<blockquote>💥 {mention_html(target.user_id, target.name)} {sc('drew 4 cards')}</blockquote>")
        else:
            game.next_turn(1)
            await send_turn_prompt(context, game)

# ================= ADMIN COMMANDS (OWNER ONLY — HIDDEN) =================
async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if update.effective_chat.type != "private" or user.id != OWNER_ID:
        return
    auth_list = ", ".join(f"@{u}" for u in AUTHORIZED_USERS) if AUTHORIZED_USERS else sc("none")
    await update.message.reply_text(
        f"<blockquote>👑 <b>{sc('owner admin panel')}</b>\n"
        "━━━━━━━━━━━━━━━\n"
        f"• <code>/authorize @username</code> — {sc('allow bot play')}\n"
        f"• <code>/unauthorize @username</code> — {sc('remove access')}\n"
        f"• <code>/authlist</code> — {sc('view list')}\n"
        f"• <code>/addbot</code> — {sc('add uno bot in lobby')}\n\n"
        f"✅ {sc('authorized')}: {auth_list}</blockquote>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(sc("🔄 refresh"), callback_data="uno:admin:refresh")]]),
    )

async def authorize_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    if not context.args:
        await update.message.reply_text(sc("usage: /authorize @username"))
        return
    target = context.args[-1].lstrip("@").lower()
    AUTHORIZED_USERS.add(target)
    await update.message.reply_text(f"<blockquote>✅ @{target} {sc('authorized')}</blockquote>", parse_mode="HTML")

async def unauthorize_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    if not context.args:
        await update.message.reply_text(sc("usage: /unauthorize @username"))
        return
    target = context.args[-1].lstrip("@").lower()
    AUTHORIZED_USERS.discard(target)
    await update.message.reply_text(f"<blockquote>❌ @{target} {sc('removed')}</blockquote>", parse_mode="HTML")

async def authlist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    auth_list = ", ".join(f"@{u}" for u in AUTHORIZED_USERS) if AUTHORIZED_USERS else sc("none")
    await update.message.reply_text(f"<blockquote>✅ {sc('authorized')}: {auth_list}</blockquote>", parse_mode="HTML")

# ================= MENU COMMANDS =================
async def new_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user
    if chat_id in GAMES:
        await update.message.reply_text(f"<blockquote>⚠️ {sc('game already running. use /join or /kill')}</blockquote>", parse_mode="HTML")
        return
    game = Game(chat_id=chat_id, host_id=user.id)
    GAMES[chat_id] = game
    await update.message.reply_text(
        f"<blockquote>"
        f"🃏 <b>{sc('new uno game created')}</b>\n"
        f"👑 {sc('host')}: {mention_html(user.id, user.first_name)}\n\n"
        f"• /join — {sc('join the game')}\n"
        f"• /start — {sc('start the game')}\n"
        f"• /close — {sc('close lobby (host only)')}\n"
        f"• /open — {sc('open lobby (host only)')}"
        f"</blockquote>",
        parse_mode="HTML",
    )

async def join_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user
    game = GAMES.get(chat_id)
    if not game:
        is_owner_dm = (user.id == OWNER_ID and update.effective_chat.type == "private")
        await update.message.reply_text(
            get_start_text(is_owner_dm=is_owner_dm),
            parse_mode="HTML",
            reply_markup=start_keyboard(),
        )
        return
    if game.closed:
        await update.message.reply_text(f"<blockquote>🔒 {sc('lobby is closed')}</blockquote>", parse_mode="HTML")
        return
    if game.get_player(user.id):
        await update.message.reply_text(f"<blockquote>⚠️ {sc('you are already in the game')}</blockquote>", parse_mode="HTML")
        return
    p = Player(user_id=user.id, name=user.first_name)
    if game.started:
        p.hand = [game.draw_one() for _ in range(7)]
    game.players.append(p)
    USER_ACTIVE_GAME[user.id] = chat_id
    await update.message.reply_text(
        f"<blockquote>✅ {mention_html(user.id, user.first_name)} {sc('joined')} ({len(game.players)})</blockquote>",
        parse_mode="HTML",
    )

async def addbot_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_authorized(user):
        return
    chat_id = update.effective_chat.id
    game = GAMES.get(chat_id)
    if not game:
        await update.message.reply_text(
            f"<blockquote>⚠️ {sc('no active lobby. send /new first')}</blockquote>",
            parse_mode="HTML",
        )
        return
    if game.started:
        await update.message.reply_text(
            f"<blockquote>⚠️ {sc('game already started')}</blockquote>",
            parse_mode="HTML",
        )
        return
    if game.get_player(BOT_PLAYER_ID):
        await update.message.reply_text(
            f"<blockquote>⚠️ {sc('uno bot is already in the game')}</blockquote>",
            parse_mode="HTML",
        )
        return
    game.players.append(Player(user_id=BOT_PLAYER_ID, name="UNO Bot", is_bot=True))
    await update.message.reply_text(
        f"<blockquote>🤖 <b>{sc('uno bot')}</b> {sc('added to the game')} ({len(game.players)})</blockquote>",
        parse_mode="HTML",
    )

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user
    game = GAMES.get(chat_id)
    if not game:
        text = (
            f"<blockquote>"
            f"🃏 <b>ᴘʜ Uɴᴏ Bᴏᴛ &lt;//&gt;</b>\n\n"
            f"/new — {sc('create a new game')}\n"
            f"/join — {sc('join current game')}\n"
            f"/start — {sc('start the game')}\n"
            f"/leave — {sc('leave the game')}\n"
            f"/leaderboard — {sc('top players')}\n"
            f"/close — {sc('close lobby (host only)')}\n"
            f"/open — {sc('open lobby (host only)')}\n"
            f"/skip — {sc('skip current player')}\n"
            f"/kill — {sc('terminate game (host only)')}\n"
            f"/help — {sc('all commands')}"
        )
        if user.id == OWNER_ID and update.effective_chat.type == "private":
            text += f"\n\n👑 {sc('owner')}: /admin | /addbot"
        text += "</blockquote>"
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=start_keyboard())
        return

    if game.started or user.id != game.host_id:
        return

    if len(game.players) < 2:
        await update.message.reply_text(
            f"<blockquote>⚠️ {sc('at least 2 players needed to start')}</blockquote>",
            parse_mode="HTML",
        )
        return

    game.started = True
    game.deck = create_deck()
    random.shuffle(game.players)
    for p in game.players:
        p.hand = [game.draw_one() for _ in range(7)]

    first = game.draw_one()
    while first in ("wild", "wild_draw4"):
        game.deck.insert(0, first)
        random.shuffle(game.deck)
        first = game.draw_one()
    game.discard.append(first)
    c, _ = parse_card(first)
    game.current_color = c

    await update.message.reply_text(
        f"<blockquote>🚀 <b>{sc('game started!')}</b> {sc('7 cards dealt')}</blockquote>",
        parse_mode="HTML",
    )
    st_id = get_sticker(first)
    if st_id:
        await context.bot.send_sticker(chat_id=chat_id, sticker=st_id)
    await send_turn_prompt(context, game)

async def leave_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user
    game = GAMES.get(chat_id)
    if not game:
        return
    p = game.get_player(user.id)
    if not p:
        return
    idx = game.players.index(p)
    game.players.remove(p)
    USER_ACTIVE_GAME.pop(user.id, None)
    await update.message.reply_text(
        f"<blockquote>🚪 {mention_html(user.id, user.first_name)} {sc('left the game')}</blockquote>",
        parse_mode="HTML",
    )
    if len(game.players) == 0 or (game.started and len(game.players) < 2):
        game.cancel_timer()
        for pl in game.players:
            USER_ACTIVE_GAME.pop(pl.user_id, None)
        GAMES.pop(chat_id, None)
        await update.message.reply_text(f"<blockquote>🛑 {sc('game ended')}</blockquote>", parse_mode="HTML")
    elif game.started:
        game.current_idx %= len(game.players)
        if idx == game.current_idx:
            await send_turn_prompt(context, game)

async def close_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    game = GAMES.get(update.effective_chat.id)
    if not game:
        return
    if update.effective_user.id != game.host_id:
        await update.message.reply_text(f"<blockquote>🚫 {sc('only the host can close the lobby')}</blockquote>", parse_mode="HTML")
        return
    game.closed = True
    await update.message.reply_text(f"<blockquote>🔒 {sc('lobby closed')}</blockquote>", parse_mode="HTML")

async def open_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    game = GAMES.get(update.effective_chat.id)
    if not game:
        return
    if update.effective_user.id != game.host_id:
        await update.message.reply_text(f"<blockquote>🚫 {sc('only the host can open the lobby')}</blockquote>", parse_mode="HTML")
        return
    game.closed = False
    await update.message.reply_text(f"<blockquote>🔓 {sc('lobby opened')}</blockquote>", parse_mode="HTML")

async def kill_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    game = GAMES.get(chat_id)
    if not game or update.effective_user.id != game.host_id:
        return
    game.cancel_timer()
    for p in game.players:
        USER_ACTIVE_GAME.pop(p.user_id, None)
    GAMES.pop(chat_id, None)
    await update.message.reply_text(f"<blockquote>🛑 {sc('game terminated')}</blockquote>", parse_mode="HTML")

async def skip_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    game = GAMES.get(update.effective_chat.id)
    if not game or not game.started:
        return
    skipped = game.current_player()
    game.next_turn(1)
    await send_turn_prompt(context, game, note=f"<blockquote>⏭ {mention_html(skipped.user_id, skipped.name)} {sc('was skipped')}</blockquote>")

async def leaderboard_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(format_leaderboard_html(), parse_mode="HTML")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        get_help_text(),
        parse_mode="HTML",
        reply_markup=help_keyboard(),
    )

async def post_init(application):
    await application.bot.set_my_commands([
        BotCommand("new", sc("start a new game")),
        BotCommand("join", sc("join the current game")),
        BotCommand("start", sc("start the game")),
        BotCommand("leave", sc("leave the game")),
        BotCommand("leaderboard", sc("view top players")),
        BotCommand("close", sc("close the lobby")),
        BotCommand("open", sc("open the lobby")),
        BotCommand("skip", sc("skip current player")),
        BotCommand("kill", sc("terminate the game")),
        BotCommand("help", sc("show all commands")),
    ])
    print("UNO Bot ready! (Exact 4 action sticker buttons hardcoded)")

def main():
    app = ApplicationBuilder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("authorize", authorize_cmd))
    app.add_handler(CommandHandler("unauthorize", unauthorize_cmd))
    app.add_handler(CommandHandler("authlist", authlist_cmd))
    app.add_handler(CommandHandler("new", new_cmd))
    app.add_handler(CommandHandler("join", join_cmd))
    app.add_handler(CommandHandler(["addbot", "add_bot", "add"], addbot_cmd))
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("leave", leave_cmd))
    app.add_handler(CommandHandler("leaderboard", leaderboard_cmd))
    app.add_handler(CommandHandler("close", close_cmd))
    app.add_handler(CommandHandler("open", open_cmd))
    app.add_handler(CommandHandler("skip", skip_cmd))
    app.add_handler(CommandHandler("kill", kill_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(InlineQueryHandler(inline_query_handler))
    app.add_handler(ChosenInlineResultHandler(chosen_inline_handler))
    app.run_polling()

if __name__ == "__main__":
    main()
