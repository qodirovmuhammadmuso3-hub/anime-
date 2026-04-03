from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

def get_main_menu():
    kb = [
        [KeyboardButton(text="🔥 Yangi animelar"), KeyboardButton(text="⭐️ Top animelar")],
        [KeyboardButton(text="🕒 Tarix")],
        [KeyboardButton(text="📂 Bo'limlar"), KeyboardButton(text="📊 Statistika")],
        [KeyboardButton(text="👨‍💻 Adminga murojaat")]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)
