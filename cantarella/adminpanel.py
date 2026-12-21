import html
import asyncio
import time
from datetime import datetime

from pyrogram import Client, filters, enums
from pyrogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMINS
from database.db import db
from logger import LOGGER

logger = LOGGER(__name__)

# admin_id -> "broadcast" | "addpremium" | "removepremium"
ADMIN_STATE = {}

PANEL_TEXT = (
    "<b>🛠 Admin Panel</b>\n\n"
    "<blockquote>Neeche se option chuno 👇</blockquote>"
)


def panel_markup():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Stats", callback_data="adm:stats")],
        [InlineKeyboardButton("🧾 Pending Orders", callback_data="adm:pending")],
        [InlineKeyboardButton("📢 Broadcast", callback_data="adm:bc")],
        [InlineKeyboardButton("🎟 Redeemed Users", callback_data="adm:redeemed")],
        [InlineKeyboardButton("➕ Add Premium", callback_data="adm:add")],
        [InlineKeyboardButton("➖ Remove Premium", callback_data="adm:rem")],
        [InlineKeyboardButton("🚫 Ban / Remove User", callback_data="adm:ban"), InlineKeyboardButton("✅ Unban User", callback_data="adm:unban")],
    ])


async def _stats_text():
    try:
        s = await db.bot_stats()
    except Exception as e:
        return f"❌ Stats failed: <code>{e}</code>"
    return (
        "<b>📊 Bot Stats</b>\n\n"
        f"👥 <b>Total users:</b> <code>{s['total']}</code>\n"
        f"🆕 <b>New today:</b> <code>{s['new_today']}</code>\n"
        f"✅ <b>Verified now:</b> <code>{s['verified']}</code>\n"
        f"💎 <b>Premium active:</b> <code>{s['premium']}</code>\n\n"
        f"🧾 <b>Orders:</b> <code>{s['orders']}</code> "
        f"(pending <code>{s['pending']}</code>, approved <code>{s['approved']}</code>)\n"
        f"💰 <b>Revenue:</b> <code>₹{s['revenue']}</code>\n\n"
        f"🗄 <b>DB:</b> MongoDB"
    )


# ======================================================
# /admin panel
# ======================================================
@Client.on_message(filters.command(["admin", "panel"]) & filters.user(ADMINS) & filters.private)
async def admin_panel(client: Client, message: Message):
    await message.reply_text(PANEL_TEXT, reply_markup=panel_markup(),
                             parse_mode=enums.ParseMode.HTML)


@Client.on_message(filters.command(["stats", "users"]) & filters.user(ADMINS) & filters.private)
async def admin_stats(client: Client, message: Message):
    await message.reply_text(await _stats_text(), parse_mode=enums.ParseMode.HTML)


@Client.on_message(filters.command("canceladmin") & filters.user(ADMINS) & filters.private)
async def admin_cancel(client: Client, message: Message):
    ADMIN_STATE.pop(message.from_user.id, None)
    await message.reply_text("✅ Admin action cancel ho gaya.")


