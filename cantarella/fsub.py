import os
import logging
from pyrogram import Client, filters, StopPropagation
from pyrogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from pyrogram.errors import UserNotParticipant
from config import ADMINS

FSUB_CHANNELS = [
    {
        "id": int(os.environ.get("FORCE_SUB_CHANNEL", "-1004447064571")),
        "username": os.environ.get(
            "FORCE_SUB_USERNAME", "bgmihaxofficial"
        ).lstrip("@"),
        "title": "Official Channel"
    },
    {
        "id": -1003833432280,
        "username": "movies_stories",
        "title": "Movies Stories"
    }
]


async def check_joined(client: Client, user_id: int) -> bool:
    if user_id in ADMINS:
        return True

    for channel in FSUB_CHANNELS:
        try:
            chat = await client.get_chat(channel["id"])
            member = await client.get_chat_member(
                channel["id"], user_id
            )

            status = getattr(member.status, "name", str(member.status)).upper()
            is_member = getattr(member, "is_member", True)

            logging.info(
                "FSUB CHECK: user=%s channel_id=%s username=%s status=%s is_member=%s",
                user_id, channel["id"], channel["username"], status, is_member
            )

            if status in ("LEFT", "BANNED"):
                return False

            if status == "RESTRICTED" and not is_member:
                return False

        except Exception:
            logging.exception(
                "FSUB ERROR: user=%s channel_id=%s username=@%s",
                user_id, channel["id"], channel["username"]
            )
            return False

    return True


def fsub_markup():
    buttons = []

    for channel in FSUB_CHANNELS:
        buttons.append([
            InlineKeyboardButton(
                f"📢 Join {channel['title']}",
                url=f"https://t.me/{channel['username']}"
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            "✅ I Have Joined",
            callback_data="check_fsub"
        )
    ])

    return InlineKeyboardMarkup(buttons)


@Client.on_message(filters.private & ~filters.bot, group=-100)
async def force_sub_guard(client: Client, message: Message):
    if not message.from_user:
        return

    if not await check_joined(client, message.from_user.id):
        await message.reply_text(
            "<b>🔒 Access Locked!</b>\n\n"
            "Bot use karne ke liye pehle dono official channels "
            "join karein:\n\n"
            "1. @bgmihaxofficial\n"
            "2. @movies_stories\n\n"
            "Dono channels join karne ke baad neeche Verify button dabayein 👇",
            reply_markup=fsub_markup(),
            disable_web_page_preview=True
        )
        raise StopPropagation


@Client.on_callback_query(filters.regex("^check_fsub$"))
async def verify_fsub_cb(client: Client, query: CallbackQuery):
    if await check_joined(client, query.from_user.id):
        await query.message.edit_text(
            "<b>✅ Verification Successful!</b>\n\n"
            "Aapne dono channels join kar liye hain.\n"
            "Ab bot use kar sakte hain. Shuru karne ke liye /start bhejein."
        )
        await query.answer("✅ Verification successful!")

    else:
        await query.answer(
            "❌ Dono channels join karein, phir dobara verify karein!",
            show_alert=True
        )
