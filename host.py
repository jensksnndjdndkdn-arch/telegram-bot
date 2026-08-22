# host_bot.py
import telebot
from telebot import types
import os
import time
import subprocess
import sys
import json
import re
import threading
import signal

TOKEN = "8870875386:AAFoevsTI9XBxQPgJQaXgqZWaaxbj5ZKMvY"
ADMIN_ID = 8550606482

bot = telebot.TeleBot(TOKEN)

BOT_NAME = "Aura Host Bot 3.0"

# ========== FIXED PATHS (Termux safe - no more double bots/bots) ==========
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BOTS_DIR = os.path.join(BASE_DIR, "bots")
PHOTO_FILE = os.path.join(BASE_DIR, "aura.jpg")
PREMIUM_FILE = os.path.join(BASE_DIR, "premium.json")
FREE_USED_FILE = os.path.join(BASE_DIR, "free_used.json")
END_TIMES_FILE = os.path.join(BASE_DIR, "end_times.json")
PROMO_FILE = os.path.join(BASE_DIR, "promo.json")
SHARES_FILE = os.path.join(BASE_DIR, "shares.json")
SHARE_REWARDS_FILE = os.path.join(BASE_DIR, "share_rewards.json")
USERS_FILE = os.path.join(BASE_DIR, "users.json")
BLOCKED_FILE = os.path.join(BASE_DIR, "blocked.json")
META_FILE = os.path.join(BASE_DIR, "file_meta.json")
KEYS_FILE = os.path.join(BASE_DIR, "premium_keys.json")
# ========================================================================

# Fixed promo code - only this code works, only owner can activate/deactivate
FIXED_PROMO_CODE = "exploit jatin"
FREE_TRIAL_SECONDS = 300           # 5 minutes free demo for new users
AUTO_RESTART_DELAY = 300           # 5 minutes after free trial ends
PREMIUM_DAYS = 25                  # Paid / key slots work for 25 days
SLOT_PRICE = 20                    # ₹20 per slot
MAX_SLOTS = 3                      # Only 3 slots
DEFAULT_PREMIUM_KEY = "host bot premium key"

os.makedirs(BOTS_DIR, exist_ok=True)

premium_users = set()
free_used = set()
pending_upload = {}
running = {}
start_times = {}
end_times = {}
timers = {}
admin_states = {}  # Stores dynamic step state for admin operations
promo_codes = {}
share_counts = {}
share_rewards = {}
restart_timers = {}  # for 5-min auto restart after free trial
all_users = set()   # track every user who used the bot
blocked_users = set()
file_meta = {}      # key: "uid_slot" → {name, size, time}
premium_key = DEFAULT_PREMIUM_KEY  # current active key (only admin knows/changes)


def save_promos():
    with open(PROMO_FILE, "w") as f:
        json.dump(promo_codes, f)

def save_meta():
    with open(META_FILE, "w") as f:
        json.dump(file_meta, f)

def save_premium_key():
    with open(KEYS_FILE, "w") as f:
        json.dump({"key": premium_key}, f)

def format_size(num_bytes):
    """Human readable file size (same as mobile download folder shows)"""
    if num_bytes is None:
        return "—"
    try:
        num = float(num_bytes)
    except:
        return "—"
    for unit in ["B", "KB", "MB", "GB"]:
        if num < 1024:
            return f"{num:.1f} {unit}" if unit != "B" else f"{int(num)} B"
        num /= 1024
    return f"{num:.1f} TB"

def get_meta(uid, slot):
    return file_meta.get(f"{uid}_{slot}", {})

def set_meta(uid, slot, name, size):
    file_meta[f"{uid}_{slot}"] = {
        "name": name or "unknown.py",
        "size": size or 0,
        "time": time.time()
    }
    save_meta()

def clear_meta(uid, slot):
    key = f"{uid}_{slot}"
    if key in file_meta:
        del file_meta[key]
        save_meta()

def save_shares():
    with open(SHARES_FILE, "w") as f:
        json.dump({str(k): v for k, v in share_counts.items()}, f)

def save_share_rewards():
    with open(SHARE_REWARDS_FILE, "w") as f:
        json.dump({str(k): v for k, v in share_rewards.items()}, f)

def save_users():
    with open(USERS_FILE, "w") as f:
        json.dump(list(all_users), f)

def save_blocked():
    with open(BLOCKED_FILE, "w") as f:
        json.dump(list(blocked_users), f)

def promo_duration_seconds(label):
    return {
        "1 min": 60, "2 min": 120, "3 min": 180,
        "1 hour": 3600, "2 hours": 7200, "3 hours": 10800,
        "1 day": 86400, "2 days": 172800, "3 days": 259200,
        "4 days": 345600, "5 days": 432000, "6 days": 518400,
        "7 days": 604800
    }.get(label, 0)

def active_promo(code):
    """Check if the fixed promo code is currently active"""
    info = promo_codes.get(FIXED_PROMO_CODE.upper())
    return bool(info and float(info.get("expires", 0)) > time.time())

def promo_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)
    labels = ["1 min", "2 min", "3 min", "1 hour", "2 hours", "3 hours",
              "1 day", "2 days", "3 days", "4 days", "5 days", "6 days", "7 days"]
    for label in labels:
        kb.add(types.InlineKeyboardButton(label, callback_data="promo_dur_" + label.replace(" ", "_")))
    kb.add(types.InlineKeyboardButton("🔙 Back", callback_data="admin_promo"))
    return kb

def admin_promo_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("🎟️ Activate Promo (exploit jatin)", callback_data="admin_new_promo"))
    status = "Deactivate Promo ❌" if active_promo(FIXED_PROMO_CODE) else "Promo already OFF"
    kb.add(types.InlineKeyboardButton(status, callback_data="admin_deactivate_promo"))
    kb.add(types.InlineKeyboardButton("📊 Share Leaderboard", callback_data="admin_share_board"))
    kb.add(types.InlineKeyboardButton("🔙 Back", callback_data="admin_panel"))
    return kb

def load_data():
    global premium_users, free_used, end_times, promo_codes, share_counts, share_rewards, all_users, blocked_users, file_meta, premium_key

    try:
        with open(PREMIUM_FILE, "r") as f:
            data = json.load(f)
            premium_users = set(int(x) for x in data)
    except:
        premium_users = set()

    # Owner is always premium
    premium_users.add(ADMIN_ID)

    try:
        with open(FREE_USED_FILE, "r") as f:
            free_used = set(json.load(f))
    except:
        free_used = set()

    try:
        with open(END_TIMES_FILE, "r") as f:
            raw = json.load(f)
            end_times = {}
            for k, v in raw.items():
                parts = k.split("_")
                if len(parts) == 2:
                    end_times[(int(parts[0]), int(parts[1]))] = float(v)
    except:
        end_times = {}

    try:
        with open(PROMO_FILE, "r") as f:
            promo_codes = json.load(f)
    except:
        promo_codes = {}

    try:
        with open(SHARES_FILE, "r") as f:
            share_counts = {int(k): int(v) for k, v in json.load(f).items()}
    except:
        share_counts = {}

    try:
        with open(SHARE_REWARDS_FILE, "r") as f:
            share_rewards = {int(k): float(v) for k, v in json.load(f).items()}
    except:
        share_rewards = {}

    try:
        with open(USERS_FILE, "r") as f:
            all_users = set(int(x) for x in json.load(f))
    except:
        all_users = set()

    try:
        with open(BLOCKED_FILE, "r") as f:
            blocked_users = set(int(x) for x in json.load(f))
    except:
        blocked_users = set()

    try:
        with open(META_FILE, "r") as f:
            file_meta = json.load(f)
    except:
        file_meta = {}

    try:
        with open(KEYS_FILE, "r") as f:
            data = json.load(f)
            premium_key = data.get("key", DEFAULT_PREMIUM_KEY)
    except:
        premium_key = DEFAULT_PREMIUM_KEY

def save_premium():
    with open(PREMIUM_FILE, "w") as f:
        json.dump(list(premium_users), f)

def save_free_used():
    with open(FREE_USED_FILE, "w") as f:
        json.dump(list(free_used), f)

def save_end_times():
    data = {f"{uid}_{slot}": ts for (uid, slot), ts in end_times.items()}
    with open(END_TIMES_FILE, "w") as f:
        json.dump(data, f)

load_data()

def is_owner(uid):
    return uid == ADMIN_ID

def is_premium(uid):
    return is_owner(uid) or uid in premium_users

def is_blocked(uid):
    return uid in blocked_users and not is_owner(uid)

def has_used_free(uid):
    if is_premium(uid):
        return False
    return uid in free_used

def get_file_path(uid, slot):
    return os.path.join(BOTS_DIR, f"{uid}_slot{slot}.py")

def is_running(uid, slot):
    key = (uid, slot)
    proc = running.get(key)
    if proc is None:
        return False
    # poll() is None means still running
    if proc.poll() is None:
        return True
    # Process already exited – clean up stale entry
    try:
        del running[key]
    except:
        pass
    return False

def get_remaining(uid, slot):
    key = (uid, slot)
    if key not in end_times:
        return 0
    remaining = end_times[key] - time.time()
    return max(0, int(remaining))

