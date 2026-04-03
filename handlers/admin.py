from aiogram import Router, types, F
# CommandStart import qilindi
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete
from services.stats_service import StatsService
from services.movie_service import MovieService
from services.user_service import UserService
from keyboards.admin import get_admin_menu, get_stats_keyboard
from aiogram.utils.keyboard import InlineKeyboardBuilder
from services.setting_service import SettingService
from database.models import AdChannel, SupportTicket, User, Movie, Episode
import os
import asyncio
import logging
from aiogram.filters import Command, CommandStart
from asyncio import Lock

router = Router()
ADMIN_ID = int(os.getenv("ADMIN_ID", 0))
episode_lock = Lock() # Ommaviy yuklashda tartibni saqlash uchun

class AdminStates(StatesGroup):
    waiting_for_new_admin_id = State()
    waiting_for_movie_code_to_delete = State()
    waiting_for_movie_code_to_add_ep = State()
    
    # Kontent qo'shish
    waiting_for_content_type = State() # movie or series
    waiting_for_title = State()
    waiting_for_code = State()
    waiting_for_file = State()
    
    # Seriya qismlari
    waiting_for_episode_number = State()
    waiting_for_episode_file = State()
    
    # Tahrirlash
    waiting_for_edit_code = State()
    waiting_for_edit_field = State()
    waiting_for_new_value = State()
    
    # Kanallar sozlamalari
    waiting_for_channel_choice = State()
    waiting_for_channel_value = State()

    # Majburiy kanallar
    waiting_for_ad_channel_id = State()
    waiting_for_ad_channel_link = State()

    # Reklama
    waiting_for_broadcast_message = State()
    confirm_broadcast = State()

    # Murojaatga javob
    waiting_for_reply_text = State()

@router.message(CommandStart())
async def start_cmd_handler(message: types.Message, state: FSMContext, session: AsyncSession):
    """/start buyrug'i kelganda state'ni tozalash va start_handler'ga o'tkazish."""
    current_state = await state.get_state()
    if current_state:
        await state.clear()
        logging.info(f"FSM State tozalandi (/start): {current_state}")
    
    from handlers.meta import start_handler
    return await start_handler(message, session)

@router.message(Command("admin"))
async def admin_panel(message: types.Message, state: FSMContext, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id):
        return
    await state.clear() # Har safar kirganda state tozalanadi
    await message.answer("🛠 <b>Admin Paneliga xush kelibsiz!</b>", reply_markup=get_admin_menu(), parse_mode="HTML")