@Client.on_callback_query(filters.regex(r"^adm:"))
async def admin_callbacks(client: Client, cq: CallbackQuery):
    if cq.from_user.id not in ADMINS:
        return await cq.answer("Sirf admin.", show_alert=True)

    action = cq.data.split(":", 1)[1]
    chat_id = cq.message.chat.id

    if action == "stats":
        await cq.answer()
        return await client.send_message(chat_id, await _stats_text(),
                                         parse_mode=enums.ParseMode.HTML)

    if action == "pending":
        await cq.answer()
        orders = await db.pending_orders(10)
        if not orders:
            return await client.send_message(
                chat_id, "✅ Koi pending order nahi hai.")
        lines = ["<b>🧾 Pending orders</b>\n"]
        for o in orders:
            lines.append(
                f"• <code>{o['_id']}</code> — ₹{o.get('price')} — "
                f"user <code>{o.get('user_id')}</code> — UTR "
                f"<code>{o.get('utr', '')}</code>")
        return await client.send_message(chat_id, "\n".join(lines),
                                         parse_mode=enums.ParseMode.HTML)

    if action == "redeemed":
        await cq.answer("Loading redeemed users...")
        promos = await db.db["promocodes"].find({}).to_list(length=1000)

        total = sum(len(x.get("redeemed_by", [])) for x in promos)
        lines = [
            "<b>🎟 PROMO REDEMPTION REPORT</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"👥 <b>Total Redeemed:</b> <code>{total}</code>",
            ""
        ]

        for promo in promos:
            users = promo.get("redeemed_by", [])
            if not users:
                continue

            code = html.escape(str(promo.get("code", "Unknown")))
            hours = html.escape(str(promo.get("hours", "?")))
            lines.extend([
                "━━━━━━━━━━━━━━━━━━━━",
                f"🎫 <b>{code}</b>",
                f"💎 Reward: <b>{hours} Hours Premium</b>",
                f"👤 Redeemed by: <b>{len(users)} user(s)</b>",
                ""
            ])

            for uid in users:
                uid = int(uid)
                try:
                    user = await client.get_users(uid)
                    name = html.escape(user.first_name or "User")
                    username = f"@{html.escape(user.username)}" if user.username else "No username"
                except Exception:
                    name = "User"
                    username = "Profile unavailable"

                lines.append(
                    f'• <a href="tg://user?id={uid}"><b>{name}</b></a>\n'
                    f'  ├ {username}\n'
                    f'  └ ID: <code>{uid}</code>'
                )
            lines.append("")

        if total == 0:
            lines.append("📭 <i>Abhi tak koi promo redeem nahi hua.</i>")

        text = ""
        for line in lines:
            if len(text) + len(line) + 1 > 3500:
                await client.send_message(chat_id, text, parse_mode=enums.ParseMode.HTML, disable_web_page_preview=True)
                text = ""
            text += line + "\n"

        if text.strip():
            await client.send_message(chat_id, text, parse_mode=enums.ParseMode.HTML, disable_web_page_preview=True)
        return

    if action == "bc":
        ADMIN_STATE[cq.from_user.id] = "broadcast"
        await cq.answer()
        return await client.send_message(
            chat_id,
            "📢 Jo message broadcast karna hai wo ab bhejo (text / photo / video / document).\n\n"
            "<i>Cancel karne ke liye /canceladmin</i>",
            parse_mode=enums.ParseMode.HTML)

    if action == "add":
        ADMIN_STATE[cq.from_user.id] = "addpremium"
        await cq.answer()
        return await client.send_message(
            chat_id,
            "➕ Format: <code>user_id days</code>\n\n"
            "Jaise: <code>123456789 30</code>  (0 = lifetime)",
            parse_mode=enums.ParseMode.HTML)

    if action == "rem":
        ADMIN_STATE[cq.from_user.id] = "removepremium"
        await cq.answer()
        return await client.send_message(
            chat_id, "➖ Jis user ka premium hatana hai uska <code>user_id</code> bhejo.",
            parse_mode=enums.ParseMode.HTML)

    if action == "ban":
        ADMIN_STATE[cq.from_user.id] = "banuser"
        await cq.answer()
        return await client.send_message(
            chat_id, "🚫 Jis user ko remove/ban karna hai uska <code>user_id</code> bhejo.",
            parse_mode=enums.ParseMode.HTML)

    if action == "unban":
        ADMIN_STATE[cq.from_user.id] = "unbanuser"
        await cq.answer()
        return await client.send_message(
            chat_id, "✅ Jis user ko unban karna hai uska <code>user_id</code> bhejo.",
            parse_mode=enums.ParseMode.HTML)

    if action == "promo":
        ADMIN_STATE[cq.from_user.id] = "createpromo"
        await cq.answer()
        return await client.send_message(
            chat_id, "🎟 Promo code details is format mein bhejo:\n<code>CODE HOURS MAX_USES</code>\n\nJaise: <code>DPRX24 24 50</code>",
            parse_mode=enums.ParseMode.HTML)

    await cq.answer()


