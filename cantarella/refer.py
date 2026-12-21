from datetime import datetime, timedelta
from pyrogram import Client, filters, enums
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from database.db import db

async def send_refer_info(client: Client, message: Message):
    uid = message.from_user.id
    me = await client.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{uid}"
    user = await db.col.find_one({"id": int(uid)}) or {}
    refs = user.get("referrals", 0)
    text = (
        "<b>🎁 Refer & Earn Free Premium!</b>\n\n"
        "Apne doston ko invite karein aur har successful referral par "
        "<b>1 Hour Free Unlimited Premium</b> payein! 💎\n\n"
        f"👥 <b>Total Referrals:</b> <code>{refs}</code>\n"
        f"🔗 <b>Your Invite Link:</b>\n<code>{ref_link}</code>"
    )
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("📤 Share Invite Link", url=f"https://t.me" + chr(47) + "share" + chr(47) + f"url?url={ref_link}&text=Save%20Restricted%20Content%20For%20Free!")
    ]])
    await message.reply_text(text, reply_markup=kb, parse_mode=enums.ParseMode.HTML, disable_web_page_preview=True)

@Client.on_message((filters.command("refer") | filters.regex("^🎁 Refer & Earn$")) & filters.private)
async def refer_cmd(client: Client, message: Message):
    await send_refer_info(client, message)

@Client.on_message(filters.command("start") & filters.private, group=-10)
async def track_referral(client: Client, message: Message):
    if len(message.command) < 2 or not message.command[1].startswith("ref_"):
        return
    try:
        ref_id = int(message.command[1].split("_", 1)[1])
    except Exception:
        return
    uid = message.from_user.id
    if ref_id == uid:
        return
    if await db.is_user_exist(uid):
        return
    await db.add_user(uid, message.from_user.first_name)
    ref_user = await db.col.find_one({"id": int(ref_id)}) or {}
    now = datetime.utcnow()
    base = now
    exp = ref_user.get("premium_expiry")
    if ref_user.get("is_premium") and exp:
        try:
            dt = datetime.fromisoformat(str(exp))
            if dt > base:
                base = dt
        except Exception:
            pass
    if not (ref_user.get("is_premium") and not exp):
        new_exp = (base + timedelta(hours=1)).isoformat()
        await db.col.update_one({"id": int(ref_id)}, {"$set": {"is_premium": True, "premium_expiry": new_exp}, "$inc": {"referrals": 1}}, upsert=True)
    else:
        await db.col.update_one({"id": int(ref_id)}, {"$inc": {"referrals": 1}}, upsert=True)
    try:
        await client.send_message(
            ref_id,
            f"<b>🎉 New Referral!</b>\n\n"
            f"<b>{message.from_user.first_name}</b> ne aapke link se bot join kiya hai.\n"
            f"💎 Aapko <b>1 Hour Free Premium</b> reward mil gaya hai!",
            parse_mode=enums.ParseMode.HTML
        )
    except Exception:
        pass