@router.message(F.text == "📊 Kengaytirilgan statistika")
async def stats_handler(message: types.Message, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    stats_service = StatsService(session)
    
    total_users = await stats_service.get_user_growth(365)
    new_users_week = await stats_service.get_user_growth(7)
    top_movies = await stats_service.get_top_10_movies()
    
    text = (
        "<b>📊 Bot statistikasi:</b>\n\n"
        f"👥 Jami foydalanuvchilar: {total_users}\n"
        f"📈 Haftalik yangi: {new_users_week}\n\n"
        "<b>🔝 TOP-10 kinolar:</b>\n"
    )
    for i, m in enumerate(top_movies, 1):
        text += f"{i}. {m.title} — {m.view_count} marta\n"
    await message.answer(text, reply_markup=get_stats_keyboard(), parse_mode="HTML")

@router.message(F.text == "🗑 Animeni o'chirish")
async def delete_movie_prompt(message: types.Message, state: FSMContext, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    await state.set_state(AdminStates.waiting_for_movie_code_to_delete)
    await message.answer("📝 O'chiriladigan animening <b>kodini</b> yuboring:", parse_mode="HTML")

@router.message(AdminStates.waiting_for_movie_code_to_delete)
async def process_movie_deletion(message: types.Message, state: FSMContext, session: AsyncSession):
    code = message.text.strip()
    movie_service = MovieService(session)
    deleted = await movie_service.delete_movie(code)
    if deleted:
        await message.answer(f"✅ Anime (kod: {code}) muvaffaqiyatli o'chirildi.")
    else:
        await message.answer(f"❌ Anime topilmadi (kod: {code}).")
    await state.clear()

@router.message(F.text == "➕ Yangi qism qo'shish")
async def add_episode_start(message: types.Message, state: FSMContext, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    await state.set_state(AdminStates.waiting_for_movie_code_to_add_ep)
    await message.answer("📝 Qism qo'shiladigan animening <b>kodini</b> yuboring:", parse_mode="HTML")

@router.message(AdminStates.waiting_for_movie_code_to_add_ep)
async def process_code_for_new_ep(message: types.Message, state: FSMContext, session: AsyncSession):
    code = message.text.strip()
    movie_service = MovieService(session)
    movie = await movie_service.get_movie_by_code(code)
    
    if not movie:
        await message.answer(f"❌ '{code}' kodli anime topilmadi.")
        await state.clear()
        return
    
    if not movie.is_series:
        await message.answer(f"⚠️ <b>'{movie.title}'</b> seryali anime emas. Unga qismlar qo'shib bo'lmaydi.", parse_mode="HTML")
        await state.clear()
        return

    last_ep = await movie_service.get_last_episode_number(movie.id)
    next_ep = last_ep + 1
    
    await state.update_data(movie_id=movie.id, episode_number=next_ep)
    await state.set_state(AdminStates.waiting_for_episode_file)
    await message.answer(
        f"🎬 <b>{movie.title}</b> animasiga yangi qismlar qo'shish.\n\n"
        f"🎞 Endi <b>{next_ep}-qism</b> videosini yuboring:", 
        parse_mode="HTML"
    )

@router.message(F.text == "➕ Admin qo'shish")
async def add_admin_prompt(message: types.Message, state: FSMContext, session: AsyncSession):
    user_service = UserService(session)
    if message.from_user.id != ADMIN_ID:
        await message.answer("⚠️ Faqat asosiy admin yangi admin qo'sha oladi.")
        return
    await state.set_state(AdminStates.waiting_for_new_admin_id)
    await message.answer("👤 Yangi adminning <b>Telegram ID</b> sini yuboring:", parse_mode="HTML")

@router.message(AdminStates.waiting_for_new_admin_id)
async def process_add_admin(message: types.Message, state: FSMContext, session: AsyncSession):
    try:
        new_admin_id = int(message.text.strip())
    except ValueError:
        await message.answer("⚠️ ID faqat raqamlardan iborat bo'lishi kerak.")
        return
    user_service = UserService(session)
    success = await user_service.set_admin(new_admin_id, True)
    if success:
        await message.answer(f"✅ Foydalanuvchi {new_admin_id} admin etib tayinlandi.")
    else:
        await message.answer("❌ Foydalanuvchi topilmadi. Avval u botga kirgan bo'lishi kerak.")
    await state.clear()

@router.message(F.text == "👤 Adminlar")
async def list_admins_handler(message: types.Message, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    
    admins = await user_service.get_all_admins()
    text = "<b>👤 Bot adminlari ro'yxati:</b>\n\n"
    
    builder = InlineKeyboardBuilder()
    for i, admin in enumerate(admins, 1):
        admin_name = admin.full_name or "Noma'lum"
        if admin.username:
            admin_name += f" (@{admin.username})"
        
        is_super = admin.user_id == ADMIN_ID
        text += f"{i}. {admin_name} (<code>{admin.user_id}</code>){' 👑' if is_super else ''}\n"
        
        if not is_super and message.from_user.id == ADMIN_ID:
            builder.button(text=f"🗑 {admin_name}", callback_data=f"remove_admin:{admin.user_id}")
    
    builder.adjust(1)
    await message.answer(text, reply_markup=builder.as_markup(), parse_mode="HTML")

@router.callback_query(F.data.startswith("remove_admin:"))
async def process_remove_admin(callback: types.CallbackQuery, session: AsyncSession):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⚠️ Faqat asosiy admin boshqa adminlarni o'chira oladi.", show_alert=True)
        return
    
    target_id = int(callback.data.split(":")[1])
    user_service = UserService(session)
    success = await user_service.set_admin(target_id, False)
    
    await callback.answer()

# --- Kontent Qo'shish ---

@router.message(F.text == "🎬 Anime qo'shish")
async def add_content_start(message: types.Message, state: FSMContext, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    
    builder = InlineKeyboardBuilder()
    builder.button(text="Yagona anime (film)", callback_data="add_type:movie")
    builder.button(text="Seriyali anime (ko'p qismli)", callback_data="add_type:series")
    builder.adjust(1)
    
    await message.answer("🎥 Qanday turdagi anime qo'shmoqchisiz?", reply_markup=builder.as_markup())

@router.callback_query(F.data.startswith("add_type:"))
async def process_add_type(callback: types.CallbackQuery, state: FSMContext):
    content_type = callback.data.split(":")[1]
    await state.update_data(content_type=content_type)
    await state.set_state(AdminStates.waiting_for_title)
    await callback.message.edit_text("🎥 Anime <b>nomini</b> kiriting:", parse_mode="HTML")
    await callback.answer()

# add_type: Callback removed as we skip the choice

@router.message(AdminStates.waiting_for_title)
async def process_title(message: types.Message, state: FSMContext, session: AsyncSession):
    await state.update_data(title=message.text.strip())
    movie_service = MovieService(session)
    data = await state.get_data()
    next_code = await movie_service.get_next_movie_code(data['content_type'])
    
    await state.update_data(code=next_code)
    
    if data['content_type'] == "series":
        trailer = await movie_service.get_trailer_by_title(data['title'])
        current_code = trailer.code if trailer else next_code
        file_id = trailer.file_id if trailer else "pending"
        
        if trailer:
            # Mavjud treylerni seryalga aylantiramiz
            await movie_service.update_movie(trailer.id, is_series=True, content_type="movie")
            movie_id = trailer.id
            status_text = f"✅ Treyler topildi (Kodi: <code>{current_code}</code>) va seryalga aylantirildi."
        else:
            if "sqlite" in DATABASE_URL:
                if "?" not in DATABASE_URL:
                    DATABASE_URL += "?timeout=30"
                elif "timeout=" not in DATABASE_URL:
                    DATABASE_URL += "&timeout=30"
            new_movie = await movie_service.add_movie(
                title=data['title'],
                code=current_code,
                content_type="movie",
                file_id=file_id,
                media_type="video",
                is_series=True
            )
            movie_id = new_movie.id
            status_text = "⚠️ Treyler topilmadi. Poster sifatida 1-qism videosi ishlatiladi."
        
        await state.update_data(movie_id=movie_id, code=current_code, episode_number=1)
        await state.set_state(AdminStates.waiting_for_episode_file)
        
        await message.answer(
            f"🎬 <b>{data['title']}</b> tayyorlandi!\n"
            f"🔢 Kod: <code>{current_code}</code>\n"
            f"ℹ️ {status_text}\n\n"
            f"🎞 Endi <b>1-qism</b> videosini (yoki faylini) yuboring:", 
            parse_mode="HTML"
        )
    else:
        # Oddiy anime (film) bo'lsa ham treyler qidiramiz
        trailer = await movie_service.get_trailer_by_title(data['title'])
        current_code = trailer.code if trailer else next_code
        
        if trailer:
            # Mavjud treylerni filmga aylantiramiz
            await movie_service.update_movie(trailer.id, is_series=False, content_type="movie")
            await message.answer(
                f"🎬 <b>{data['title']}</b> yaratildi!\n"
                f"🔢 Kod: <code>{current_code}</code>\n"
                f"✅ Treyler topildi va filmga aylantirildi.\n\n"
                f"Anime muvaffaqiyatli qo'shildi!", 
                parse_mode="HTML"
            )
            await state.clear()
        else:
            # Treyler topilmasa, rasm so'raymiz
            await state.update_data(code=next_code)
            await state.set_state(AdminStates.waiting_for_file)
            await message.answer(
                f"✅ Anime nomi saqlandi: <b>{data['title']}</b>\n"
                f"🔢 Kod avtomatik tayinlandi: <code>{next_code}</code>\n\n"
                "⚠️ Mos treyler topilmadi. Iltimos, anime uchun <b>poster (rasmi)</b> yoki asosiy faylni yuboring:", 
                parse_mode="HTML"
            )

@router.message(AdminStates.waiting_for_code)
async def process_code(message: types.Message, state: FSMContext, session: AsyncSession):
    code = message.text.strip()
    movie_service = MovieService(session)
    
    # Dublikatni tekshirish
    existing = await movie_service.get_movie_by_code(code)
    if existing:
        await message.answer(f"⚠️ <b>'{code}'</b> kodi allaqachon band (<i>{existing.title}</i>).\nIltimos boshqa kod kiriting:", parse_mode="HTML")
        return

    await state.update_data(code=code)
    await state.set_state(AdminStates.waiting_for_file)
    await message.answer("🎞 Anime uchun <b>poster (rasmi)</b> yoki asosiy faylni yuboring:", parse_mode="HTML")

@router.message(F.text == "🔙 Foydalanuvchi menyusi")
async def back_to_user(message: types.Message, state: FSMContext, session: AsyncSession):
    """Asosiy menyuga qaytish va barcha statelarni tozalash (FSM)."""
    from keyboards.general import get_main_menu
    await state.clear()
    await message.answer("🏠 Asosiy menyudasiz.", reply_markup=get_main_menu())

@router.message(AdminStates.waiting_for_file)
async def process_file(message: types.Message, state: FSMContext, session: AsyncSession):
    """Faylni qabul qilish (video, rasm, hujjat or GIF)."""
    # Buyruq yoki orqaga tugmasini tekshirish
    if message.text and (message.text.startswith("/") or message.text == "🔙 Foydalanuvchi menyusi"):
        await state.clear()
        if message.text == "/start":
            from handlers.meta import start_handler
            return await start_handler(message, session)
        from keyboards.general import get_main_menu
        return await message.answer("🏠 Asosiy menyudasiz.", reply_markup=get_main_menu())

    data = await state.get_data()
    file_id = ""
    media_type = "video"
    
    if message.video:
        file_id = message.video.file_id
        media_type = "video"
    elif message.photo:
        file_id = message.photo[-1].file_id
        media_type = "photo"
    elif message.document:
        file_id = message.document.file_id
        media_type = "document"
    elif message.animation:
        file_id = message.animation.file_id
        media_type = "video"
    else:
        await message.answer("⚠️ Iltimos, video, rasm yoki hujjat yuboring.")
        return

    movie_service = MovieService(session)
    try:
        is_series = data['content_type'] == "series"
        new_movie = await movie_service.add_movie(
            title=data['title'],
            code=data['code'],
            content_type="movie", # Hamma turi baribir movie post deb hisoblanadi
            file_id=file_id,
            media_type=media_type,
            is_series=is_series
        )
        
        if is_series:
            await state.update_data(movie_id=new_movie.id, episode_number=1)
            await state.set_state(AdminStates.waiting_for_episode_file)
            await message.answer(f"✅ Anime yaratildi (ID: {new_movie.id})\n\nEndi <b>1-qism</b> videosini yuboring:", parse_mode="HTML")
        else:
            await message.answer(f"✅ Anime muvaffaqiyatli qo'shildi!\nID: {new_movie.id}, Kod: {new_movie.code}")
            await state.clear()
    except Exception as e:
        logging.error(f"Anime qo'shishda xato: {e}")
        await message.answer(f"❌ <b>Bazaga saqlashda xatolik yuz berdi:</b>\n<code>{str(e)}</code>", parse_mode="HTML")
        await state.clear()

@router.message(AdminStates.waiting_for_episode_number)
async def process_episode_number(message: types.Message, state: FSMContext):
    # Bu handler endi ishlatilmaydi, lekin xatolar bo'lmasligi uchun saqlaymiz
    await message.answer("⚠️ Bu bo'lim avtomatlashtirildi. Iltimos, video fayl yuboring.")

@router.message(AdminStates.waiting_for_episode_file)
async def process_episode_file(message: types.Message, state: FSMContext, session: AsyncSession):
    file_id = None
    media_type = "video"
    if message.video:
        file_id = message.video.file_id
        media_type = "video"
    elif message.document:
        file_id = message.document.file_id
        media_type = "document"
    elif message.animation:
        file_id = message.animation.file_id
        media_type = "video"

    if not file_id:
        await message.answer("⚠️ Iltimos, video yoki video-fayl (document) yuboring.")
        return

    data = await state.get_data()
    movie_id = data['movie_id']
    
    movie_service = MovieService(session)
    
    async with episode_lock:
        # Navbatdagi qism raqamini bazadan olamiz ( race condition oldini olish uchun)
        count = await movie_service.get_total_episodes_count(movie_id)
        ep_no = count + 1
        
        # Agar 1-qism bo'lsa va hali poster belgilanmagan bo'lsa (treyler topilmagan bo'lsa), 
        # asosiy moviening file_id sini yangilaymiz (poster sifatida)
        if ep_no == 1:
            movie = await session.get(Movie, movie_id)
            if movie and movie.file_id == "pending":
                await movie_service.update_movie(movie_id, file_id=file_id)
            
        await movie_service.add_episode(movie_id, ep_no, file_id, media_type=media_type)
        await session.commit() # Navbatdagi count to'g'ri bo'lishi uchun commit
    
    # --- Obunachilarga xabar yuborish (Notification) ---
    movie = await session.get(Movie, movie_id)
    if movie:
        subscribers = await movie_service.get_subscribers(movie_id)
        if subscribers:
            notify_text = (
                "🎬 <b>YANGI QISM QO'SHILDI!</b>\n\n"
                f"📺 <b>Nomi:</b> {movie.title}\n"
                f"🔢 <b>Qismi:</b> {ep_no}-qism\n"
                f"🆔 <b>Kod:</b> <code>{movie.code}</code>\n\n"
                "Ko'rish uchun botga serial kodini yozing!"
            )
            
            # Xabarlarni yuborish
            for sub in subscribers:
                try:
                    # Treyler (poster) bilan birga yuboramiz
                    if movie.media_type == "photo":
                        await message.bot.send_photo(chat_id=sub.user_id, photo=movie.file_id, caption=notify_text, parse_mode="HTML")
                    elif movie.media_type == "video":
                        await message.bot.send_video(chat_id=sub.user_id, video=movie.file_id, caption=notify_text, parse_mode="HTML")
                    else:
                        await message.bot.send_message(chat_id=sub.user_id, text=notify_text, parse_mode="HTML")
                    
                    await asyncio.sleep(0.05) # Flood limit uchun kechikish
                except Exception as e:
                    logging.warning(f"Obunachi {sub.user_id} ga xabar yuborishda xato: {e}")

    next_ep = ep_no + 1
    await state.update_data(episode_number=next_ep)
    
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Yakunlash (Finish)", callback_data="finish_add")
    builder.adjust(1)
    
    try:
        await message.answer(
            f"✅ <b>{ep_no}-qism</b> muvaffaqiyatli qo'shildi!\n"
            f"<i>(Obunachilarga bildirishnomalar yuborildi)</i>", 
            reply_markup=builder.as_markup(),
            parse_mode="HTML"
        )
    except Exception as e:
        # Xabar yuborishda xato bo'lsa ham bazada saqlandi, shuning uchun shunchaki log qilamiz
        # Asosan Telegram Flood limit (Too many requests) bo'lganda shu yerga tushadi
        logging.warning(f"Qism qo'shish xabarini yuborishda xato (ep={ep_no}): {e}")

@router.callback_query(F.data == "add_more_ep")
async def add_more_ep(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    next_ep = data.get('episode_number', 0) + 1
    await state.update_data(episode_number=next_ep)
    await state.set_state(AdminStates.waiting_for_episode_file)
    await callback.message.edit_text(f"🎞 <b>{next_ep}-qism</b> videosini yuboring:", parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data == "finish_add")
async def finish_add(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("✅ Barcha qismlar saqlandi. Anime tayyor!")
    await callback.answer()

# --- Kontent Tahrirlash ---

@router.message(F.text == "🛠 Animeni tahrirlash")
async def edit_content_start(message: types.Message, state: FSMContext, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    await state.set_state(AdminStates.waiting_for_edit_code)
    await message.answer("📝 Tahrirlanadigan animening <b>kodini</b> yuboring:", parse_mode="HTML")

@router.message(AdminStates.waiting_for_edit_code)
async def process_edit_code(message: types.Message, state: FSMContext, session: AsyncSession):
    code = message.text.strip()
    movie_service = MovieService(session)
    movie = await movie_service.get_movie_by_code(code)
    
    if not movie:
        await message.answer(f"❌ '{code}' kodli anime topilmadi.")
        await state.clear()
        return

    await state.update_data(edit_movie_id=movie.id)
    builder = InlineKeyboardBuilder()
    builder.button(text="Nomi", callback_data="edit_field:title")
    builder.button(text="Janri", callback_data="edit_field:genre")
    builder.button(text="Yili", callback_data="edit_field:year")
    builder.button(text="Tavsifi", callback_data="edit_field:description")
    builder.button(text="🗑 O'chirish", callback_data=f"delete_content_init:{movie.id}")
    builder.adjust(2)
    
    await message.answer(f"🎬 <b>{movie.title}</b>\nNimani o'zgartirmoqchisiz?", reply_markup=builder.as_markup(), parse_mode="HTML")

@router.callback_query(F.data.startswith("edit_field:"))
async def process_edit_field(callback: types.CallbackQuery, state: FSMContext):
    field = callback.data.split(":")[1]
    await state.update_data(edit_field=field)
    await state.set_state(AdminStates.waiting_for_new_value)
    await callback.message.edit_text(f"✍️ Yangi <b>{field}</b> qiymatini yuboring:", parse_mode="HTML")
    await callback.answer()

@router.message(AdminStates.waiting_for_new_value)
async def save_edit_value(message: types.Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    movie_id = data['edit_movie_id']
    field = data['edit_field']
    val = message.text.strip()
    
    movie_service = MovieService(session)
    await movie_service.update_movie(movie_id, **{field: val})
    
    await message.answer(f"✅ Ma'lumot yangilandi: <b>{field}</b>", parse_mode="HTML")
    await state.clear()

# --- Kontentni O'chirish (Edit Menyudan) ---

@router.callback_query(F.data.startswith("delete_content_init:"))
async def delete_content_init(callback: types.CallbackQuery, session: AsyncSession):
    movie_id = int(callback.data.split(":")[1])
    movie = await session.get(Movie, movie_id)
    if not movie:
        await callback.answer("❌ Kino topilmadi.")
        return
        
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Ha, o'chirish", callback_data=f"delete_content_final:{movie_id}")
    builder.button(text="❌ Yo'q, bekor qilish", callback_data=f"cancel_edit")
    builder.adjust(1)
    
    await callback.message.edit_text(
        f"❓ <b>{movie.title}</b> (Kod: {movie.code}) ni o'chirishni tasdiqlaysizmi?",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data.startswith("delete_content_final:"))
async def delete_content_final(callback: types.CallbackQuery, session: AsyncSession):
    movie_id = int(callback.data.split(":")[1])
    movie = await session.get(Movie, movie_id)
    
    if movie:
        code = movie.code
        await session.delete(movie)
        await session.commit()
        await callback.message.edit_text(f"✅ Anime muvaffaqiyatli o'chirildi (Kod: {code}).")
    else:
        await callback.message.edit_text("❌ Anime allaqachon o'chirilgan yoki topilmadi.")
    
    await callback.answer()

# --- Reklama Yuborish ---

@router.message(F.text == "📢 Reklama yuborish")
async def broadcast_start(message: types.Message, state: FSMContext, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    await state.set_state(AdminStates.waiting_for_broadcast_message)
    await message.answer("📢 Reklama xabarini yuboring (rasm, video, matn bo'lishi mumkin):")

@router.message(AdminStates.waiting_for_broadcast_message)
async def confirm_broadcast(message: types.Message, state: FSMContext):
    await state.update_data(broadcast_msg_id=message.message_id)
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tasdiqlash", callback_data="broadcast_confirm:yes")
    builder.button(text="❌ Bekor qilish", callback_data="broadcast_confirm:no")
    await message.answer("Ushbu xabarni hamma foydalanuvchilarga yuborishni tasdiqlaysizmi?", reply_markup=builder.as_markup())

@router.callback_query(F.data.startswith("broadcast_confirm:"))
async def process_broadcast(callback: types.CallbackQuery, state: FSMContext, session: AsyncSession):
    confirm = callback.data.split(":")[1]
    if confirm == "no":
        await callback.message.edit_text("❌ Reklama bekor qilindi.")
        await state.clear()
        return

    data = await state.get_data()
    msg_id = data['broadcast_msg_id']
    user_service = UserService(session)
    user_ids = await user_service.get_all_user_ids()
    
    await callback.message.edit_text(f"⏳ Reklama {len(user_ids)} kishiga yuborish boshlandi...")
    
    count = 0
    for uid in user_ids:
        try:
            await callback.bot.copy_message(chat_id=uid, from_chat_id=callback.from_user.id, message_id=msg_id)
            count += 1
            await asyncio.sleep(0.05) # Flood control
        except:
            continue
            
    await callback.message.answer(f"✅ Reklama {count} kishiga muvaffaqiyatli yuborildi.")
    await state.clear()

# --- Statistika Callbacks ---

@router.callback_query(F.data == "stats_hourly")
async def hourly_stats(callback: types.CallbackQuery, session: AsyncSession):
    stats_service = StatsService(session)
    data = await stats_service.get_hourly_activity()
    text = "<b>🕒 Oxirgi 24 soatlik faollik:</b>\n\n"
    if not data:
        text += "Ma'lumot yo'q."
    else:
        for row in data:
            # PostgreSQL da row ob'ekt, SQLite da tuple bo'lishi mumkin
            h, c = (row.hour, row.count) if hasattr(row, 'hour') else (row[0], row[1])
            text += f"⏰ {int(h):02d}:00 — {c} marta\n"
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data == "stats_weekly_top")
async def weekly_top_stats(callback: types.CallbackQuery, session: AsyncSession):
    stats_service = StatsService(session)
    movies = await stats_service.get_weekly_top_movies()
    text = "<b>📅 Haftalik TOP-5 kinolar:</b>\n\n"
    if not movies:
        text += "Ma'lumot yo'q."
    else:
        for i, m in enumerate(movies, 1):
            # SQLAlchemy result row handling
            movie = m[0]
            views = m[1]
            text += f"{i}. {movie.title} — {views} marta\n"
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()

# --- Orqaga ---

# Handler yuqoriga ko'chirildi (priority uchun)

# --- Kanallar Sozlamalari ---

@router.message(F.text == "📣 Kanallar")
async def channels_settings(message: types.Message, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    setting_service = SettingService(session)
    trailer = await setting_service.get_setting("trailer_channel", "Sozlanmagan")
    movie = await setting_service.get_setting("movie_channel", "Sozlanmagan")
    
    text = (
        "<b>📣 Kanal sozlamalari:</b>\n\n"
        f"🎬 <b>Kino:</b> <code>{movie}</code>\n"
        f"🎞 <b>Treyler:</b> <code>{trailer}</code>\n\n"
        "O'zgartirmoqchi bo'lgan kanalni tanlang:"
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="🎬 Kino kanali", callback_data="set_ch:movie_channel")
    builder.button(text="🎞 Treyler kanali", callback_data="set_ch:trailer_channel")
    builder.adjust(1)
    await message.answer(text, reply_markup=builder.as_markup(), parse_mode="HTML")

@router.callback_query(F.data.startswith("set_ch:"))
async def process_set_channel(callback: types.CallbackQuery, state: FSMContext):
    channel_key = callback.data.split(":")[1]
    await state.update_data(channel_key=channel_key)
    await state.set_state(AdminStates.waiting_for_channel_value)
    
    names = {"movie_channel": "🎬 Kino kanali", "trailer_channel": "🎞 Treyler kanali"}
    
    text = (
        f"✍️ <b>{names[channel_key]}</b> uchun yangi qiymatni kiriting.\n\n"
        "💡 <b>ID-ni qanday olish mumkin?</b>\n"
        "1. Kanalizdan xabarni @userinfobot-ga yuboring.\n"
        "2. Yoki uning @username'ini kiriting.\n\n"
        "<b>Format:</b> <code>ID|LINK</code> yoki <code>@username|LINK</code>"
    )
    
    builder = InlineKeyboardBuilder()
    builder.button(text="🗑 Sozlamani o'chirish", callback_data=f"clear_ch:{channel_key}")
    builder.button(text="❌ Bekor qilish", callback_data="cancel_edit")
    builder.adjust(1)
    
    await callback.message.edit_text(text, reply_markup=builder.as_markup(), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data.startswith("clear_ch:"))
async def clear_channel_setting(callback: types.CallbackQuery, session: AsyncSession):
    key = callback.data.split(":")[1]
    setting_service = SettingService(session)
    await setting_service.set_setting(key, "")
    await callback.message.edit_text(f"✅ <b>{key}</b> sozlamasi muvaffaqiyatli tozalandi.", parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data == "cancel_edit")
async def cancel_edit(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Tahrirlash bekor qilindi.")
    await callback.answer()

@router.message(AdminStates.waiting_for_channel_value)
async def save_channel_setting(message: types.Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    key = data['channel_key']
    val = message.text.strip()
    
    if "|" not in val and not (val.startswith("-100") or val.startswith("@")):
        await message.answer("⚠️ Noto'g'ri format. Iltimos, <code>ID|LINK</code> yoki <code>@username|LINK</code> formatida yuboring.", parse_mode="HTML")
        return

    setting_service = SettingService(session)
    await setting_service.set_setting(key, val)
    await message.answer(f"✅ Sozlama muvaffaqiyatli saqlandi: <b>{key}</b>", parse_mode="HTML")
    await state.clear()

# --- Majburiy obuna ---

@router.message(F.text == "📢 Majburiy obuna")
async def mandatory_subs_manager(message: types.Message, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    
    stmt = select(AdChannel)
    res = await session.execute(stmt)
    channels = res.scalars().all()
    
    text = "<b>📢 Majburiy obuna kanallari:</b>\n\n"
    if not channels:
        text += "Hozircha kanallar yo'q."
    else:
        for i, ch in enumerate(channels, 1):
            text += f"{i}. <code>{ch.channel_id}</code>\n🔗 {ch.link}\n\n"
            
    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Kanal qo'shish", callback_data="add_ad_channel")
    if channels:
        builder.button(text="🗑 Kanalni o'chirish", callback_data="del_ad_channel")
    builder.adjust(1)
    await message.answer(text, reply_markup=builder.as_markup(), parse_mode="HTML")

@router.callback_query(F.data == "add_ad_channel")
async def add_ad_channel_start(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_ad_channel_id)
    text = (
        "🆔 Kanal <b>ID</b> sini yuboring (-100...) yoki uning <b>@username</b>ini.\n\n"
        "💡 ID-ni olish uchun kanaldan xabarni @userinfobot-ga yuboring."
    )
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()

@router.message(AdminStates.waiting_for_ad_channel_id)
async def process_ad_channel_id(message: types.Message, state: FSMContext):
    ch_id_str = message.text.strip()
    # ID yoki @username ekanligini tekshirish
    if not (ch_id_str.startswith("-100") or ch_id_str.startswith("@")):
        await message.answer("⚠️ Iltimos, kanal ID'sini (-100- bilan boshlanadigan) yoki @username'ini yuboring.")
        return
        
    await state.update_data(ad_channel_id=ch_id_str)
    await state.set_state(AdminStates.waiting_for_ad_channel_link)
    await message.answer("🔗 Kanal <b>linkini</b> yuboring (https://t.me/...):", parse_mode="HTML")

@router.message(AdminStates.waiting_for_ad_channel_link)
async def process_ad_channel_link(message: types.Message, state: FSMContext, session: AsyncSession):
    link = message.text.strip()
    if not link.startswith("http"):
        await message.answer("⚠️ Iltimos, haqiqiy havola (link) yuboring (https://...).")
        return
        
    data = await state.get_data()
    try:
        session.add(AdChannel(channel_id=data['ad_channel_id'], link=link))
        await session.commit()
        await message.answer("✅ Majburiy obuna kanali muvaffaqiyatli qo'shildi!")
    except Exception as e:
        await session.rollback()
        await message.answer(f"❌ <b>Xatolik yuz berdi:</b>\nUshbu kanal allaqachon mavjud bo'lishi mumkin.", parse_mode="HTML")
        
    await state.clear()

@router.callback_query(F.data == "del_ad_channel")
async def del_ad_channel_list(callback: types.CallbackQuery, session: AsyncSession):
    res = await session.execute(select(AdChannel))
    channels = res.scalars().all()
    builder = InlineKeyboardBuilder()
    for ch in channels:
        builder.button(text=f"🗑 {ch.channel_id}", callback_data=f"del_ad_confirm:{ch.id}")
    builder.adjust(1)
    await callback.message.edit_text("O'chiriladigan kanalni tanlang:", reply_markup=builder.as_markup())
    await callback.answer()

@router.callback_query(F.data.startswith("del_ad_confirm:"))
async def process_del_confirm(callback: types.CallbackQuery, session: AsyncSession):
    ch_id = int(callback.data.split(":")[1])
    await session.execute(delete(AdChannel).where(AdChannel.id == ch_id))
    await session.commit()
    await callback.message.edit_text("✅ Kanal o'chirildi.")
    await callback.answer()

# --- Murojaatlar ---

@router.message(F.text == "📨 Murojaatlar")
async def list_tickets(message: types.Message, session: AsyncSession):
    user_service = UserService(session)
    if not await user_service.is_admin(message.from_user.id): return
    
    stmt = select(SupportTicket).where(SupportTicket.status == "open").order_by(SupportTicket.created_at.desc())
    res = await session.execute(stmt)
    tickets = res.scalars().all()
    
    if not tickets:
        await message.answer("✅ Hozircha yangi murojaatlar yo'q.")
        return
        
    for t in tickets:
        builder = InlineKeyboardBuilder()
        builder.button(text="✍️ Javob berish", callback_data=f"reply_ticket:{t.id}")
        builder.button(text="❌ Yopish", callback_data=f"close_ticket:{t.id}")
        builder.adjust(2)
        
        await message.answer(
            f"📨 <b>Murojaat #{t.id}</b>\nKimdan: <code>{t.user_id}</code>\n\n<b>Xabar:</b> {t.message}",
            reply_markup=builder.as_markup(),
            parse_mode="HTML"
        )

@router.callback_query(F.data.startswith("reply_ticket:"))
async def reply_ticket_start(callback: types.CallbackQuery, state: FSMContext):
    ticket_id = int(callback.data.split(":")[1])
    await state.update_data(reply_ticket_id=ticket_id)
    await state.set_state(AdminStates.waiting_for_reply_text)
    await callback.message.answer(f"✍️ <b>#{ticket_id}</b>-murojaat uchun javobingizni yozing:", parse_mode="HTML")
    await callback.answer()

@router.message(AdminStates.waiting_for_reply_text)
async def process_reply_text(message: types.Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    ticket_id = data['reply_ticket_id']
    text = message.text.strip()
    
    ticket = await session.get(SupportTicket, ticket_id)
    if ticket:
        ticket.answer = text
        ticket.status = "closed"
        await session.commit()
        
        # Foydalanuvchiga yuborish
        try:
            await message.bot.send_message(
                ticket.user_id,
                f"📨 <b>Admin murojaatingizga javob berdi!</b>\n\n<b>Sizning xabaringiz:</b> {ticket.message}\n\n<b>Admin javobi:</b> {text}",
                parse_mode="HTML"
            )
            await message.answer(f"✅ Javob yuborildi (Ticket #{ticket_id})")
        except Exception as e:
            await message.answer(f"❌ Foydalanuvchiga yuborishda xato: {e}")
            
    await state.clear()

@router.callback_query(F.data.startswith("close_ticket:"))
async def close_ticket(callback: types.CallbackQuery, session: AsyncSession):
    ticket_id = int(callback.data.split(":")[1])
    ticket = await session.get(SupportTicket, ticket_id)
    if ticket:
        ticket.status = "closed"
        await session.commit()
        await callback.message.edit_text(f"❌ Murojaat #{ticket_id} yopildi.")
    await callback.answer()