def extract_bot_token(path):
    """Try to extract Telegram bot token from uploaded .py file (common patterns)"""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        # Common patterns: TOKEN = "...", bot_token = '...', API_TOKEN = "..."
        patterns = [
            r'''(?:TOKEN|token|BOT_TOKEN|bot_token|API_TOKEN|api_token|TELEGRAM_TOKEN|telegram_token)\s*=\s*["']([0-9]{8,10}:[A-Za-z0-9_-]{30,})["']''',
            r'''TeleBot\s*\(\s*["']([0-9]{8,10}:[A-Za-z0-9_-]{30,})["']''',
            r'''["']([0-9]{8,10}:[A-Za-z0-9_-]{35,})["']''',  # fallback any token-like string
        ]
        for pat in patterns:
            m = re.search(pat, content)
            if m:
                return m.group(1)
    except:
        pass
    return None

def stop_bot(uid, slot):
    key = (uid, slot)
    if key in running:
        proc = running[key]
        try:
            if proc.pid:
                # Try process group first (because of start_new_session=True)
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                except Exception:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                try:
                    proc.wait(timeout=3)
                except Exception:
                    # Force kill if still alive
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        pass
        except Exception:
            pass
        try:
            del running[key]
        except Exception:
            pass
    if key in start_times:
        try:
            del start_times[key]
        except Exception:
            pass
    if key in timers:
        try:
            timers[key].cancel()
        except Exception:
            pass
        try:
            del timers[key]
        except Exception:
            pass
    if key in restart_timers:
        try:
            restart_timers[key].cancel()
        except Exception:
            pass
        try:
            del restart_timers[key]
        except Exception:
            pass

def auto_restart_after_delay(uid, slot):
    """Called 5 minutes after free trial ends - restart the bot and notify user"""
    key = (uid, slot)
    path = get_file_path(uid, slot)
    if not os.path.exists(path):
        return
    if is_running(uid, slot):
        return
    if is_blocked(uid):
        return

    try:
        err_log = os.path.join(BOTS_DIR, f"{uid}_slot{slot}.err")
        err_file = open(err_log, "w")
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        proc = subprocess.Popen(
            [sys.executable, "-u", path],
            stdout=subprocess.DEVNULL,
            stderr=err_file,
            cwd=os.path.dirname(path) or ".",
            start_new_session=True,
            env=env
        )
        running[key] = proc
        start_times[key] = time.time()
        try:
            err_file.close()
        except:
            pass

        # Give another full free trial period (no immediate fail check)
        end_times[key] = time.time() + FREE_TRIAL_SECONDS
        save_end_times()

        if key in timers:
            try:
                timers[key].cancel()
            except:
                pass
        t = threading.Timer(FREE_TRIAL_SECONDS, auto_stop, args=(uid, slot))
        t.start()
        timers[key] = t

        token = extract_bot_token(path)
        if token:
            try:
                user_bot = telebot.TeleBot(token)
                user_bot.send_message(
                    uid,
                    f"✅ <b>Bot Auto-Started!</b>\n\n"
                    f"Slot: <b>{slot}</b>\n"
                    f"Host: {BOT_NAME}\n\n"
                    f"Aapka bot successfully chal raha hai.",
                    parse_mode="HTML"
                )
            except:
                pass

        try:
            bot.send_message(
                uid,
                "╔══════════════════════════╗\n"
                "     ✅ BOT AUTO STARTED\n"
                "╚══════════════════════════╝\n\n"
                f"Aapka bot <b>Slot {slot}</b> mein start ho gaya hai!\n\n"
                "Ab aap use kar sakte ho.\n\n"
                f"⏰ Free demo: <b>5 minutes</b>\n\n"
                "⚡ Developer: Cyber Security 🌐",
                parse_mode="HTML"
            )
        except:
            pass
    except Exception as e:
        try:
            bot.send_message(uid, f"▶️ Auto start try kiya (Slot {slot}). Status check karo.")
        except:
            pass

def auto_stop(uid, slot):
    stop_bot(uid, slot)
    if not is_premium(uid):
        free_used.add(uid)
        save_free_used()
        key = (uid, slot)
        if key in end_times:
            del end_times[key]
            save_end_times()
        try:
            bot.send_message(
                uid,
                "╔══════════════════════════╗\n"
                "     ⏳ 5 MIN DEMO COMPLETE\n"
                "╚══════════════════════════╝\n\n"
                "Aapka free demo (5 min) khatam ho gaya hai.\n\n"
                "Bot band kar diya gaya hai.\n"
                "File safe hai, delete nahi hui.\n\n"
                "⚠️ Ye sirf <b>demo</b> tha.\n"
                "Agar bot ko properly chalana hai to:\n"
                "• Credit / Premium lo → @Exploit_own\n"
                f"• Ya Promo: <code>{FIXED_PROMO_CODE}</code>\n"
                "• Ya 🔑 Premium Key (admin se lo)\n\n"
                "Kal wapas aake demo try kar sakte ho.\n\n"
                f"💰 Har slot: ₹{SLOT_PRICE} • 25 days\n"
                "⚡ Developer: Cyber Security 🌐",
                parse_mode="HTML"
            )
        except:
            pass

        # Schedule auto restart after 5 minutes
        if key in restart_timers:
            try:
                restart_timers[key].cancel()
            except:
                pass
        rt = threading.Timer(AUTO_RESTART_DELAY, auto_restart_after_delay, args=(uid, slot))
        rt.start()
        restart_timers[key] = rt

def show_loading(chat_id):
    msg = bot.send_message(chat_id,
        "╔══════════════════════════╗\n"
        "         ⏳ LOADING\n"
        "╚══════════════════════════╝\n\n"
        "▒▒▒▒▒▒▒▒▒▒ 0%")
    progress = [
        ("█▒▒▒▒▒▒▒▒▒", "10%"), ("██▒▒▒▒▒▒▒▒", "20%"),
        ("███▒▒▒▒▒▒▒", "30%"), ("████▒▒▒▒▒▒", "40%"),
        ("█████▒▒▒▒▒", "50%"), ("██████▒▒▒▒", "60%"),
        ("███████▒▒▒", "70%"), ("████████▒▒", "80%"),
        ("█████████▒", "90%"), ("██████████", "100%"),
    ]
    for bar, pct in progress:
        time.sleep(0.07)
        try:
            bot.edit_message_text(
                f"╔══════════════════════════╗\n"
                f"         ⏳ LOADING\n"
                f"╚══════════════════════════╝\n\n"
                f"{bar} {pct}", chat_id, msg.message_id)
        except:
            break
    time.sleep(0.12)
    try:
        bot.delete_message(chat_id, msg.message_id)
    except:
        pass

def track_user(uid):
    if uid not in all_users:
        all_users.add(uid)
        save_users()

def main_keyboard(uid):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("🟢 📤 Upload Bot", callback_data="upload"),
        types.InlineKeyboardButton("🔵 🤖 Manage Bots", callback_data="manage"),
    )
    kb.add(
        types.InlineKeyboardButton("🟡 📊 Status", callback_data="status"),
        types.InlineKeyboardButton("🟣 👤 My Profile", callback_data="profile"),
    )
    kb.add(
        types.InlineKeyboardButton("🟠 🎟️ Promo Code", callback_data="promo_enter"),
        types.InlineKeyboardButton("🟤 📤 Share & Earn", callback_data="share"),
    )
    kb.add(
        types.InlineKeyboardButton("🔴 💳 Buy Credit", callback_data="credit"),
        types.InlineKeyboardButton("⚪ 📋 Price List", callback_data="pricelist"),
    )
    kb.add(
        types.InlineKeyboardButton("🟢 📢 Today's Update", callback_data="today_update"),
        types.InlineKeyboardButton("🔵 🔒 File Safety Info", callback_data="safety_info"),
    )
    kb.add(
        types.InlineKeyboardButton("🟣 👨‍💻 Host Bot Features", callback_data="features"),
        types.InlineKeyboardButton("⚡ Bot Speed", callback_data="bot_speed"),
    )
    if is_owner(uid):
        kb.add(types.InlineKeyboardButton("🔑 Admin Key Panel", callback_data="admin_key_panel"))
    else:
        kb.add(types.InlineKeyboardButton("🔑 Enter Premium Key", callback_data="enter_key"))
    if is_owner(uid):
        kb.add(types.InlineKeyboardButton("👑 Admin Panel 💎", callback_data="admin_panel"))
    return kb

