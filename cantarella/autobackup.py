import asyncio, json, os
from datetime import datetime
from pyrogram import Client, filters
from pyrogram.types import Message
from config import ADMINS, LOG_CHANNEL
from database.db import db

async def send_db_backup(client: Client):
    if not LOG_CHANNEL:
        return
    users = await db.col.find({}, {"_id": 0}).to_list(length=100000)
    fname = f"backup_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
    with open(fname, "w", encoding="utf-8") as f:
        json.dump(users, f, default=str, indent=2)
    try:
        await client.send_document(
            LOG_CHANNEL,
            fname,
            caption=f"<b>🗄 Daily Database Backup</b>\n👥 Total Users: <code>{len(users)}</code>\n🕒 {datetime.now().strftime('%d-%m-%Y %I:%M %p')}"
        )
    finally:
        if os.path.exists(fname):
            os.remove(fname)

@Client.on_message(filters.command("backup") & filters.user(ADMINS))
async def manual_backup(client: Client, message: Message):
    msg = await message.reply_text("⏳ Creating database backup...")
    await send_db_backup(client)
    await msg.edit_text("✅ Backup sent to Log Channel!")
