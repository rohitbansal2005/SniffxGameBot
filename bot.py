import logging
import asyncio
import os
import traceback
from typing import Optional
from telegram import (
    Update, 
    InlineKeyboardButton, 
    InlineKeyboardMarkup, 
    constants
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    CallbackQueryHandler,
    filters,
)

from src.config import Config
from src.engine import GameEngine, GamePhase, Alignment
from src.db import db
from src.narrator import AINarrator

# --- Logging Setup ---
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO,
    handlers=[
        logging.FileHandler("bot_error.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Global memory storage
games: dict[int, GameEngine] = {}

def get_game(chat_id) -> Optional[GameEngine]:
    """Strictly fetch game using integer chat_id."""
    return games.get(int(chat_id))

# --- DB Integration Helpers ---

async def save_game_state(game: GameEngine):
    try:
        if game.phase == GamePhase.ENDED:
            await db.remove_game(int(game.chat_id))
        else:
            await db.save_game(int(game.chat_id), game.to_json())
    except Exception as e:
        logger.error(f"DB Save Error: {e}")

async def load_games_task():
    global games
    try:
        saved_games = await db.load_all_games()
        for chat_id, json_data in saved_games.items():
            games[int(chat_id)] = GameEngine.from_json(json_data)
        logger.info(f"Loaded {len(games)} active games.")
    except Exception as e:
        logger.error(f"DB Load Error: {e}")

# --- UI Helpers ---

def build_lobby_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🎮 Join Game", callback_data="join"),
        InlineKeyboardButton("🚪 Leave", callback_data="leave")
    ]])

def build_target_keyboard(players_list: list, prefix: str) -> InlineKeyboardMarkup:
    keyboard = []
    row = []
    for p in players_list:
        if p.is_alive:
            btn = InlineKeyboardButton(f"{p.username}", callback_data=f"{prefix}:{p.user_id}")
            row.append(btn)
            if len(row) == 2:
                keyboard.append(row)
                row = []
    if row: keyboard.append(row)
    if prefix == "vote":
        keyboard.append([InlineKeyboardButton("🗳️ Retract Vote", callback_data="vote:retract")])
    elif prefix == "action":
        keyboard.append([InlineKeyboardButton("⏩ Pass Action", callback_data="action:pass")])
    return InlineKeyboardMarkup(keyboard)

async def update_lobby_ui(chat_id: int, context: ContextTypes.DEFAULT_TYPE, timer_val: int = None):
    game = get_game(chat_id)
    if not game or not game.lobby_msg_id:
        return

    players = list(game.players.values())
    players_names = "\n".join([f"- {p.username}" for p in players])
    display_timer = f"{timer_val}s" if timer_val is not None else "Updating..."
    
    text = (
        "🎭 **SNIFFX MAFIA LOBBY** 🎭\n\n"
        f"**Underworld Recruits ({len(players)}):**\n"
        f"{players_names if players_names else 'None yet'}\n\n"
        f"⏳ **Joining Close In:** {display_timer}\n\n"
        "Click the button below to enlist. Need 3+ players."
    )
    
    try:
        await context.bot.edit_message_text(
            chat_id=int(chat_id),
            message_id=game.lobby_msg_id,
            text=text,
            reply_markup=build_lobby_keyboard(),
            parse_mode=constants.ParseMode.MARKDOWN
        )
    except Exception as e:
        if "Message not modified" not in str(e):
            logger.debug(f"UI Update error: {e}")

# --- Command Handlers ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome = (
        "🕴️ **WELCOME TO SNIFFX MAFIA** 🕴️\n\n"
        "I am **Sniffx**, your AI-powered game master.\n\n"
        "📍 **Commands:**\n"
        "/create - Start a lobby (Group Only)\n"
        "/rules - Game Guide\n"
        "/reset - Reset a stuck game\n"
        "/stats - View your wins"
    )
    await update.message.reply_text(welcome, parse_mode=constants.ParseMode.MARKDOWN)

async def rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = (
        "📖 **SNIFFX RULES** 📖\n\n"
        "1. Host `/create` karta hai.\n"
        "2. Players `/join` karte hain (DMs mein roles aate hain).\n"
        "3. Mafia raat mein maarne ke liye target chunta hai.\n"
        "4. Din mein log discussion karke Vote dete hain."
    )
    await update.message.reply_text(help_text, parse_mode=constants.ParseMode.MARKDOWN)

async def reset_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = int(update.effective_chat.id)
    if update.effective_user.id != Config.ADMIN_USER_ID:
        return await update.message.reply_text("Only Host can reset.")
    if chat_id in games:
        del games[chat_id]
        await db.remove_game(chat_id)
    await update.message.reply_text("🧼 **CLEAN RESET DONE.** Try /create now.")

async def check_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = int(update.effective_chat.id)
    game = get_game(chat_id)
    if not game: return await update.message.reply_text("No game in memory.")
    await update.message.reply_text(f"DEBUG: {len(game.players)} players found here.")