def admin_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("➕ Add Premium 💎", callback_data="admin_add_prem"),
        types.InlineKeyboardButton("➖ Remove Premium 🗑️", callback_data="admin_rem_prem"),
    )
    kb.add(
        types.InlineKeyboardButton("📜 Premium Users List 💎", callback_data="admin_list_prem"),
        types.InlineKeyboardButton("🎟️ Promo Control", callback_data="admin_promo"),
    )
    kb.add(
        types.InlineKeyboardButton("👥 All Users List", callback_data="admin_list_users"),
        types.InlineKeyboardButton("🚫 Block User", callback_data="admin_block"),
    )
    kb.add(
        types.InlineKeyboardButton("✅ Unblock User", callback_data="admin_unblock"),
        types.InlineKeyboardButton("📜 Blocked List", callback_data="admin_list_blocked"),
    )
    kb.add(
        types.InlineKeyboardButton("✉️ Message User", callback_data="admin_msg_user"),
        types.InlineKeyboardButton("🔑 Key Control", callback_data="admin_key_panel"),
    )
    kb.add(types.InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    return kb

def slot_keyboard(uid):
    kb = types.InlineKeyboardMarkup(row_width=1)
    if is_premium(uid):
        for i in range(1, MAX_SLOTS + 1):
            kb.add(types.InlineKeyboardButton(f"🟢 ✅ Slot {i}", callback_data=f"upload_slot_{i}"))
    else:
        kb.add(types.InlineKeyboardButton("🟢 ✅ Slot 1 (Free 5 min)", callback_data="upload_slot_1"))
        for i in range(2, MAX_SLOTS + 1):
            kb.add(types.InlineKeyboardButton(f"🔴 🔒 Slot {i} • ₹{SLOT_PRICE}/25 days", callback_data="locked_slot"))
    kb.add(types.InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    return kb

def manage_keyboard(uid):
    kb = types.InlineKeyboardMarkup(row_width=2)
    for i in range(1, MAX_SLOTS + 1):
        if is_premium(uid) or i == 1:
            status = "🟢" if is_running(uid, i) else "🔴"
            kb.add(
                types.InlineKeyboardButton(f"{status} Start {i}", callback_data=f"start_{i}"),
                types.InlineKeyboardButton(f"⏹️ Stop {i}", callback_data=f"stop_{i}"),
            )
            kb.add(
                types.InlineKeyboardButton(f"📥 Download {i}", callback_data=f"download_{i}"),
                types.InlineKeyboardButton(f"🗑️ Delete {i}", callback_data=f"delete_{i}"),
            )
        else:
            kb.add(types.InlineKeyboardButton(f"🔴 🔒 Slot {i} • ₹{SLOT_PRICE}/25 days", callback_data="locked_slot"))
    kb.add(types.InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    return kb

def back_only_keyboard():
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    return kb

def safety_text():
    return (
        "╔══════════════════════════╗\n"
        "     🔒 FILE SAFETY INFO\n"
        "╚══════════════════════════╝\n\n"
        "✅ <b>Hum kisi ki file nahi churate!</b>\n"
        "✅ Aapki file is bot mein <b>100% safe</b> hai.\n\n"
        "⚙️ <b>Automatic System:</b>\n"
        "• Agar aap bot ko <b>Delete</b> karoge → file bhi delete ho jayegi.\n"
        "• Agar aapne <b>Premium / Key</b> liya hoga → aapka profile Premium rahega.\n"
        f"• Premium users ke <b>sab {MAX_SLOTS} slots unlocked 🔓</b> rehte hain (25 days).\n\n"
        "💙 Tension mat lo, freely use karo.\n\n"
        "⚡ Developer: Cyber Security 🌐"
    )

def update_text():
    return (
        "╔══════════════════════════╗\n"
        "     📢 TODAY'S UPDATE\n"
        "╚══════════════════════════╝\n\n"
        "✅ <b>Aaj ke Update (v3.0) mein:</b>\n"
        f"• Ab sirf <b>{MAX_SLOTS} slots</b> • har slot ₹{SLOT_PRICE} / 25 days\n"
        "• Free demo: <b>5 minutes</b> (new users)\n"
        "• 🔑 Premium Key system (admin dete hain)\n"
        "• Host Bot Features + Bot Speed button\n"
        "• Slots start/stop stable + reliable\n\n"
        f"💎 <b>Premium / Key</b> → {MAX_SLOTS} bots • 25 days\n"
        f"💰 Price: <b>₹{SLOT_PRICE}</b> per slot\n\n"
        "🔒 Files safe hain • Koi chori nahi\n\n"
        "⚡ Developer: Cyber Security 🌐"
    )

@bot.message_handler(commands=["start"])
def start(message):
    uid = message.from_user.id
    track_user(uid)

    if is_blocked(uid):
        return bot.reply_to(message, "🚫 Aapko is bot se block kar diya gaya hai.\nAdmin se contact karo.")

    if is_premium(uid):
        welcome_header = (
            "╔══════════════════════════════╗\n"
            "   💎 PREMIUM USER WELCOME 💎\n"
            "╚══════════════════════════════╝\n\n"
            "✨ <b>Welcome premium user!</b>\n"
            f"♾️ <b>{MAX_SLOTS} slots • 25 days</b> • be-fikr use karo.\n\n"
        )
    else:
        welcome_header = ""

    text = (
        f"{welcome_header}"
        "╔══════════════════════════╗\n"
        f"      🌐 {BOT_NAME}\n"
        "╚══════════════════════════╝\n\n"
        "🤖 <b>Bot Hosting Panel</b>\n"
        "⚡ Developer: Cyber Security\n\n"
        "📦 Apne bots yahan se manage karo.\n\n"
        "🆓 <b>Free</b> → 1 Slot • 5 Minutes (demo)\n"
        f"💎 <b>Premium / Key</b> → {MAX_SLOTS} Slots • 25 Days\n"
        f"💰 Har slot: <b>₹{SLOT_PRICE}</b>  |  🔑 Key se bhi unlock\n\n"
        f"👥 <b>{len(premium_users)}</b> users ne Premium / Key le liya hai\n\n"
        f"📢 <b>Update:</b> Ab {MAX_SLOTS} bots properly + Premium Key system!"
    )
    if os.path.exists(PHOTO_FILE):
        with open(PHOTO_FILE, "rb") as photo:
            bot.send_photo(message.chat.id, photo, caption=text, parse_mode="HTML", reply_markup=main_keyboard(uid))
    else:
        bot.send_message(message.chat.id, text, parse_mode="HTML", reply_markup=main_keyboard(uid))

    # Extra safety message (alag se)
    try:
        bot.send_message(message.chat.id, safety_text(), parse_mode="HTML")
    except:
        pass

@bot.message_handler(commands=["addcredit"])
def add_credit(message):
    if message.from_user.id != ADMIN_ID:
        return bot.reply_to(message, "🔒 Sirf Owner use kar sakta hai")
    try:
        uid = int(message.text.split()[1])
        premium_users.add(uid)
        save_premium()
        track_user(uid)
        bot.reply_to(message,
            f"✅ User `{uid}` ko Premium de diya gaya!",
            parse_mode="Markdown")
        try:
            bot.send_message(uid,
                "🎉 <b>Congratulations!</b>\n\n"
                "Aapko <b>Premium / Key</b> mil gaya hai!\n"
                f"Ab {MAX_SLOTS} Slots + 25 Days available hai.\n\n"
                "/start daba ke check karo.",
                parse_mode="HTML")
        except:
            pass
    except:
        bot.reply_to(message, "Usage: /addcredit <user_id>")

@bot.message_handler(commands=["removecredit"])
def remove_credit(message):
    if message.from_user.id != ADMIN_ID:
        return bot.reply_to(message, "🔒 Sirf Owner use kar sakta hai")
    try:
        uid = int(message.text.split()[1])
        if uid == ADMIN_ID:
            return bot.reply_to(message, "❌ Owner ka premium nahi hata sakte.")
        premium_users.discard(uid)
        save_premium()
        bot.reply_to(message, f"✅ User `{uid}` ka Premium hata diya!", parse_mode="Markdown")
        try:
            bot.send_message(uid, "ℹ️ Aapka Premium Membership hata diya gaya hai.")
        except:
            pass
    except:
        bot.reply_to(message, "Usage: /removecredit <user_id>")

@bot.callback_query_handler(func=lambda call: True)
def callbacks(call):
    uid = call.from_user.id
    data = call.data
    track_user(uid)

    if is_blocked(uid):
        bot.answer_callback_query(call.id, "🚫 Aap blocked ho.", show_alert=True)
        return

    if data == "admin_panel":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied! Sirf Admin ke liye hai.", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        text = (
            "╔══════════════════════════╗\n"
            "       👑 ADMIN PANEL 💎\n"
            "╚══════════════════════════╝\n\n"
            "Welcome Admin! Yahan se aap control kar sakte hain:\n\n"
            "• ➕ Add Premium User\n"
            "• ➖ Remove Premium User\n"
            "• 📜 Premium Users List\n"
            "• 🎟️ Promo Control (Activate / Deactivate)\n"
            "• 👥 All Users List\n"
            "• 🚫 Block / ✅ Unblock User\n"
            "• ✉️ Message any User\n"
        )
        bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=admin_keyboard())
        return

    if data == "admin_add_prem":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        admin_states[uid] = "awaiting_add_prem_id"
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "╔══════════════════════════╗\n"
            "     ➕ ADD PREMIUM USER\n"
            "╚══════════════════════════╝\n\n"
            "Kripya us user ki <b>Telegram Chat ID</b> bhejo jisko Premium dena hai:",
            parse_mode="HTML",
            reply_markup=back_only_keyboard()
        )
        return

    if data == "admin_rem_prem":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        admin_states[uid] = "awaiting_rem_id"
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "╔══════════════════════════╗\n"
            "   ➖ REMOVE PREMIUM USER\n"
            "╚══════════════════════════╝\n\n"
            "Kripya us user ki <b>Telegram Chat ID</b> bhejo jiska Premium Membership hatana chahte ho:",
            parse_mode="HTML",
            reply_markup=back_only_keyboard()
        )
        return

    if data == "admin_list_prem":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        if not premium_users:
            text = (
                "╔══════════════════════════╗\n"
                "    📜 PREMIUM USERS LIST\n"
                "╚══════════════════════════╝\n\n"
                "❌ Abhi koi premium user nahi hai."
            )
        else:
            text = (
                "╔══════════════════════════╗\n"
                "    📜 PREMIUM USERS LIST\n"
                "╚══════════════════════════╝\n\n"
            )
            for i, pid in enumerate(sorted(premium_users), 1):
                mark = " (Owner)" if pid == ADMIN_ID else ""
                text += f"{i}. <code>{pid}</code>{mark}\n"
        bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "admin_promo":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        status = "✅ ACTIVE" if active_promo(FIXED_PROMO_CODE) else "❌ NOT ACTIVE"
        expires_info = ""
        if active_promo(FIXED_PROMO_CODE):
            info = promo_codes.get(FIXED_PROMO_CODE.upper(), {})
            remaining = int(float(info.get("expires", 0)) - time.time())
            mins = remaining // 60
            expires_info = f"\n⏳ Remaining: ~{mins} minutes"
        bot.send_message(call.message.chat.id,
            "🎟️ <b>PROMO & SHARING CONTROL</b>\n\n"
            f"Fixed Promo Code: <code>{FIXED_PROMO_CODE}</code>\n"
            f"Status: <b>{status}</b>{expires_info}\n\n"
            "Sirf aap is code ko Activate / Deactivate kar sakte ho.",
            parse_mode="HTML", reply_markup=admin_promo_keyboard())
        return

    if data == "admin_new_promo":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        admin_states[uid] = FIXED_PROMO_CODE.upper()
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id,
            f"🎟️ <b>Activate Promo Code</b>\n\n"
            f"Code: <code>{FIXED_PROMO_CODE}</code>\n\n"
            "Kitne time ke liye activate karna hai?",
            parse_mode="HTML", reply_markup=promo_keyboard())
        return

    if data == "admin_deactivate_promo":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        if FIXED_PROMO_CODE.upper() in promo_codes:
            del promo_codes[FIXED_PROMO_CODE.upper()]
            save_promos()
            bot.send_message(call.message.chat.id,
                f"❌ <b>Promo Deactivated</b>\n\n"
                f"Code: <code>{FIXED_PROMO_CODE}</code>\n\n"
                "Ab users is code se access nahi le sakte.",
                parse_mode="HTML", reply_markup=admin_promo_keyboard())
        else:
            bot.send_message(call.message.chat.id,
                "ℹ️ Promo already deactivated hai.",
                reply_markup=admin_promo_keyboard())
        return

    if data.startswith("promo_dur_"):
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        label = data[len("promo_dur_"):].replace("_", " ")
        seconds = promo_duration_seconds(label)
        code = admin_states.pop(uid, None)
        if not code or seconds <= 0:
            bot.answer_callback_query(call.id, "Promo activate nahi hua.", show_alert=True)
            return
        promo_codes[FIXED_PROMO_CODE.upper()] = {"expires": time.time() + seconds, "duration": label}
        save_promos()
        bot.answer_callback_query(call.id, "Promo activated!")
        bot.send_message(call.message.chat.id,
            f"✅ <b>Promo Active</b>\n\n"
            f"🎟️ Code: <code>{FIXED_PROMO_CODE}</code>\n"
            f"⏳ Validity: <b>{label}</b>\n\n"
            "Ab users is code se temporary access le sakte hain.",
            parse_mode="HTML", reply_markup=admin_promo_keyboard())
        return

    if data == "admin_share_board":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        if not share_counts:
            board = "📊 <b>SHARE LEADERBOARD</b>\n\n❌ Abhi koi share record nahi hai."
        else:
            board = "📊 <b>SHARE LEADERBOARD</b>\n\n"
            for n, (user_id, count) in enumerate(
                sorted(share_counts.items(), key=lambda x: x[1], reverse=True)[:20], 1
            ):
                board += f"{n}. <code>{user_id}</code> — <b>{count}</b> shares\n"
        bot.send_message(call.message.chat.id, board, parse_mode="HTML",
                         reply_markup=admin_promo_keyboard())
        return

    if data == "admin_list_users":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        if not all_users:
            text = "👥 <b>ALL USERS</b>\n\n❌ Abhi koi user nahi."
        else:
            text = f"👥 <b>ALL USERS</b> (Total: {len(all_users)})\n\n"
            for i, u in enumerate(sorted(all_users), 1):
                prem = " 💎" if is_premium(u) else ""
                blk = " 🚫" if u in blocked_users else ""
                text += f"{i}. <code>{u}</code>{prem}{blk}\n"
                if i >= 80:
                    text += f"\n... aur {len(all_users) - 80} users"
                    break
        bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "admin_block":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        admin_states[uid] = "awaiting_block_id"
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "╔══════════════════════════╗\n"
            "        🚫 BLOCK USER\n"
            "╚══════════════════════════╝\n\n"
            "Jis user ko block karna hai uski <b>Telegram Chat ID</b> bhejo:",
            parse_mode="HTML",
            reply_markup=back_only_keyboard()
        )
        return

    if data == "admin_unblock":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        admin_states[uid] = "awaiting_unblock_id"
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "╔══════════════════════════╗\n"
            "       ✅ UNBLOCK USER\n"
            "╚══════════════════════════╝\n\n"
            "Jis user ko unblock karna hai uski <b>Telegram Chat ID</b> bhejo:",
            parse_mode="HTML",
            reply_markup=back_only_keyboard()
        )
        return

    if data == "admin_list_blocked":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        if not blocked_users:
            text = "📜 <b>BLOCKED LIST</b>\n\n✅ Koi bhi blocked nahi hai."
        else:
            text = f"📜 <b>BLOCKED LIST</b> ({len(blocked_users)})\n\n"
            for i, b in enumerate(sorted(blocked_users), 1):
                text += f"{i}. <code>{b}</code>\n"
        bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "admin_msg_user":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        admin_states[uid] = "awaiting_msg_user_id"
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "╔══════════════════════════╗\n"
            "       ✉️ MESSAGE USER\n"
            "╚══════════════════════════╝\n\n"
            "Pehle us user ki <b>Telegram Chat ID</b> bhejo jisko message bhejna hai:",
            parse_mode="HTML",
            reply_markup=back_only_keyboard()
        )
        return

    if data == "promo_enter":
        bot.answer_callback_query(call.id)
        if active_promo(FIXED_PROMO_CODE) or is_owner(uid):
            admin_states[uid] = "awaiting_user_promo"
            bot.send_message(call.message.chat.id,
                "🎟️ <b>Enter Promo Code</b>\n\n"
                "Promo code type karke bhejo:",
                parse_mode="HTML", reply_markup=back_only_keyboard())
        else:
            bot.send_message(call.message.chat.id,
                "🎟️ <b>Promo Code</b>\n\n"
                "❌ Aaj ka promo code abhi active nahi hai.\n\n"
                "Kripya thoda wait karo.\n"
                "Jab promo active hoga tab aap yahan se use kar sakte ho.",
                parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "share":
        bot.answer_callback_query(call.id)
        share_counts[uid] = share_counts.get(uid, 0) + 1
        share_rewards[uid] = time.time() + 172800
        save_shares()
        save_share_rewards()
        bot_username = bot.get_me().username
        share_url = f"https://t.me/{bot_username}?start=share_{uid}"
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("📤 Share Bot", switch_inline_query=share_url))
        bot.send_message(call.message.chat.id,
            "📤 <b>Share & Earn</b>\n\n"
            "Share button use karne par <b>2 Days</b> reward active hua.\n"
            f"📊 Recorded shares: <b>{share_counts[uid]}</b>\n\n"
            "Note: Share reward abhi premium nahi deta (premium alag se milta hai).",
            parse_mode="HTML", reply_markup=kb)
        return

    if data == "locked_slot":
        bot.answer_callback_query(call.id, f"🔒 Yeh slot ₹{SLOT_PRICE}/25 days – Credit ya 🔑 Key lo!", show_alert=True)
        return

    if data == "today_update":
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, update_text(), parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "safety_info":
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, safety_text(), parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "features":
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        features_msg = (
            "╔══════════════════════════╗\n"
            "   👨‍💻 HOST BOT FEATURES\n"
            "╚══════════════════════════╝\n\n"
            f"🤖 <b>{BOT_NAME}</b> mein ye features hain:\n\n"
            f"1️⃣ <b>{MAX_SLOTS} Independent Slots</b>\n"
            f"   • Har slot alag bot host kar sakta hai\n"
            f"   • {MAX_SLOTS} bots ek saath chal sakte hain\n\n"
            "2️⃣ <b>Free Demo</b>\n"
            "   • New users ko 5 minutes free\n"
            "   • File upload + start pe time dikhega\n"
            "   • Time khatam → auto stop + demo message\n\n"
            f"3️⃣ <b>Credit / Premium</b>\n"
            f"   • Har slot ₹{SLOT_PRICE} • 25 days\n"
            f"   • Full 3 slots = ₹{SLOT_PRICE * 3}\n"
            "   • Contact: @Exploit_own\n\n"
            "4️⃣ <b>🔑 Premium Key</b>\n"
            "   • Admin key deta hai\n"
            "   • Key enter karke premium unlock\n\n"
            "5️⃣ <b>Promo Code</b>\n"
            f"   • Code: <code>{FIXED_PROMO_CODE}</code>\n"
            "   • Owner activate kare to temporary access\n\n"
            "6️⃣ <b>Manage Bots</b>\n"
            "   • Start / Stop / Download / Delete\n\n"
            "7️⃣ <b>File Safety</b>\n"
            "   • Files 100% safe • koi chori nahi\n\n"
            "8️⃣ <b>Bot Speed Check</b>\n"
            "   • Fast / Normal / Slow auto detect\n\n"
            "9️⃣ <b>Admin Panel</b> (owner only)\n"
            "   • Add/Remove Premium • Block • Key control\n\n"
            "⚡ Developer: Cyber Security 🌐"
        )
        bot.send_message(call.message.chat.id, features_msg, parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "bot_speed":
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        running_count = sum(1 for k in list(running.keys()) if is_running(k[0], k[1]))
        try:
            load = os.getloadavg()[0] if hasattr(os, "getloadavg") else 0.5
        except Exception:
            load = 0.5
        if load < 0.7 and running_count <= 2:
            speed, desc = "🚀 FAST", "Bot bahut tez speed pe kaam kar raha hai!"
        elif load < 1.5:
            speed, desc = "⚡ NORMAL", "Bot normal speed pe smoothly chal raha hai."
        else:
            speed, desc = "🐢 SLOW", "Server load thoda high hai – speed normal se slow."
        bot.send_message(call.message.chat.id,
            "╔══════════════════════════╗\n"
            "       ⚡ BOT SPEED\n"
            "╚══════════════════════════╝\n\n"
            f"Current Speed: <b>{speed}</b>\n\n"
            f"{desc}\n\n"
            f"📊 Running slots (all users): ~{running_count}\n"
            "Speed automatically detect hoti hai.\n\n"
            "⚡ Developer: Cyber Security 🌐",
            parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "enter_key":
        bot.answer_callback_query(call.id)
        if is_premium(uid):
            bot.send_message(call.message.chat.id, "✅ Aap already Premium ho!\nKey ki zarurat nahi.",
                             reply_markup=back_only_keyboard())
            return
        admin_states[uid] = "awaiting_premium_key"
        bot.send_message(call.message.chat.id,
            "╔══════════════════════════╗\n"
            "     🔑 ENTER PREMIUM KEY\n"
            "╚══════════════════════════╝\n\n"
            "Admin se mili hui <b>Premium Key</b> type karke bhejo:\n\n"
            "Example: host bot premium key",
            parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "admin_key_panel":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Sirf Admin!", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(types.InlineKeyboardButton("👁 View Current Key", callback_data="admin_view_key"))
        kb.add(types.InlineKeyboardButton("✏️ Change / Set Key", callback_data="admin_set_key"))
        kb.add(types.InlineKeyboardButton("🔙 Back", callback_data="admin_panel"))
        bot.send_message(call.message.chat.id,
            "╔══════════════════════════╗\n"
            "     🔑 ADMIN KEY PANEL\n"
            "╚══════════════════════════╝\n\n"
            "Yahan se aap Premium Key manage kar sakte ho.\n"
            "Sirf aap (admin) is key ko dekh / change kar sakte ho.\n"
            "Users sirf key enter karke premium le sakte hain.",
            parse_mode="HTML", reply_markup=kb)
        return

    if data == "admin_view_key":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id,
            "╔══════════════════════════╗\n"
            "     🔑 CURRENT PREMIUM KEY\n"
            "╚══════════════════════════╝\n\n"
            f"<code>{premium_key}</code>\n\n"
            "Ye key sirf aapko dikh rahi hai.\n"
            "Users ko is key se premium mil jayega.",
            parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "admin_set_key":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
            return
        admin_states[uid] = "awaiting_new_premium_key"
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id,
            "╔══════════════════════════╗\n"
            "     ✏️ SET NEW PREMIUM KEY\n"
            "╚══════════════════════════╝\n\n"
            "Nayi key type karke bhejo:\n"
            "(Example: host bot premium key)\n\n"
            f"Current key: <code>{premium_key}</code>",
            parse_mode="HTML", reply_markup=back_only_keyboard())
        return

    if data == "credit":
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        bot.send_message(call.message.chat.id,
            "╔══════════════════════════╗\n"
            "        💳 BUY CREDIT\n"
            "╚══════════════════════════╝\n\n"
            "🔥 <b>Premium / Key Benefits</b>\n"
            f"• {MAX_SLOTS} Bots ek saath (slots independent)\n"
            f"• Saare {MAX_SLOTS} Slots Unlocked 🔓\n"
            f"• 25 Days proper hosting\n"
            f"• Har slot: <b>₹{SLOT_PRICE}</b>\n"
            "• Ya 🔑 Premium Key se unlock\n\n"
            f"💰 1 Slot = ₹{SLOT_PRICE} (25 days)\n"
            f"💰 2 Slots = ₹{SLOT_PRICE * 2}\n"
            f"💰 3 Slots (Full) = ₹{SLOT_PRICE * 3}\n\n"
            "📩 Contact: <b>@Exploit_own</b>\n\n"
            f"🆔 Owner ID: <code>{ADMIN_ID}</code>\n\n"
            f"👥 Abhi <b>{len(premium_users)}</b> users ne Premium / Key le liya hai\n\n"
            "╔══════════════════════════╗\n"
            "     ⚠️ STRICT WARNING ⚠️\n"
            "╚══════════════════════════╝\n\n"
            "Credit / Key lene ke liye <b>SIRF @Exploit_own</b> ko DM karo.\n\n"
            "🤬 <b>Timepass / bakwas / bekaar message mat bhejo!</b>\n\n"
            "Agar timepass karoge to:\n"
            "• Bot se <b>PERMANENT BLOCK</b> kar diya jayega\n"
            "• Phir se unblock <b>NAHI</b> hoga free mein\n"
            "• Unblock ke liye <b>paise 💸</b> lagenge\n\n"
            "Pehle soch-samajh ke aao. Timepass ke liye mat aana! 😑",
            parse_mode="HTML",
            reply_markup=back_only_keyboard())
        return

    if data == "pricelist":
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        bot.send_message(call.message.chat.id,
            "╔══════════════════════════╗\n"
            "        📋 PRICE LIST\n"
            "╚══════════════════════════╝\n\n"
            "💎 <b>Slot / Credit Plans</b>\n"
            f"├ Slot 1: ₹{SLOT_PRICE} • 25 days\n"
            f"├ Slot 2: ₹{SLOT_PRICE} • 25 days\n"
            f"├ Slot 3: ₹{SLOT_PRICE} • 25 days\n"
            f"├ Full Pack (3 slots): ₹{SLOT_PRICE * 3}\n"
            "├ Free Demo: 5 minutes (new users)\n"
            "├ Promo: exploit jatin (jab active ho)\n"
            "└ 🔑 Premium Key: admin se lo\n\n"
            "📩 Contact: <b>@Exploit_own</b>\n\n"
            f"👥 Abhi <b>{len(premium_users)}</b> users ne Premium / Key le liya hai\n\n"
            "╔══════════════════════════╗\n"
            "     ⚠️ STRICT WARNING ⚠️\n"
            "╚══════════════════════════╝\n\n"
            "Credit / Key lene ke liye <b>SIRF @Exploit_own</b> ko DM karo.\n\n"
            "🤬 <b>Timepass / bakwas / bekaar message mat bhejo!</b>\n\n"
            "Agar timepass karoge to:\n"
            "• Bot se <b>PERMANENT BLOCK</b> kar diya jayega\n"
            "• Phir se unblock <b>NAHI</b> hoga free mein\n"
            "• Unblock ke liye <b>paise 💸</b> lagenge\n\n"
            "Pehle soch-samajh ke aao. Timepass ke liye mat aana! 😑",
            parse_mode="HTML",
            reply_markup=back_only_keyboard())
        return

    if data == "upload":
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        if is_premium(uid):
            bot.send_message(call.message.chat.id,
                f"📤 Kaunse Slot mein upload karna hai?\n\n💎 Premium: Slot 1 se {MAX_SLOTS} available (25 days)\n"
                f"Saare {MAX_SLOTS} slots independent – ek saath chala sakte ho!",
                reply_markup=slot_keyboard(uid))
        else:
            if has_used_free(uid) and get_remaining(uid, 1) <= 0:
                bot.send_message(call.message.chat.id,
                    "╔══════════════════════════╗\n"
                    "     ⚠️ FREE DEMO USED\n"
                    "╚══════════════════════════╝\n\n"
                    "Aapka free demo (5 min) khatam ho chuka hai.\n\n"
                    "Ye sirf demo tha.\n"
                    "Credit / 🔑 Key lo → @Exploit_own\n"
                    f"Ya promo: <code>{FIXED_PROMO_CODE}</code>",
                    parse_mode="HTML",
                    reply_markup=back_only_keyboard())
                return
            bot.send_message(call.message.chat.id,
                "📤 Free User: Sirf <b>Slot 1</b> available (5 min demo)\n"
                f"Baaki slots ₹{SLOT_PRICE}/25 days 🔒\n\n"
                "Slot select karo:",
                parse_mode="HTML",
                reply_markup=slot_keyboard(uid))
        return

    if data.startswith("upload_slot_"):
        slot = int(data.split("_")[-1])
        if not is_premium(uid) and slot > 1:
            bot.answer_callback_query(call.id, f"🔒 Slot premium – ₹{SLOT_PRICE}/25 days – Credit/Key lo!", show_alert=True)
            return
        if not is_premium(uid) and has_used_free(uid) and get_remaining(uid, 1) <= 0:
            bot.answer_callback_query(call.id, "Free demo already used! Credit / Key / Promo lo.", show_alert=True)
            return
        pending_upload[uid] = slot
        bot.answer_callback_query(call.id)
        bot.edit_message_text(
            f"✅ Slot {slot} select ho gaya.\n\nAb apna .py file bhejo.",
            call.message.chat.id, call.message.message_id,
            reply_markup=back_only_keyboard())
        return

    if data == "cancel_upload":
        pending_upload.pop(uid, None)
        bot.answer_callback_query(call.id)
        bot.edit_message_text("❌ Upload cancel ho gaya.", call.message.chat.id, call.message.message_id,
                              reply_markup=back_only_keyboard())
        return

    if data == "manage":
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        text = (
            "╔══════════════════════════╗\n"
            "     🤖 MANAGE YOUR BOTS\n"
            "╚══════════════════════════╝\n\n"
        )
        if is_premium(uid):
            text += f"💎 Premium • All {MAX_SLOTS} Slots Unlocked 🔓 (25 days)\n"
            text += f"✅ {MAX_SLOTS} bots ek saath chal sakte hain\n\n"
        else:
            text += "🆓 Free • Sirf Slot 1 active (5 min demo)\n\n"
        for i in range(1, MAX_SLOTS + 1):
            path = get_file_path(uid, i)
            exists = os.path.exists(path)
            run = is_running(uid, i)
            meta = get_meta(uid, i)
            if is_premium(uid) or i == 1:
                rem = ""
                if not is_premium(uid) and run:
                    mins = get_remaining(uid, i) // 60
                    rem = f" | ⏰ {mins} min left"
                size_str = format_size(meta.get("size")) if exists and meta else ""
                name_str = meta.get("name", "") if exists and meta else ""
                extra = f" | 📦 {size_str}" if size_str else ""
                if name_str:
                    extra += f"\n   📄 <code>{name_str}</code>"
                text += f"Slot {i}: {'🟢 Running' if run else '🔴 Stopped'} | File: {'✅' if exists else '❌'}{rem}{extra}\n"
            else:
                text += f"Slot {i}: 🔒 Locked\n"
        bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=manage_keyboard(uid))
        return

    if data.startswith("start_"):
        slot = int(data.split("_")[1])
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)

        if not is_premium(uid) and slot > 1:
            bot.send_message(call.message.chat.id, f"🔒 Slot = ₹{SLOT_PRICE}/25 days. Credit / 🔑 Key lo → @Exploit_own",
                             parse_mode="HTML", reply_markup=back_only_keyboard())
            return

        if not is_premium(uid) and has_used_free(uid) and get_remaining(uid, slot) <= 0:
            bot.send_message(call.message.chat.id,
                "╔══════════════════════════╗\n"
                "     ⚠️ FREE DEMO USED\n"
                "╚══════════════════════════╝\n\n"
                "Aapka free demo already khatam ho chuka hai.\n\n"
                "Ye sirf demo tha. Proper ke liye:\n"
                "Credit / 🔑 Key lo → @Exploit_own\n"
                f"Ya promo: <code>{FIXED_PROMO_CODE}</code>",
                parse_mode="HTML",
                reply_markup=back_only_keyboard())
            return

        path = get_file_path(uid, slot)
        if not os.path.exists(path):
            bot.send_message(call.message.chat.id,
                f"❌ Slot {slot} mein koi file nahi hai.\nPehle upload karo.",
                reply_markup=back_only_keyboard())
            return

        if is_running(uid, slot):
            bot.send_message(call.message.chat.id,
                f"ℹ️ Slot {slot} already running hai!",
                reply_markup=back_only_keyboard())
            return

        try:
            # Start process – no immediate "START FAILED" check (process ko time do)
            err_log = os.path.join(BOTS_DIR, f"{uid}_slot{slot}.err")
            err_file = open(err_log, "w")
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            proc = subprocess.Popen(
                [sys.executable, "-u", path],
                stdout=subprocess.DEVNULL,
                stderr=err_file,
                cwd=os.path.dirname(path) or ".",
                start_new_session=True,
                env=env
            )
            running[(uid, slot)] = proc
            start_times[(uid, slot)] = time.time()
            try:
                err_file.close()
            except:
                pass

            # Free users – set demo timer
            if not is_premium(uid):
                remaining = get_remaining(uid, slot)
                if remaining <= 0:
                    remaining = FREE_TRIAL_SECONDS
                    end_times[(uid, slot)] = time.time() + remaining
                    save_end_times()

                if (uid, slot) in timers:
                    try:
                        timers[(uid, slot)].cancel()
                    except:
                        pass

                t = threading.Timer(remaining, auto_stop, args=(uid, slot))
                t.start()
                timers[(uid, slot)] = t

                mins = remaining // 60
                secs = remaining % 60
                bot.send_message(call.message.chat.id,
                    f"▶️ <b>Slot {slot} Started!</b>\n\n"
                    f"🟢 Bot start ho gaya • chal raha hai\n"
                    f"⏰ Free Demo: <b>{mins}m {secs}s</b> remaining\n"
                    f"• Time abhi se chal raha hai\n"
                    f"• Time khatam hone pe auto stop\n"
                    f"• Ye sirf demo hai\n\n"
                    f"💳 Proper chalana hai to Credit / 🔑 Key lo → @Exploit_own\n"
                    f"🎟️ Ya promo: <code>{FIXED_PROMO_CODE}</code>",
                    parse_mode="HTML",
                    reply_markup=back_only_keyboard())
            else:
                bot.send_message(call.message.chat.id,
                    f"▶️ <b>Slot {slot} Started!</b>\n\n"
                    f"🟢 Bot start ho gaya • chal raha hai\n"
                    f"♾️ Premium • 25 Days Hosting\n"
                    f"📁 File: <code>{os.path.basename(path)}</code>\n\n"
                    f"✅ Aap baaki {MAX_SLOTS - 1} slots bhi ek saath chala sakte ho!",
                    parse_mode="HTML",
                    reply_markup=back_only_keyboard())

            # Bonus: try confirmation from user's own bot
            token = extract_bot_token(path)
            if token:
                try:
                    user_bot = telebot.TeleBot(token)
                    user_bot.send_message(
                        uid,
                        f"✅ <b>Bot Successfully Started!</b>\n\n"
                        f"📍 Slot: <b>{slot}</b>\n"
                        f"🤖 Hosted by: {BOT_NAME}\n\n"
                        f"Aapka bot ab live hai aur chal raha hai.\n"
                        f"Status check karke confirm kar sakte ho.",
                        parse_mode="HTML"
                    )
                except Exception:
                    pass

        except Exception as e:
            try:
                if (uid, slot) in running:
                    del running[(uid, slot)]
            except:
                pass
            bot.send_message(call.message.chat.id,
                f"▶️ Slot {slot} start try kiya.\n"
                f"Agar status mein stopped dikhe to file check karke dubara Start dabao.\n"
                f"Detail: {e}",
                reply_markup=back_only_keyboard())
        return

    if data.startswith("stop_"):
        slot = int(data.split("_")[1])
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        if not is_premium(uid) and slot > 1:
            bot.send_message(call.message.chat.id, "🔒 Premium only",
                             parse_mode="HTML", reply_markup=back_only_keyboard())
            return
        if is_running(uid, slot):
            if not is_premium(uid) and (uid, slot) in end_times:
                save_end_times()
            stop_bot(uid, slot)
            bot.send_message(call.message.chat.id, f"⏹️ Slot {slot} Stopped!",
                             reply_markup=back_only_keyboard())
        else:
            bot.send_message(call.message.chat.id, f"ℹ️ Slot {slot} already stopped.",
                             reply_markup=back_only_keyboard())
        return

    if data.startswith("download_"):
        slot = int(data.split("_")[1])
        bot.answer_callback_query(call.id)
        if not is_premium(uid) and slot > 1:
            bot.send_message(call.message.chat.id, "🔒 Premium only",
                             parse_mode="HTML", reply_markup=back_only_keyboard())
            return
        path = get_file_path(uid, slot)
        if not os.path.exists(path):
            bot.send_message(call.message.chat.id,
                f"❌ Slot {slot} mein koi file nahi hai.",
                reply_markup=back_only_keyboard())
            return
        meta = get_meta(uid, slot)
        fname = meta.get("name") or f"slot{slot}_bot.py"
        size_str = format_size(meta.get("size")) if meta else format_size(os.path.getsize(path))
        try:
            with open(path, "rb") as f:
                bot.send_document(
                    call.message.chat.id,
                    f,
                    visible_file_name=fname,
                    caption=(
                        "╔══════════════════════════╗\n"
                        "     📥 FILE DOWNLOAD\n"
                        "╚══════════════════════════╝\n\n"
                        f"📁 Slot: <b>{slot}</b>\n"
                        f"📄 File: <code>{fname}</code>\n"
                        f"📦 Size: <b>{size_str}</b>\n\n"
                        "File aapke Telegram Downloads mein save ho jayegi."
                    ),
                    parse_mode="HTML"
                )
        except Exception as e:
            bot.send_message(call.message.chat.id, f"❌ Download error: {e}",
                             reply_markup=back_only_keyboard())
        return

    if data.startswith("delete_"):
        slot = int(data.split("_")[1])
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        if not is_premium(uid) and slot > 1:
            bot.send_message(call.message.chat.id, "🔒 Premium only",
                             parse_mode="HTML", reply_markup=back_only_keyboard())
            return
        stop_bot(uid, slot)
        if (uid, slot) in end_times:
            del end_times[(uid, slot)]
            save_end_times()
        path = get_file_path(uid, slot)
        clear_meta(uid, slot)
        # Also remove error log if any
        err_log = os.path.join(BOTS_DIR, f"{uid}_slot{slot}.err")
        try:
            if os.path.exists(err_log):
                os.remove(err_log)
        except:
            pass
        if os.path.exists(path):
            os.remove(path)
            bot.send_message(call.message.chat.id, f"🗑️ Slot {slot} file deleted!",
                             reply_markup=back_only_keyboard())
        else:
            bot.send_message(call.message.chat.id, f"ℹ️ Slot {slot} mein koi file nahi thi.",
                             reply_markup=back_only_keyboard())
        return

    if data == "status":
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        text = (
            "╔══════════════════════════╗\n"
            f"     📊 {BOT_NAME}\n"
            "╚══════════════════════════╝\n\n"
        )
        for i in range(1, MAX_SLOTS + 1):
            path = get_file_path(uid, i)
            exists = os.path.exists(path)
            run = is_running(uid, i)
            meta = get_meta(uid, i)
            if is_premium(uid) or i == 1:
                extra = ""
                if not is_premium(uid):
                    rem = get_remaining(uid, i)
                    if rem > 0:
                        mins = rem // 60
                        extra = f" | ⏰ {mins} min left"
                    elif has_used_free(uid):
                        extra = " | ⚠️ Demo Used"
                if exists and meta:
                    extra += f" | 📦 {format_size(meta.get('size'))}"
                text += f"Slot {i}: {'🟢 Running' if run else '🔴 Stopped'} | File: {'✅' if exists else '❌'}{extra}\n"
            else:
                text += f"Slot {i}: 🔒 Locked\n"
        text += f"\n👥 <b>{len(premium_users)}</b> users ne Premium / Key le liya hai"
        bot.send_message(call.message.chat.id, text, parse_mode="HTML",
                         reply_markup=back_only_keyboard())
        return

    if data == "profile":
        bot.answer_callback_query(call.id)
        show_loading(call.message.chat.id)
        status = "💎 Premium" if is_premium(uid) else "🆓 Free"
        text = (
            "╔══════════════════════════╗\n"
            "        👤 MY PROFILE\n"
            "╚══════════════════════════╝\n\n"
            f"🆔 User ID: <code>{uid}</code>\n"
            f"📌 Status: <b>{status}</b>\n\n"
        )
        if is_premium(uid):
            text += f"✅ {MAX_SLOTS} Slots Unlocked 🔓\n♾️ 25 Days Hosting\n✅ {MAX_SLOTS} bots ek saath chal sakte hain"
        else:
            used = "Haan" if has_used_free(uid) else "Nahi"
            rem = get_remaining(uid, 1)
            mins = rem // 60 if rem > 0 else 0
            text += f"🆓 Free Trial Used: <b>{used}</b>\n"
            if rem > 0:
                text += f"⏰ Remaining: <b>{mins} minutes</b>"
            else:
                text += "⏰ Free trial khatam (5 min baad auto start)"
        text += f"\n\n👥 <b>{len(premium_users)}</b> users ne Premium / Key le liya hai"
        bot.send_message(call.message.chat.id, text, parse_mode="HTML",
                         reply_markup=back_only_keyboard())
        return

    if data == "back_main":
        admin_states.pop(uid, None)
        bot.answer_callback_query(call.id)

        if is_premium(uid):
            welcome_header = (
                "╔══════════════════════════════╗\n"
                "   💎 PREMIUM USER WELCOME 💎\n"
                "╚══════════════════════════════╝\n\n"
                "✨ <b>Welcome premium user!</b>\n"
                f"♾️ <b>{MAX_SLOTS} slots • 25 days</b> • be-fikr use karo.\n\n"
            )
        else:
            welcome_header = ""

        text = (
            f"{welcome_header}"
            "╔══════════════════════════╗\n"
            f"      🌐 {BOT_NAME}\n"
            "╚══════════════════════════╝\n\n"
            "🤖 <b>Bot Hosting Panel</b>\n"
            "⚡ Developer: Cyber Security\n\n"
            "📦 Apne bots yahan se manage karo.\n\n"
            "🆓 <b>Free</b> → 1 Slot • 5 Minutes (demo)\n"
            f"💎 <b>Premium / Key</b> → {MAX_SLOTS} Slots • 25 Days\n"
            f"💰 Har slot: <b>₹{SLOT_PRICE}</b>\n\n"
            f"👥 <b>{len(premium_users)}</b> users ne Premium / Key le liya hai\n\n"
            "📢 <b>Aaj ka Update:</b> Slots start/stop + process kill fix ho gaye. Be-fikr use karo!"
        )
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id,
                                  parse_mode="HTML", reply_markup=main_keyboard(uid))
        except:
            bot.send_message(call.message.chat.id, text, parse_mode="HTML",
                             reply_markup=main_keyboard(uid))
        return