# ======================================================
# Admin input router (called from start.py's save())
# ======================================================
async def _broadcast(client: Client, admin_chat_id, from_chat_id, message_id):
    try:
        ids = list(dict.fromkeys(await db.all_user_ids()))
    except Exception as e:
        logger.exception("Broadcast user fetch failed")
        await client.send_message(
            admin_chat_id,
            f"❌ Broadcast failed: user list fetch nahi hui. <code>{type(e).__name__}</code>",
            parse_mode=enums.ParseMode.HTML
        )
        return

    ok = fail = 0
    reasons = {}

    for uid in ids:
        sent = False
        attempts = 0

        while attempts < 4:
            try:
                await client.copy_message(uid, from_chat_id, message_id)
                ok += 1
                sent = True
                break

            except Exception as e:
                error_name = type(e).__name__

                if "FloodWait" in error_name and attempts < 3:
                    wait_seconds = int(
                        getattr(e, "value", getattr(e, "x", 1))
                    )
                    await asyncio.sleep(max(1, wait_seconds) + 1)
                    attempts += 1
                    continue

                reasons[error_name] = reasons.get(error_name, 0) + 1
                logger.warning(
                    "Broadcast failed for user %s: %s", uid, error_name
                )
                break

        if not sent:
            fail += 1

        await asyncio.sleep(0.12)

    total = len(ids)
    success_pct = round((ok / total) * 100, 1) if total else 0

    reason_text = "\n".join(
        f"   • <code>{html.escape(name)}</code> — <b>{count}</b>"
        for name, count in sorted(reasons.items())
    ) or "   • None"

    report = (
        "<b>📢 BROADCAST REPORT</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 <b>Total Users:</b> <code>{total}</code>\n\n"
        "📨 <b>DELIVERY STATUS</b>\n"
        f"├ ✅ Sent: <code>{ok}</code>\n"
        f"└ ❌ Failed: <code>{fail}</code>\n\n"
        f"📊 <b>Success Rate:</b> <code>{success_pct}%</code>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "<b>⚠️ FAILURE DETAILS</b>\n"
        f"{reason_text}\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )

    await client.send_message(
        admin_chat_id, report,
        parse_mode=enums.ParseMode.HTML,
        disable_web_page_preview=True
    )


async def handle_admin_input(client: Client, message: Message):
    action = ADMIN_STATE.pop(message.from_user.id, None)
    if not action:
        return False

    chat_id = message.chat.id

    if action == "broadcast":
        await message.reply_text("📢 Broadcast shuru ho gaya... result baad me bhejta hoon.")
        asyncio.create_task(
            _broadcast(client, chat_id, message.chat.id, message.id))
        return True

    text = (message.text or "").strip()

    if action == "addpremium":
        parts = text.split()
        if len(parts) != 2:
            await message.reply_text("❌ Format: <code>user_id days</code>",
                                     parse_mode=enums.ParseMode.HTML)
            return True
        try:
            uid, days = int(parts[0]), int(parts[1])
        except ValueError:
            await message.reply_text("❌ Numbers hone chahiye. Jaise <code>123456789 30</code>",
                                     parse_mode=enums.ParseMode.HTML)
            return True
        expiry = await db.grant_premium_days(uid, days)
        when = "Lifetime" if expiry is None else expiry
        await message.reply_text(
            f"✅ <code>{uid}</code> ko {days if days else 'lifetime'} din ka premium diya.\n"
            f"Expiry: <code>{when}</code>",
            parse_mode=enums.ParseMode.HTML)
        try:
            await client.send_message(
                uid,
                "<b>🎉 Premium Activated!</b>\n\n"
                f"<blockquote>Your plan is {when}.</blockquote>",
                parse_mode=enums.ParseMode.HTML)
        except Exception:
            pass
        return True

    if action == "banuser":
        if not text.isdigit():
            await message.reply_text("❌ user_id number hona chahiye.")
            return True
        uid = int(text)
        await db.ban_user(uid)
        await db.remove_premium(uid)
        await message.reply_text(f"🚫 User <code>{uid}</code> ko ban/remove kar diya gaya hai.", parse_mode=enums.ParseMode.HTML)
        return True

    if action == "unbanuser":
        if not text.isdigit():
            await message.reply_text("❌ user_id number hona chahiye.")
            return True
        uid = int(text)
        await db.unban_user(uid)
        await message.reply_text(f"✅ User <code>{uid}</code> ko unban kar diya gaya hai.", parse_mode=enums.ParseMode.HTML)
        return True

    if action == "createpromo":
        parts = text.split()
        if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            await message.reply_text("❌ Format: <code>CODE HOURS MAX_USES</code>\nJaise: <code>DPRX24 24 50</code>", parse_mode=enums.ParseMode.HTML)
            return True
        code, hours, uses = parts[0].upper(), int(parts[1]), int(parts[2])
        await db.db["promocodes"].update_one({"code": code}, {"$set": {"code": code, "hours": hours, "uses_left": uses, "redeemed_by": []}}, upsert=True)
        await message.reply_text(f"<b>🎟 Promo Code Created!</b>\n\n🔑 <b>Code:</b> <code>{code}</code>\n⏳ <b>Reward:</b> <code>{hours} Hours Premium</code>\n👥 <b>Max Uses:</b> <code>{uses}</code>", parse_mode=enums.ParseMode.HTML)
        return True

    if action == "removepremium":
        try:
            uid = int(text)
        except ValueError:
            await message.reply_text("❌ user_id number hona chahiye.")
            return True
        await db.remove_premium(uid)
        await message.reply_text(f"✅ <code>{uid}</code> ka premium hata diya.")
        try:
            await client.send_message(
                uid, "<b>ℹ️ Premium Removed</b>\n\n<i>Renew anytime with /premium.</i>",
                parse_mode=enums.ParseMode.HTML)
        except Exception:
            pass
        return True

    return True


# ======================================================
# Quick commands (/grant, /revoke)
# ======================================================
@Client.on_message(filters.command("grant") & filters.user(ADMINS) & filters.private)
async def cmd_grant(client: Client, message: Message):
    """/grant <user_id> <days>   (0 = lifetime)"""
    parts = (message.text or "").split()
    if len(parts) != 3:
        return await message.reply_text("Use: <code>/grant user_id days</code>",
                                        parse_mode=enums.ParseMode.HTML)
    try:
        uid, days = int(parts[1]), int(parts[2])
    except ValueError:
        return await message.reply_text("user_id aur days number hone chahiye.")
    expiry = await db.grant_premium_days(uid, days)
    when = "Lifetime" if expiry is None else expiry
    await message.reply_text(f"✅ <code>{uid}</code> → {when}",
                             parse_mode=enums.ParseMode.HTML)
    try:
        await client.send_message(
            uid, f"<b>🎉 Premium Activated!</b>\n\n<blockquote>Your plan is {when}.</blockquote>",
            parse_mode=enums.ParseMode.HTML)
    except Exception:
        pass


@Client.on_message(filters.command("revoke") & filters.user(ADMINS) & filters.private)
async def cmd_revoke(client: Client, message: Message):
    parts = (message.text or "").split()
    if len(parts) != 2:
        return await message.reply_text("Use: <code>/revoke user_id</code>",
                                        parse_mode=enums.ParseMode.HTML)
    try:
        uid = int(parts[1])
    except ValueError:
        return await message.reply_text("user_id number hona chahiye.")
    await db.remove_premium(uid)
    await message.reply_text(f"✅ <code>{uid}</code> ka premium hata diya.")
