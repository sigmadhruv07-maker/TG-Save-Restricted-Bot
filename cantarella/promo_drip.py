import asyncio
from datetime import datetime, timedelta
import html
import logging
from pyrogram import Client, filters, enums
from pyrogram.types import Message
from config import ADMINS, LOG_CHANNEL
from database.db import db

@Client.on_message(filters.command("createcode") & filters.user(ADMINS))
async def create_promo(client: Client, message: Message):
    parts = message.text.split()
    if len(parts) != 4 or not parts[2].isdigit() or not parts[3].isdigit():
        return await message.reply_text(
            "<b>Usage:</b> <code>/createcode CODE HOURS MAX_USES</code>\n"
            "<b>Example:</b> <code>/createcode DPRX24 24 50</code>",
            parse_mode=enums.ParseMode.HTML
        )
    code = parts[1].upper()
    hours = int(parts[2])
    uses = int(parts[3])
    await db.db["promocodes"].update_one(
        {"code": code},
        {"$set": {"code": code, "hours": hours, "uses_left": uses, "redeemed_by": []}},
        upsert=True
    )
    await message.reply_text(
        f"<b>🎟 Promo Code Created!</b>\n\n"
        f"🔑 <b>Code:</b> <code>{code}</code>\n"
        f"⏳ <b>Reward:</b> <code>{hours} Hours Premium</code>\n"
        f"👥 <b>Max Uses:</b> <code>{uses}</code>",
        parse_mode=enums.ParseMode.HTML
    )

@Client.on_message(filters.command("redeem") & filters.private)
async def redeem_promo(client: Client, message: Message):
    parts = (message.text or "").split()
    if len(parts) != 2:
        return await message.reply_text(
            "<b>Usage:</b> <code>/redeem YOUR_CODE</code>",
            parse_mode=enums.ParseMode.HTML
        )

    code = parts[1].upper()
    uid = message.from_user.id
    promo = await db.db["promocodes"].find_one({"code": code})

    if not promo or promo.get("uses_left", 0) <= 0:
        return await message.reply_text("❌ Invalid ya expired promo code.")

    if uid in promo.get("redeemed_by", []):
        return await message.reply_text(
            "⚠️ Aap yeh promo code pehle hi use kar chuke hain."
        )

    hours = promo["hours"]
    user = await db.col.find_one({"id": int(uid)}) or {}
    base = datetime.utcnow()
    exp = user.get("premium_expiry")

    if user.get("is_premium") and exp:
        try:
            dt = datetime.fromisoformat(str(exp))
            if dt > base:
                base = dt
        except Exception:
            pass

    new_exp = (base + timedelta(hours=hours)).isoformat()

    await db.col.update_one(
        {"id": int(uid)},
        {"$set": {"is_premium": True, "premium_expiry": new_exp}},
        upsert=True
    )

    await db.db["promocodes"].update_one(
        {"code": code},
        {"$inc": {"uses_left": -1}, "$push": {"redeemed_by": uid}}
    )

    name = html.escape(message.from_user.first_name or "User")
    username = (
        f"@{html.escape(message.from_user.username)}"
        if message.from_user.username else "Not set"
    )
    profile = f'<a href="tg://user?id={uid}">{name}</a>'
    user_id_link = f'<a href="tg://user?id={uid}">{uid}</a>'

    # User ko bot par success reply
    await message.reply_text(
        "<b>🎉 Promo Code Redeemed Successfully!</b>\n\n"
        f"💎 Premium: <b>{hours} Hours Unlimited</b>\n"
        f"🎟 Code: <code>{html.escape(code)}</code>\n"
        f"🆔 User ID: {user_id_link}\n"
        f"⏳ Expiry: <code>{html.escape(new_exp)}</code>",
        parse_mode=enums.ParseMode.HTML
    )

    # Private log channel notification
    if LOG_CHANNEL:
        log_text = (
            "<b>🎟 PROMO CODE REDEEMED</b>\n\n"
            f"👤 User: {profile}\n"
            f"🆔 User ID: {user_id_link}\n"
            f"🔗 Username: {username}\n"
            f"🎫 Promo Code: <code>{html.escape(code)}</code>\n"
            f"💎 Premium: <b>{hours} Hours</b>\n"
            f"⏳ Expiry: <code>{html.escape(new_exp)}</code>\n"
            f"🕒 Redeemed: <code>{datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC</code>"
        )
        try:
            await client.send_message(
                LOG_CHANNEL,
                log_text,
                parse_mode=enums.ParseMode.HTML
            )
        except Exception:
            logging.getLogger(__name__).exception(
                "Promo redeem log channel notification failed"
            )


@Client.on_message(filters.command("drip") & filters.private)
async def drip_forward(client: Client, message: Message):
    parts = message.text.split()
    if len(parts) != 4 or not parts[2].isdigit() or not parts[3].isdigit() or "t.me/" not in parts[1]:
        return await message.reply_text(
            "<b>⏱ Timed Drip Forward</b>\n\n"
            "<b>Usage:</b> <code>/drip start_link count delay_seconds</code>\n"
            "<b>Example:</b> <code>/drip https://t.me 5 60</code>\n"
            "<i>(Har 60 seconds mein 1 file forward karega)</i>",
            parse_mode=enums.ParseMode.HTML
        )
    link, count, delay = parts[1], min(int(parts[2]), 50), max(int(parts[3]), 10)
    await message.reply_text(f"⏱ <b>Drip Task Started:</b> {count} files, {delay}s interval par forward hongi.", parse_mode=enums.ParseMode.HTML)
    from cantarella.start import process_save_link
    base_url, start_id = link.rsplit("/", 1)
    if not start_id.isdigit():
        return
    sid = int(start_id)
    for i in range(count):
        await process_save_link(client, message, f"{base_url}/{sid + i}")
        if i < count - 1:
            await asyncio.sleep(delay)

@Client.on_message(filters.regex("^🎟 Redeem Code$") & filters.private)
async def redeem_btn(client: Client, message: Message):
    from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    if message.from_user and message.from_user.id in ADMINS:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("➕ Generate New Promo Code", callback_data="adm:promo")]])
        return await message.reply_text(
            "<b>🎟 Promo Code Center (Admin)</b>\n\n"
            "• <b>Redeem karne ke liye:</b> <code>/redeem YOUR_CODE</code>\n"
            "• <b>Naya code banane ke liye:</b> Neeche button dabayein 👇",
            reply_markup=kb,
            parse_mode=enums.ParseMode.HTML
        )
    await message.reply_text("<b>🎟 Redeem Promo Code</b>\n\nApna coupon code is format mein bhejein:\n<code>/redeem YOUR_CODE</code>", parse_mode=enums.ParseMode.HTML)

@Client.on_message(filters.regex("^⏱ Drip Forward$") & filters.private)
async def drip_btn(client: Client, message: Message):
    await message.reply_text("<b>⏱ Timed Drip Forward</b>\n\n<b>Usage:</b> <code>/drip start_link count delay_seconds</code>\n<b>Example:</b> <code>/drip https://t.me 5 60</code>", parse_mode=enums.ParseMode.HTML)

@Client.on_message(filters.regex("^🛠 Admin Panel$") & filters.private)
async def admin_btn(client: Client, message: Message):
    if not message.from_user or message.from_user.id not in ADMINS:
        return await message.reply_text("⛔ Yeh option sirf Admin ke liye hai.")
    from cantarella.adminpanel import PANEL_TEXT, panel_markup
    await message.reply_text(PANEL_TEXT, reply_markup=panel_markup(), parse_mode=enums.ParseMode.HTML)