@bot.message_handler(content_types=["text"])
def handle_text_messages(message):
    global premium_key
    uid = message.from_user.id
    text = message.text.strip()
    track_user(uid)

    if is_blocked(uid):
        return bot.reply_to(message, "🚫 Aapko is bot se block kar diya gaya hai.")

    # Handle Admin Panel Input States
    if is_owner(uid) and uid in admin_states:
        state = admin_states.get(uid)

        if state == "awaiting_add_prem_id":
            if not text.isdigit():
                return bot.reply_to(
                    message,
                    "❌ <b>Invalid ID!</b> Kripya sahi Telegram Chat ID (numeric digits) bhejo.",
                    parse_mode="HTML",
                    reply_markup=back_only_keyboard()
                )
            target_id = int(text)
            premium_users.add(target_id)
            save_premium()
            track_user(target_id)
            bot.reply_to(
                message,
                f"✅ User <code>{target_id}</code> ko Premium Membership de diya gaya!",
                parse_mode="HTML",
                reply_markup=back_only_keyboard()
            )
            try:
                bot.send_message(target_id,
                    "🎉 <b>Congratulations!</b>\n\n"
                    "Aapko <b>Premium / Key</b> mil gaya hai!\n"
                    f"Ab {MAX_SLOTS} Slots + 25 Days available hai.\n\n"
                    "/start daba ke check karo.",
                    parse_mode="HTML")
            except:
                pass
            admin_states.pop(uid, None)
            return

        if state == "awaiting_rem_id":
            if not text.isdigit():
                return bot.reply_to(
                    message,
                    "❌ <b>Invalid ID!</b> Kripya sahi Telegram Chat ID (numeric digits) bhejo.",
                    parse_mode="HTML",
                    reply_markup=back_only_keyboard()
                )
            target_id = int(text)
            if target_id == ADMIN_ID:
                bot.reply_to(message, "❌ Owner ka premium nahi hata sakte.", reply_markup=back_only_keyboard())
                admin_states.pop(uid, None)
                return
            if target_id in premium_users:
                premium_users.discard(target_id)
                save_premium()
                bot.reply_to(
                    message,
                    f"✅ User <code>{target_id}</code> ka Premium Membership hata diya gaya hai!",
                    parse_mode="HTML",
                    reply_markup=back_only_keyboard()
                )
                try:
                    bot.send_message(target_id, "ℹ️ Aapka Premium Membership hata diya gaya hai.")
                except:
                    pass
            else:
                bot.reply_to(
                    message,
                    f"ℹ️ User <code>{target_id}</code> premium list me nahi tha.",
                    parse_mode="HTML",
                    reply_markup=back_only_keyboard()
                )
            admin_states.pop(uid, None)
            return

        if state == "awaiting_block_id":
            if not text.isdigit():
                return bot.reply_to(message, "❌ Invalid ID! Numeric Chat ID bhejo.", reply_markup=back_only_keyboard())
            target_id = int(text)
            if target_id == ADMIN_ID:
                bot.reply_to(message, "❌ Khud ko block nahi kar sakte.", reply_markup=back_only_keyboard())
                admin_states.pop(uid, None)
                return
            blocked_users.add(target_id)
            save_blocked()
            # Also stop any running bots of this user
            for s in range(1, MAX_SLOTS + 1):
                stop_bot(target_id, s)
            bot.reply_to(message,
                f"🚫 User <code>{target_id}</code> ko block kar diya gaya!\n"
                f"Uske saare bots stop kar diye gaye.",
                parse_mode="HTML", reply_markup=back_only_keyboard())
            try:
                bot.send_message(target_id, "🚫 Aapko is bot se block kar diya gaya hai.")
            except:
                pass
            admin_states.pop(uid, None)
            return

        if state == "awaiting_unblock_id":
            if not text.isdigit():
                return bot.reply_to(message, "❌ Invalid ID! Numeric Chat ID bhejo.", reply_markup=back_only_keyboard())
            target_id = int(text)
            if target_id in blocked_users:
                blocked_users.discard(target_id)
                save_blocked()
                bot.reply_to(message,
                    f"✅ User <code>{target_id}</code> ko unblock kar diya gaya!",
                    parse_mode="HTML", reply_markup=back_only_keyboard())
                try:
                    bot.send_message(target_id, "✅ Aapko unblock kar diya gaya hai. Ab bot use kar sakte ho.")
                except:
                    pass
            else:
                bot.reply_to(message,
                    f"ℹ️ User <code>{target_id}</code> blocked list mein nahi tha.",
                    parse_mode="HTML", reply_markup=back_only_keyboard())
            admin_states.pop(uid, None)
            return

        if state == "awaiting_msg_user_id":
            if not text.isdigit():
                return bot.reply_to(message, "❌ Invalid ID! Numeric Chat ID bhejo.", reply_markup=back_only_keyboard())
            target_id = int(text)
            admin_states[uid] = f"awaiting_msg_text_{target_id}"
            bot.reply_to(message,
                f"✅ User ID: <code>{target_id}</code>\n\n"
                "Ab message type karke bhejo jo is user ko dena hai:",
                parse_mode="HTML", reply_markup=back_only_keyboard())
            return

        if state and state.startswith("awaiting_msg_text_"):
            target_id = int(state.split("_")[-1])
            try:
                bot.send_message(target_id,
                    f"📩 <b>Message from Admin:</b>\n\n{text}",
                    parse_mode="HTML")
                bot.reply_to(message,
                    f"✅ Message user <code>{target_id}</code> ko bhej diya gaya!",
                    parse_mode="HTML", reply_markup=back_only_keyboard())
            except Exception as e:
                bot.reply_to(message, f"❌ Message nahi gaya: {e}", reply_markup=back_only_keyboard())
            admin_states.pop(uid, None)
            return

    # Handle Premium Key entry (users)
    if uid in admin_states and admin_states.get(uid) == "awaiting_premium_key":
        admin_states.pop(uid, None)
        entered = text.strip()
        if entered.lower() == premium_key.lower():
            premium_users.add(uid)
            save_premium()
            free_used.discard(uid)
            save_free_used()
            bot.reply_to(message,
                "╔══════════════════════════╗\n"
                "     ✅ KEY ACCEPTED!\n"
                "╚══════════════════════════╝\n\n"
                "🎉 <b>Premium unlock ho gaya!</b>\n\n"
                f"✅ {MAX_SLOTS} Slots unlocked\n"
                "♾️ 25 Days hosting\n\n"
                "/start daba ke check karo.",
                parse_mode="HTML",
                reply_markup=back_only_keyboard())
            try:
                bot.send_message(ADMIN_ID,
                    f"🔑 User <code>{uid}</code> ne Premium Key use kiya.",
                    parse_mode="HTML")
            except:
                pass
        else:
            bot.reply_to(message,
                "❌ <b>Galat Key!</b>\n\n"
                "Sahi Premium Key admin se lo.\n"
                "Contact: @Exploit_own",
                parse_mode="HTML",
                reply_markup=back_only_keyboard())
        return

    # Admin sets new premium key
    if is_owner(uid) and uid in admin_states and admin_states.get(uid) == "awaiting_new_premium_key":
        admin_states.pop(uid, None)
        new_key = text.strip()
        if len(new_key) < 4:
            bot.reply_to(message, "❌ Key bahut chhoti hai. Minimum 4 characters.",
                         reply_markup=back_only_keyboard())
            return
        premium_key = new_key
        save_premium_key()
        bot.reply_to(message,
            "╔══════════════════════════╗\n"
            "     ✅ KEY UPDATED\n"
            "╚══════════════════════════╝\n\n"
            f"Nayi Premium Key set ho gayi:\n"
            f"<code>{premium_key}</code>\n\n"
            "Ab users isi key se premium le sakte hain.",
            parse_mode="HTML",
            reply_markup=back_only_keyboard())
        return

    # Handle promo code entry (for both owner and users)
    if uid in admin_states and admin_states.get(uid) == "awaiting_user_promo":
        admin_states.pop(uid, None)
        entered = text.lower().strip()

        if entered != FIXED_PROMO_CODE.lower():
            bot.reply_to(message,
                "❌ Galat promo code!\n\n"
                f"Sirf ye code valid hai: <code>{FIXED_PROMO_CODE}</code>",
                parse_mode="HTML",
                reply_markup=back_only_keyboard())
            return

        if not active_promo(FIXED_PROMO_CODE):
            bot.reply_to(message,
                "❌ Ye promo code abhi active nahi hai.\n\n"
                "Owner ne isko abhi activate nahi kiya hai.\n"
                "Thoda wait karo.",
                parse_mode="HTML",
                reply_markup=back_only_keyboard())
            return

        info = promo_codes.get(FIXED_PROMO_CODE.upper(), {})
        duration_label = info.get("duration", "1 hour")
        seconds = promo_duration_seconds(duration_label)
        if seconds <= 0:
            seconds = 3600

        free_used.discard(uid)
        save_free_used()

        end_times[(uid, 1)] = time.time() + seconds
        save_end_times()

        bot.reply_to(message,
            f"✅ <b>Promo Applied!</b>\n\n"
            f"🎟️ Code: <code>{FIXED_PROMO_CODE}</code>\n"
            f"⏳ Time: <b>{duration_label}</b>\n\n"
            "Ab aap Slot 1 use kar sakte ho.\n"
            "Manage Bots se Start karo.",
            parse_mode="HTML",
            reply_markup=back_only_keyboard())
        return