async def top_players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    top = await db.get_top_players()
    if not top: return await update.message.reply_text("Leaderboard is empty!")
    res = "🏆 **GLOBAL LEADERBOARD** 🏆\n\n"
    for i, (name, wins) in enumerate(top, 1):
        res += f"{i}. {name} — {wins} wins\n"
    await update.message.reply_text(res, parse_mode=constants.ParseMode.MARKDOWN)

async def my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    data = await db.get_user(user.id)
    if not data: return await update.message.reply_text("No stats found.")
    res = f"📊 **STATS FOR {user.first_name}**\n\nCoins: {data['coins']}\nWins: {data['wins']}\nLosses: {data['losses']}"
    await update.message.reply_text(res, parse_mode=constants.ParseMode.MARKDOWN)

async def create_lobby(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = int(update.effective_chat.id)
    if update.effective_chat.type == constants.ChatType.PRIVATE:
        return await update.message.reply_text("❌ Go to a Group to start!")

    if chat_id in games and games[chat_id].phase != GamePhase.ENDED:
        return await update.message.reply_text("🛑 Match already running! Use /reset.")

    game = GameEngine(chat_id)
    games[chat_id] = game
    
    msg = await update.message.reply_text(
        "🎭 **A NEW GAME IS STARTING!** 🎭\n\n⏳ **Time Left:** 60s\nJoin below!",
        reply_markup=build_lobby_keyboard(),
        parse_mode=constants.ParseMode.MARKDOWN
    )
    game.lobby_msg_id = msg.message_id
    await save_game_state(game)

    context.application.create_task(lobby_timer_task(chat_id, context))

async def lobby_timer_task(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    current_timer = 60
    while current_timer > 0:
        step = 5 if current_timer > 10 else 1
        await asyncio.sleep(step)
        current_timer -= step
        
        game = get_game(chat_id)
        if not game or game.phase != GamePhase.LOBBY: return
        await update_lobby_ui(chat_id, context, current_timer)

    game = get_game(chat_id)
    if not game or game.phase != GamePhase.LOBBY: return

    if len(game.players) < 3:
        await context.bot.send_message(chat_id=chat_id, text="🤡 **CANCELLED.** Too few cowards joined.")
        game.phase = GamePhase.ENDED
        await save_game_state(game)
    else:
        await context.bot.send_message(chat_id=chat_id, text="🔒 **LOBBY CLOSED.** Roles incoming...")
        await start_game_logic(chat_id, context)

async def start_game_logic(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    game = get_game(chat_id)
    if not game: return

    if game.lobby_msg_id:
        try: await context.bot.edit_message_reply_markup(chat_id=chat_id, message_id=game.lobby_msg_id, reply_markup=None)
        except: pass

    player_count = len(game.players)
    roles = ["mafioso", "cop", "doctor"]
    if player_count >= 5: roles.append("framer")
    if player_count >= 6: roles.append("silencer")
    if player_count >= 7: roles.append("jester")
    roles += ["vanilla"] * (player_count - len(roles))

    msg = game.start_game(roles)
    await context.bot.send_message(chat_id=chat_id, text=msg, parse_mode=constants.ParseMode.MARKDOWN)
    await context.bot.send_message(chat_id=chat_id, text="📬 **ROLES SENT.** Check your Private DMs!", parse_mode=constants.ParseMode.MARKDOWN)
    
    try: await context.bot.set_chat_permissions(chat_id=chat_id, permissions=constants.ChatPermissions(can_send_messages=False))
    except: pass
    await save_game_state(game)

    for p in game.players.values():
        kb = None
        if p.is_alive and p.role:
            if p.role.night_action: kb = build_target_keyboard(list(game.players.values()), "action")
            elif p.role.alignment == Alignment.MAFIA: kb = build_target_keyboard(list(game.players.values()), "kill")
            try:
                await context.bot.send_message(chat_id=p.user_id, text=f"📜 **ROLE:** {p.role.icon} {p.role.name}\n\n_{p.role.info}_", reply_markup=kb, parse_mode=constants.ParseMode.MARKDOWN)
            except:
                await context.bot.send_message(chat_id=chat_id, text=f"⚠️ @{p.username} - Open Private DM first!")

async def start_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = int(update.effective_chat.id)
    if update.effective_user.id != Config.ADMIN_USER_ID:
        return await update.message.reply_text("Only Host can start manually.")
    await start_game_logic(chat_id, context)

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    data = query.data
    chat_id = int(query.message.chat_id)
    await query.answer()

    game = get_game(chat_id)
    if not game: return

    if data == "join":
        if game.phase == GamePhase.LOBBY:
            if game.add_player(user.id, user.username or user.first_name):
                logger.info(f"Join: {user.first_name}")
                await save_game_state(game)
                await query.answer(f"✅ Recruited!")
                await update_lobby_ui(chat_id, context)
    
    elif data == "leave":
        if game and user.id in game.players:
            del game.players[user.id]
            await save_game_state(game)
            await query.answer("Left.")
            await update_lobby_ui(chat_id, context)
            
    elif ":" in data:
        prefix, target_id_str = data.split(":")
        target_id = int(target_id_str) if target_id_str not in ["retract", "pass"] else target_id_str
        player_game = next((g for g in games.values() if user.id in g.players), None)
        if not player_game: return

        if prefix == "action":
            if target_id == "pass":
                player_game.players[user.id].action_submitted = True
                await query.edit_message_text("⏩ Action skipped.")
            else:
                success, msg = player_game.submit_action(user.id, [target_id])
                await query.edit_message_text(msg)
            await save_game_state(player_game)
            if all(p.action_submitted for p in player_game.players.values() if p.is_alive and p.role and p.role.night_action):
                if player_game.mafia_kill_target or not [p for p in player_game.players.values() if p.is_alive and p.role.alignment == Alignment.MAFIA]:
                    await resolve_night_phase(player_game, context)

        elif prefix == "kill":
            success, msg = player_game.submit_mafia_kill(user_id=user.id, target_id=target_id)
            await query.edit_message_text(msg)
            await save_game_state(player_game)
            if all(p.action_submitted for p in player_game.players.values() if p.is_alive and p.role and p.role.night_action):
                await resolve_night_phase(player_game, context)

        elif prefix == "vote":
            t_id = None if target_id == "retract" else int(target_id)
            success, msg, lynch_results = player_game.submit_vote(user.id, t_id)
            await context.bot.send_message(player_game.chat_id, f"🗳️ {user.first_name}: {msg}")
            await save_game_state(player_game)
            if lynch_results: await resolve_day(player_game, context, lynch_results)

async def resolve_night_phase(game: GameEngine, context: ContextTypes.DEFAULT_TYPE):
    await context.bot.send_chat_action(chat_id=game.chat_id, action=constants.ChatAction.TYPING)
    await asyncio.sleep(2)
    try: await context.bot.set_chat_permissions(chat_id=game.chat_id, permissions=constants.ChatPermissions(can_send_messages=True))
    except: pass
    results = game.resolve_night()
    story = await AINarrator.generate_story(results)
    await context.bot.send_message(chat_id=game.chat_id, text="🌅 **BREAKING DAWN**\n\n" + story, parse_mode=constants.ParseMode.MARKDOWN)
    await save_game_state(game)
    winner = game.check_win_condition()
    if winner: await end_game(game, context, winner)
    else:
        kb = build_target_keyboard(list(game.players.values()), "vote")
        await context.bot.send_message(chat_id=game.chat_id, text="🕒 **Day Phase begins.**", reply_markup=kb)

async def resolve_day(game: GameEngine, context: ContextTypes.DEFAULT_TYPE, results: list):
    await context.bot.send_message(chat_id=game.chat_id, text="\n".join(results), parse_mode=constants.ParseMode.MARKDOWN)
    winner = game.check_win_condition()
    if winner: await end_game(game, context, winner)
    else:
        try: await context.bot.set_chat_permissions(chat_id=game.chat_id, permissions=constants.ChatPermissions(can_send_messages=False))
        except: pass
        await save_game_state(game)
        await context.bot.send_message(chat_id=game.chat_id, text="🌙 Night falls...")
        for p in game.players.values():
            if not p.is_alive: continue
            kb = None
            if p.role.night_action: kb = build_target_keyboard(list(game.players.values()), "action")
            elif p.role.alignment == Alignment.MAFIA: kb = build_target_keyboard(list(game.players.values()), "kill")
            if kb: await context.bot.send_message(chat_id=p.user_id, text="📍 Night Action:", reply_markup=kb)

async def end_game(game: GameEngine, context: ContextTypes.DEFAULT_TYPE, winner: Alignment):
    text = f"🏆 **GAME OVER!** {winner.value} wins!"
    await context.bot.send_message(chat_id=game.chat_id, text=text, parse_mode=constants.ParseMode.MARKDOWN)
    for p in game.players.values():
        await db.update_user_stats(p.user_id, p.username, (p.role.alignment == winner))
    game.phase = GamePhase.ENDED
    await save_game_state(game)

async def post_init(application):
    await db.connect()
    await load_games_task()

def main():
    Config.validate()
    app = ApplicationBuilder().token(Config.TELEGRAM_BOT_TOKEN).build()
    app.post_init = post_init
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reset", reset_command))
    app.add_handler(CommandHandler("check", check_command))
    app.add_handler(CommandHandler("rules", rules))
    app.add_handler(CommandHandler("top", top_players))
    app.add_handler(CommandHandler("stats", my_stats))
    app.add_handler(CommandHandler("create", create_lobby))
    app.add_handler(CommandHandler("start_game", start_game))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.run_polling()

if __name__ == '__main__':
    try:
        main()
    except Exception:
        with open("bot_error.log", "a") as f:
            f.write("\n" + "="*20 + "\n")
            f.write(traceback.format_exc())
        logger.error("A fatal error occurred. Check bot_error.log.")