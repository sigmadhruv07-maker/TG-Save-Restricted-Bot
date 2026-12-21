import asyncio
asyncio.set_event_loop(asyncio.new_event_loop())
from integrity import verify_integrity
verify_integrity()

import cantarella.session  # Register /login and /logout handlers
from pathlib import Path
import re
import html
import asyncio
asyncio.set_event_loop(asyncio.new_event_loop())
import datetime
import sys
import os
import shutil
from datetime import timezone, timedelta
from pyrogram import Client, filters, enums, StopPropagation, __version__ as pyrogram_version
from pyrogram.types import Message, BotCommand, InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import FloodWait, RPCError
from config import API_ID, API_HASH, BOT_TOKEN, LOG_CHANNEL, ADMINS
from database.db import db
from logger import LOGGER

# Keep-alive server (Render / Heroku)
try:
    from keep_alive import keep_alive
    import keep_alive as keep_alive_module
except ImportError:
    keep_alive = None
    keep_alive_module = None

logger = LOGGER(__name__)
IST = timezone(timedelta(hours=5, minutes=30))

# Small cache for your ~200 users to prevent DB lag
USER_CACHE = set()

LOGO = r"""
  ██████╗  ██╗  ██╗  █████╗  ███╗   ██╗ ██████╗   █████╗  ██╗
  ██╔══██╗ ██║  ██║ ██╔══██╗ ████╗  ██║ ██╔══██╗ ██╔══██╗ ██║
  ██║  ██║ ███████║ ███████║ ██╔██╗ ██║ ██████╔╝ ███████║ ██║
  ██║  ██║ ██╔══██║ ██╔══██║ ██║╚██╗██║ ██╔═══╝  ██╔══██║ ██║
  ██████╔╝ ██║  ██║ ██║  ██║ ██║ ╚████║ ██║      ██║  ██║ ███████
    𝙱𝙾𝚃 𝚆𝙾𝚁𝙺𝙸𝙽𝙶 𝙿𝚁𝙾𝙿𝙴𝚁𝙻𝚈....
"""


async def ad_gate_status():
    """Short human-readable status of the ad/verification gate (for the startup log)."""
    try:
        from config import IS_VERIFY, SHORTLINK_API, SHORTLINK_URL, PUBLIC_URL
        if not IS_VERIFY:
            return "off (IS_VERIFY=False)"
        if not SHORTLINK_API:
            return "❌ SHORTLINK_API NOT SET - free users will be blocked"
        if not PUBLIC_URL:
            return "❌ PUBLIC_URL not set - anti-bypass gateway disabled"
        from cantarella.verify import shorten_url
        test = await shorten_url("https://t.me/DPRxMODzOWNER")
        if test:
            return f"✅ working ({SHORTLINK_URL})"
        return "❌ shortener returned no link - run /shorttest"
    except Exception as e:
        return f"❌ check failed: {e}"