@bot.message_handler(content_types=["document"])
def handle_document(message):
    uid = message.from_user.id
    track_user(uid)

    if is_blocked(uid):
        return bot.reply_to(message, "🚫 Aap blocked ho.")

    if uid not in pending_upload:
        return
    slot = pending_upload.pop(uid)
    doc = message.document
    if not doc.file_name or not doc.file_name.lower().endswith(".py"):
        bot.reply_to(message, "❌ Sirf .py file upload karo!",
                     reply_markup=back_only_keyboard())
        return
    if not is_premium(uid) and slot > 1:
        bot.reply_to(message, f"🔒 Slot = ₹{SLOT_PRICE}/25 days – Credit / Key lo!",
                     reply_markup=back_only_keyboard())
        return
    if not is_premium(uid) and has_used_free(uid) and get_remaining(uid, 1) <= 0:
        bot.reply_to(message, f"⚠️ Free demo already used!\nCredit / 🔑 Key lo → @Exploit_own\nYa promo: {FIXED_PROMO_CODE}",
                     reply_markup=back_only_keyboard())
        return
    try:
        file_info = bot.get_file(doc.file_id)
        downloaded = bot.download_file(file_info.file_path)
        path = get_file_path(uid, slot)
        with open(path, "wb") as f:
            f.write(downloaded)

        # Save file size (same as mobile download folder shows) + name
        size = getattr(doc, "file_size", None) or len(downloaded)
        set_meta(uid, slot, doc.file_name, size)

        trial_note = ""
        if not is_premium(uid):
            trial_note = (
                f"\n⏰ Free Demo: <b>5 minutes</b>\n"
                f"Manage Bots se Start karo – start pe time + chal raha hai dikhega.\n"
                f"Time khatam → auto stop + demo message."
            )
        else:
            trial_note = f"\n♾️ Premium • 25 days • Manage Bots se Start karo."

        bot.reply_to(message,
            "╔══════════════════════════╗\n"
            "      ✅ FILE UPLOADED\n"
            "╚══════════════════════════╝\n\n"
            f"📁 Slot: <b>{slot}</b>\n"
            f"📄 File: <code>{doc.file_name}</code>\n"
            f"📦 Size: <b>{format_size(size)}</b>\n"
            f"{trial_note}",
            parse_mode="HTML",
            reply_markup=back_only_keyboard())
    except Exception as e:
        bot.reply_to(message, f"❌ Upload error: {e}",
                     reply_markup=back_only_keyboard())


if __name__ == "__main__":
    print(f"{BOT_NAME} starting...")
    print(f"✅ Premium/Key system – ₹{SLOT_PRICE}/slot • 25 days")
    print(f"✅ Promo: '{FIXED_PROMO_CODE}' (Activate + Deactivate)")
    print(f"✅ Free demo: {FREE_TRIAL_SECONDS // 60} min for new users")
    print(f"✅ {MAX_SLOTS} independent slots only")
    print(f"✅ 🔑 Premium Key system (admin only view/set)")
    print(f"✅ Features + Bot Speed buttons")
    print(f"✅ User tracking + Block/Unblock/Message for admin")
    print(f"✅ STRICT WARNING on Credit / Price List")
    while True:
        try:
            bot.infinity_polling(timeout=60, long_polling_timeout=60)
        except Exception as e:
            print(f"Polling error: {e}")
            time.sleep(5)