class Bot(Client):
    def __init__(self):
        super().__init__(
            name="cantarella_Login_Bot",
            api_id=API_ID,
            api_hash=API_HASH,
            bot_token=BOT_TOKEN,
            plugins=dict(root="cantarella"),
            workers=32,
            sleep_threshold=15,
            max_concurrent_transmissions=15,
            ipv6=False,
            in_memory=False,
        )
        self._keep_alive_started = False
        self._disk_monitor_task = None

    async def start(self):
        print(LOGO)

        # 1. Start keep-alive BEFORE attempting Telegram login
        if keep_alive and not self._keep_alive_started:
            try:
                loop = asyncio.get_running_loop()
                try:
                    keep_alive(loop)
                except TypeError:
                    keep_alive()
                self._keep_alive_started = True
                logger.info("Keep-alive server started.")
            except Exception as e:
                logger.warning(f"Keep-alive failed: {e}")

        # 2. FIX FOR FLOOD WAIT: Resilient Login Loop
        while True:
            try:
                await super().start()
                break # Success!
            except FloodWait as e:
                wait_time = int(e.value) + 10
                logger.warning(f"FLOOD_WAIT detected during login. Sleeping for {wait_time}s...")
                await asyncio.sleep(wait_time)
            except Exception as e:
                logger.error(f"Critical Startup Error: {e}")
                await asyncio.sleep(15)

        me = await self.get_me()

        # Hand the bot username to the anti-bypass gateway (keep_alive.py)
        if keep_alive_module is not None:
            try:
                keep_alive_module.BOT_USERNAME = me.username
                logger.info(f"Gateway bot username set: {me.username}")
            except Exception as e:
                logger.warning(f"Could not set gateway bot username: {e}")

        # 3. DB Stats
        try:
            user_count = await db.total_users_count()
            logger.info(f"MongoDB Connected: {user_count} users found.")
        except Exception as e:
            logger.error(f"DB stats failed: {e}")
            user_count = "Unknown"

        # 4. Ad-gate / shortener diagnostic
        gate_status = await ad_gate_status()
        logger.info(f"Ad gate: {gate_status}")

        # 5. Startup notification
        now = datetime.datetime.now(IST)
        startup_text = (
            f"<b><i>🤖 Bot Successfully Started ♻️</i></b>\n\n"
            f"<b>Bot:</b> @{me.username}\n"
            f"<b>Users:</b> <code>{user_count} / 200</code>\n"
            f"<b>Time:</b> <code>{now.strftime('%I:%M %p')} IST</code>\n"
            f"<b>Ad-gate:</b> {gate_status}\n"
            f"<b>Admins:</b> <code>{len(ADMINS)}</code> configured\n\n"
            f"<b>Developer by @DPRxMODzOWNER</b>"
        )

        try:
            await self.send_message(LOG_CHANNEL, startup_text)
            logger.info("Startup log sent.")
        except Exception as e:
            logger.error(f"Failed to send startup log: {e}")

        await self.set_bot_commands_list()
        self._disk_monitor_task = asyncio.create_task(self._disk_space_monitor())
        logger.info('Disk space monitor started (80/90/95%).')


    async def _disk_space_monitor(self):
        """Neon-style disk alerts with 80/90/95 thresholds."""
        last_level = 0
        targets = list(dict.fromkeys(
            [int(x) for x in ADMINS] + ([int(LOG_CHANNEL)] if LOG_CHANNEL else [])
        ))

        def make_bar(percent):
            filled = max(0, min(10, percent // 10))
            return "▰" * filled + "▱" * (10 - filled)

        while True:
            try:
                usage = shutil.disk_usage("/")
                percent = int(usage.used * 100 / usage.total)
                free_mb = usage.free // (1024 * 1024)
                used_gb = usage.used / (1024 ** 3)
                total_gb = usage.total / (1024 ** 3)
                free_gb = usage.free / (1024 ** 3)

                level = (
                    95 if percent >= 95 else
                    90 if percent >= 90 else
                    80 if percent >= 80 else 0
                )

                if level > last_level:
                    label, color = {
                        80: ("WARNING", "🟠"),
                        90: ("URGENT WARNING", "🔥"),
                        95: ("CRITICAL ALERT", "🚨")
                    }[level]

                    message = (
                        f"<b>{color} SYSTEM // DISK MONITOR</b>\n"
                        f"<code>━━━━━━━━━━━━━━━━━━━━</code>\n\n"
                        f"<b>STATUS:</b> {label}\n"
                        f"<b>DISK USAGE:</b> <code>{percent}%</code>\n"
                        f"<code>{make_bar(percent)}</code>\n\n"
                        f"💾 <b>USED:</b> <code>{used_gb:.2f} GB</code>\n"
                        f"🟢 <b>FREE:</b> <code>{free_gb:.2f} GB ({free_mb} MB)</code>\n"
                        f"📦 <b>TOTAL:</b> <code>{total_gb:.2f} GB</code>\n"
                        f"⚠️ <b>THRESHOLD:</b> <code>{level}%</code>\n\n"
                        f"<code>HOST: AWS EC2 | ROOT: /</code>\n"
                        f"<code>━━━━━━━━━━━━━━━━━━━━</code>\n"
                        f"<i>Action required: Check server disk capacity.</i>"
                    )

                    for chat_id in targets:
                        try:
                            await self.send_message(chat_id, message)
                        except Exception as e:
                            logger.error(f"Disk alert failed for {chat_id}: {e}")

                    logger.warning(f"Disk alert: {percent}% used")
                    last_level = level

                elif level == 0 and last_level > 0:
                    message = (
                        "🟢 <b>SYSTEM // DISK RECOVERED</b>\n"
                        "<code>━━━━━━━━━━━━━━━━━━━━</code>\n\n"
                        f"✅ <b>STATUS:</b> HEALTHY\n"
                        f"<b>DISK USAGE:</b> <code>{percent}%</code>\n"
                        f"<code>{make_bar(percent)}</code>\n\n"
                        f"💾 <b>USED:</b> <code>{used_gb:.2f} GB</code>\n"
                        f"🟢 <b>FREE:</b> <code>{free_gb:.2f} GB</code>\n"
                        f"📦 <b>TOTAL:</b> <code>{total_gb:.2f} GB</code>\n\n"
                        "<i>Disk usage is now below 80%.</i>"
                    )

                    for chat_id in targets:
                        try:
                            await self.send_message(chat_id, message)
                        except Exception as e:
                            logger.error(f"Disk recovery alert failed for {chat_id}: {e}")

                    logger.info("Disk recovery notification sent.")
                    last_level = 0

            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error(f"Disk monitor error: {e}")

            await asyncio.sleep(60)

    async def stop(self, *args):
        if self._disk_monitor_task and not self._disk_monitor_task.done():
            self._disk_monitor_task.cancel()
            try:
                await self._disk_monitor_task
            except asyncio.CancelledError:
                pass
        try:
            await self.send_message(LOG_CHANNEL, "<b><i>❌ Bot is going Offline</i></b>")
        except:
            pass
        await asyncio.shield(super().stop())
        logger.info("Bot stopped cleanly")

    async def set_bot_commands_list(self):
        from pyrogram.types import BotCommand
        cmds = [
            BotCommand("start", "Home & main menu"),
            BotCommand("refer", "Refer & earn 1hr free premium"),
            BotCommand("redeem", "Redeem promo code"),
            BotCommand("myplan", "Check your plan & quota"),
            BotCommand("premium", "Upgrade to unlimited premium"),
            BotCommand("login", "Connect Telegram account"),
            BotCommand("logout", "Disconnect Telegram account"),
            BotCommand("batch", "Batch download messages"),
            BotCommand("drip", "Timed drip batch forward"),
            BotCommand("cancel", "Stop current download"),
            BotCommand("settings", "Customize caption, thumb & dump"),
            BotCommand("setchat", "Set auto-forward dump chat"),
            BotCommand("set_caption", "Set custom caption"),
            BotCommand("see_caption", "Preview custom caption"),
            BotCommand("del_caption", "Delete custom caption"),
            BotCommand("set_thumb", "Set custom thumbnail"),
            BotCommand("view_thumb", "View custom thumbnail"),
            BotCommand("del_thumb", "Delete custom thumbnail"),
            BotCommand("set_del_word", "Auto-delete words from caption"),
            BotCommand("set_repl_word", "Auto-replace words in caption"),
            BotCommand("admin", "Open Admin Panel (Admins)"),
      BotCommand("storage", "Check VPS storage (Admins)"),
            BotCommand("backup", "Backup database (Admins)"),
            BotCommand("createcode", "Generate promo code (Admins)"),
            BotCommand("help", "Detailed usage guide"),
            BotCommand("commands", "List all available commands"),
        ]
        try:
            await self.set_bot_commands(cmds)
        except Exception as e:
            logger.warning(f"Failed to set bot commands: {e}")

BotInstance = Bot()

# ======================================================
# PREMIUM-ONLY ACCESS GATE
# ======================================================
def save_admin_list():
    env_path = Path(__file__).resolve().parent / ".env"
    content = env_path.read_text() if env_path.exists() else ""
    value = ",".join(str(x) for x in ADMINS)
    if re.search(r"(?m)^\s*ADMINS\s*=.*$", content):
        content = re.sub(r"(?m)^\s*ADMINS\s*=.*$", f"ADMINS={value}", content)
    else:
        content += f"\nADMINS={value}\n"
    env_path.write_text(content)

@BotInstance.on_message(filters.command("addadmin") & filters.private)
async def add_admin_command(client, message):
    if not message.from_user or message.from_user.id not in ADMINS:
        return await message.reply_text("⛔ Only existing admins can use this command.")
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        return await message.reply_text("Usage: /addadmin USER_ID")
    uid = int(parts[1])
    if uid in ADMINS:
        return await message.reply_text("Already an admin.")
    ADMINS.append(uid)
    save_admin_list()
    await message.reply_text(f"✅ Admin added!\n🆔 ID: <code>{uid}</code>", parse_mode=enums.ParseMode.HTML)

@BotInstance.on_message(filters.command("removeadmin") & filters.private)
async def remove_admin_command(client, message):
    if not message.from_user or message.from_user.id not in ADMINS:
        return await message.reply_text("⛔ Only existing admins can use this command.")
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        return await message.reply_text("Usage: /removeadmin USER_ID")
    uid = int(parts[1])
    if uid not in ADMINS:
        return await message.reply_text("This user is not an admin.")
    if uid == message.from_user.id or len(ADMINS) <= 1:
        return await message.reply_text("⚠️ Cannot remove yourself or the last admin.")
    ADMINS.remove(uid)
    save_admin_list()
    await message.reply_text(f"✅ Admin removed!\n🆔 ID: <code>{uid}</code>", parse_mode=enums.ParseMode.HTML)


@BotInstance.on_message(filters.command("storage") & filters.private)
async def storage_command(client, message):
    if not message.from_user or message.from_user.id not in ADMINS:
        return await message.reply_text("⛔ <b>ADMIN ACCESS ONLY</b>")

    status = await message.reply_text(
        "💠 <b>CYBER CORE</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🔄 <i>Analyzing server resources...</i>"
    )

    async def run_command(*args):
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            out, err = await asyncio.wait_for(proc.communicate(), timeout=15)
            if proc.returncode != 0:
                return ""
            return out.decode(errors="replace").strip()
        except Exception:
            return ""

    disk = await run_command(
        "df", "-hPT", "-x", "tmpfs", "-x", "devtmpfs"
    )

    docker = await run_command(
        "docker", "system", "df", "--format",
        "{{.Type}}|{{.TotalCount}}|{{.Active}}|{{.Size}}|{{.Reclaimable}}"
    )

    root = None
    mounts = []

    for line in disk.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 7:
            continue
        mount = parts[-1]
        item = {
            "mount": mount,
            "size": parts[2],
            "used": parts[3],
            "free": parts[4],
            "percent": parts[5]
        }
        mounts.append(item)
        if mount == "/":
            root = item

    if root:
        percent = int(root["percent"].replace("%", ""))
        filled = max(0, min(10, round(percent / 10)))
        bar = "▰" * filled + "▱" * (10 - filled)

        if percent >= 90:
            health = "🔴 CRITICAL"
        elif percent >= 75:
            health = "🟠 WARNING"
        else:
            health = "🟢 HEALTHY"

        disk_section = (
            "💾 <b>SERVER STORAGE</b>\n"
            f"<code>{bar}</code>  <b>{percent}%</b>\n"
            "┌────────────────────\n"
            f"├ 📦 Total  <b>{html.escape(root['size'])}</b>\n"
            f"├ 🔴 Used   <b>{html.escape(root['used'])}</b>\n"
            f"├ 🟢 Free   <b>{html.escape(root['free'])}</b>\n"
            f"└ ⚙️ Status <b>{health}</b>\n"
        )
    else:
        disk_section = (
            "💾 <b>SERVER STORAGE</b>\n"
            "⚠️ Disk information unavailable.\n"
        )

    docker_icons = {
        "Images": "🖼️",
        "Containers": "📦",
        "Local Volumes": "🗄️",
        "Build Cache": "🧱"
    }

    docker_rows = []
    for line in docker.splitlines():
        parts = line.split("|", 4)
        if len(parts) != 5:
            continue
        kind, total, active, size, reclaim = parts
        icon = docker_icons.get(kind, "🔹")
        docker_rows.append(
            f"{icon} <b>{html.escape(kind)}</b>\n"
            f"   Size: <code>{html.escape(size)}</code>  "
            f"Active: <code>{html.escape(active)}/{html.escape(total)}</code>\n"
            f"   Reclaimable: <code>{html.escape(reclaim)}</code>"
        )

    docker_section = (
        "🐳 <b>DOCKER ENGINE</b>\n"
        + ("\n\n".join(docker_rows) if docker_rows else
           "⚠️ Docker information unavailable.")
    )

    mount_rows = []
    for item in mounts:
        mount_rows.append(
            f"📁 <b>{html.escape(item['mount'])}</b>\n"
            f"   {html.escape(item['used'])} used / "
            f"{html.escape(item['size'])}  "
            f"• {html.escape(item['percent'])}"
        )

    mount_section = (
        "🗂️ <b>MOUNTED FILESYSTEMS</b>\n"
        + ("\n".join(mount_rows) if mount_rows else
           "No filesystem details available.")
    )

    report = (
        "╭━━━〔 💠 <b>CYBER CORE</b> 〕━━━╮\n"
        "│  <i>VPS RESOURCE DASHBOARD</i>\n"
        "╰━━━━━━━━━━━━━━━━━━╯\n\n"
        f"{disk_section}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"{docker_section}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"{mount_section}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "⚡ <i>Live Server Monitor</i>"
    )

    await status.edit_text(report, parse_mode=enums.ParseMode.HTML)


@BotInstance.on_message(filters.private & filters.incoming, group=-2)
async def activity_command_log(bot: Client, message: Message):
    user = message.from_user
    text = message.text or ""
    if not user or not text.strip().startswith("/"):
        return

    command_name = text.strip().split(maxsplit=1)[0].split("@", 1)[0]
    now = datetime.datetime.now(IST).strftime("%d-%m-%Y | %I:%M:%S %p IST")
    name = html.escape(user.first_name or "User")

    try:
        if LOG_CHANNEL:
            log_text = (
                "━━━━━━━━━━━━━━━━━━\n"
                "       <b>⌨️ COMMAND REPORT</b>\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>User:</b> <a href=\"tg://user?id={user.id}\">{name}</a>\n"
                f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
                f"📌 <b>Command:</b> <code>{html.escape(command_name)}</code>\n"
                f"🕒 <b>Time:</b> <code>{now}</code>\n"
                "━━━━━━━━━━━━━━━━━━"
            )
            await bot.send_message(LOG_CHANNEL, log_text, parse_mode=enums.ParseMode.HTML)
    except Exception:
        pass


@BotInstance.on_message(filters.private & filters.incoming, group=-1)
async def new_user_log(bot: Client, message: Message):
    user = message.from_user
    if not user or user.id in USER_CACHE:
        return

    if not await db.is_user_exist(user.id):
        await db.add_user(user.id, user.first_name)

        now = datetime.datetime.now(IST)
        log_text = (
            f"<b>#NewUser 👤</b>\n"
            f"<b>User:</b> {user.mention}\n"
            f"<b>ID:</b> <code>{user.id}</code>\n"
            f"<b>Time:</b> {now.strftime('%I:%M %p')} IST"
        )
        try:
            await bot.send_message(LOG_CHANNEL, log_text)
        except:
            pass

    USER_CACHE.add(user.id)

@BotInstance.on_message(filters.command("cmd") & filters.user(ADMINS))
async def update_commands(bot: Client, message: Message):
    try:
        await bot.set_bot_commands_list()
        await message.reply_text("✅ Commands menu updated!")
    except Exception as e:
        await message.reply_text(f"❌ Error: {e}")

if __name__ == "__main__":
    BotInstance.run()
