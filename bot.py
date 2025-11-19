# bot.py — Telegram bot (корзина, карточки с file_id, админ-панель, storage)
# Требования: aiogram, python-dotenv
# Запуск: python bot.py

import os
import json
import html
import asyncio
from typing import Dict, List, Any
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder
from dotenv import load_dotenv

# ---------------- CONFIG ----------------
load_dotenv("123.env")  # файл, где у тебя TOKEN и ADMIN_GROUP_ID

TOKEN = os.getenv("TOKEN")
ADMIN_GROUP_ID = os.getenv("ADMIN_GROUP_ID")  # строка вида '-100...'
STORAGE_FILE = "storage.json"

# администраторы (можно менять)
ADMINS = {
    5301082618,
    6252245909,
    5111175047,
    6351530267,
    7237228038
}

if not TOKEN or not ADMIN_GROUP_ID:
    raise SystemExit("ERROR: set TOKEN and ADMIN_GROUP_ID in 123.env")

try:
    ADMIN_CHAT_ID = int(ADMIN_GROUP_ID)
except:
    ADMIN_CHAT_ID = None

bot = Bot(token=TOKEN)
dp = Dispatcher()

# ---------------- HELPERS ----------------
def esc(text: Any) -> str:
    if text is None:
        return ""
    return html.escape(str(text))

def save_storage():
    try:
        payload = {
            "CARTS": CARTS,
            "PRODUCTS": PRODUCTS,
            "ORDERS": ORDERS,
            "ORDER_COUNTER": ORDER_COUNTER
        }
        with open(STORAGE_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("save_storage error:", e)

def load_storage():
    global CARTS, PRODUCTS, ORDERS, ORDER_COUNTER
    if not os.path.exists(STORAGE_FILE):
        return
    try:
        with open(STORAGE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        CARTS = {int(k): v for k, v in data.get("CARTS", {}).items()}
        # PRODUCTS may be dict with string keys
        PRODUCTS = data.get("PRODUCTS", PRODUCTS)
        ORDERS = {int(k): v for k, v in data.get("ORDERS", {}).items()}
        ORDER_COUNTER = int(data.get("ORDER_COUNTER", ORDER_COUNTER))
        print("Storage loaded - carts:", len(CARTS), "products:", len(PRODUCTS), "orders:", len(ORDERS))
    except Exception as e:
        print("load_storage error:", e)

# ---------------- DATA (начальные товары) ----------------
# Твои file_id'ы уже вставлены здесь
PRODUCTS: Dict[str, Dict[str, Any]] = {
    "Карбонара": {
        "price": 700,
        "weight": 1.5,
        "photo": "AgACAgIAAxkBAAEE6UNpHjAO_2k9W2jKwPS6gpmc_pu8jwACWA5rG0jR8Uid4FMdkFQgdAEAAwIAA3gAAzYE",
        "description": "Паста с беконом, сливочным соусом и сыром пармезан."
    },
    "Суп": {
        "price": 500,
        "weight": 0.8,
        "photo": "AgACAgIAAxkBAAEE6UdpHjARFTX61duyFJreG9hRRQQWoAACWQ5rG0jR8UghWB6Q2l_vxQEAAwIAA3gAAzYE",
        "description": "Тёплый, вкусный, сытный супчик."
    },
    "Каша из опилок": {
        "price": 400,
        "weight": 1.0,
        "photo": "AgACAgIAAxkBAAEE6UhpHjATCYolxKbJ3xXAR0DWwV9LVgACWg5rG0jR8UhYErjXzFNBxAEAAwIAA3gAAzYE",
        "description": "Диетическое блюдо для тех, кто не сдаётся."
    }
}

# ---------------- STORAGE ----------------
CARTS: Dict[int, List[Dict[str, Any]]] = {}   # user_id -> list of {"name","qty","price"}
ORDERS: Dict[int, Dict[str, Any]] = {}        # order_id -> order dict
ORDER_COUNTER = 0

# ---------------- FSM ----------------
class OrderFSM(StatesGroup):
    choosing_item = State()
    choosing_address = State()
    choosing_payment = State()

# ---------------- KEYBOARDS ----------------
def main_menu_kb():
    kb = ReplyKeyboardBuilder()
    kb.button(text="🍽 Меню")
    kb.button(text="🛒 Корзина")
    kb.adjust(2)
    return kb.as_markup(resize_keyboard=True)

def products_kb():
    kb = ReplyKeyboardBuilder()
    for name in PRODUCTS.keys():
        kb.button(text=name)
    kb.button(text="⬅ Главное меню")
    kb.adjust(2)
    return kb.as_markup(resize_keyboard=True)

def cart_kb():
    kb = ReplyKeyboardBuilder()
    kb.button(text="Оформить заказ")
    kb.button(text="Очистить корзину")
    kb.button(text="⬅ Назад в меню")
    kb.adjust(2)
    return kb.as_markup(resize_keyboard=True)

def payment_kb():
    kb = ReplyKeyboardBuilder()
    kb.button(text="Наличными")
    kb.button(text="Переводом")
    kb.button(text="⬅ Отмена")
    kb.adjust(2)
    return kb.as_markup(resize_keyboard=True)

# Inline keyboard for admin actions per order
def admin_order_inline(order_id: int):
    kb = InlineKeyboardBuilder()
    kb.button(text="Заказ собран", callback_data=f"order:{order_id}:Собран")
    kb.button(text="Курьер в пути", callback_data=f"order:{order_id}:Курьер")
    kb.button(text="Готов к выдаче", callback_data=f"order:{order_id}:Готов")
    kb.button(text="Отменён", callback_data=f"order:{order_id}:Отменён")
    kb.button(text="Удалить заказ", callback_data=f"order:{order_id}:Удалить")
    kb.adjust(2)
    return kb.as_markup()

# ---------------- CART HELPERS ----------------
def add_to_cart(user_id: int, name: str, qty: int = 1):
    cart = CARTS.setdefault(user_id, [])
    for it in cart:
        if it["name"] == name:
            it["qty"] += qty
            return
    cart.append({"name": name, "qty": qty, "price": PRODUCTS[name]["price"]})

def remove_from_cart_index(user_id: int, index: int):
    cart = CARTS.get(user_id, [])
    if 0 <= index < len(cart):
        cart.pop(index)
    if not cart:
        CARTS.pop(user_id, None)

def clear_cart(user_id: int):
    CARTS.pop(user_id, None)

def render_cart_text(user_id: int) -> str:
    cart = CARTS.get(user_id, [])
    if not cart:
        return "🛒 Ваша корзина пуста."
    lines = ["🛒 <b>Ваша корзина:</b>\n"]
    total = 0
    for i, it in enumerate(cart, start=1):
        price = it["price"]
        qty = it["qty"]
        lines.append(f"{i}. {esc(it['name'])} — {qty} × {price}₽ = {qty*price}₽")
        total += qty*price
    lines.append(f"\n<b>Итого:</b> {total} ₽")
    return "\n".join(lines)

# ---------------- HANDLERS ----------------

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("Привет! Я принимаю заказы. Выбирай:", reply_markup=main_menu_kb())

# Open products menu
@dp.message(F.text == "🍽 Меню")
async def open_menu(message: types.Message, state: FSMContext):
    await message.answer("Выберите блюдо:", reply_markup=products_kb())
    await state.set_state(OrderFSM.choosing_item)

# ---------------- CART BUTTONS: MUST BE BEFORE choosing_item handler ----------------
@dp.message(F.text == "🛒 Корзина")
async def cmd_open_cart(message: types.Message):
    await message.answer(render_cart_text(message.from_user.id), reply_markup=cart_kb())

@dp.message(F.text == "Оформить заказ")
async def cmd_checkout_start(message: types.Message, state: FSMContext):
    cart = CARTS.get(message.from_user.id, [])
    if not cart:
        await message.answer("Корзина пуста.")
        return
    await message.answer("Введите адрес доставки (улица, дом, квартира):")
    await state.set_state(OrderFSM.choosing_address)

@dp.message(F.text == "Очистить корзину")
async def cmd_clear_cart(message: types.Message):
    clear_cart(message.from_user.id)
    save_storage()
    await message.answer("Корзина очищена.", reply_markup=main_menu_kb())

@dp.message(F.text == "⬅ Назад в меню")
async def cmd_back_to_menu(message: types.Message):
    await message.answer("Возвращаемся в меню:", reply_markup=products_kb())
    # remain in choosing_item state or set
    # no state change required here

# ---------------- selecting item (state choosing_item) ----------------
@dp.message(OrderFSM.choosing_item)
async def handler_select_item(message: types.Message, state: FSMContext):
    name = message.text.strip()
    if name == "⬅ Главное меню" or name == "⬅ Назад":
        await message.answer("Главное меню:", reply_markup=main_menu_kb())
        await state.clear()
        return
    if name not in PRODUCTS:
        await message.answer("Пожалуйста, выберите блюдо кнопкой меню.")
        return

    prod = PRODUCTS[name]
    # send photo by file_id (works if bot has that file_id)
    try:
        await message.answer_photo(photo=prod["photo"],
                                   caption=(f"<b>{esc(name)}</b>\n\n{esc(prod['description'])}\n\n"
                                            f"Цена: <b>{prod['price']}₽</b>\nВес: <b>{prod['weight']} кг</b>"),
                                   parse_mode="HTML")
    except Exception:
        # fallback to URL if necessary (not used here)
        await message.answer(f"{name}\n{prod['description']}\nЦена: {prod['price']}₽")

    # Add default 1 portion to cart (user can add more by selecting again)
    add_to_cart(message.from_user.id, name, qty=1)
    save_storage()
    await message.answer(f"Добавлено в корзину: {name}", reply_markup=products_kb())

# ---------------- address -> payment -> finalize order ----------------
@dp.message(OrderFSM.choosing_address)
async def handler_address(message: types.Message, state: FSMContext):
    await state.update_data(address=message.text.strip())
    await message.answer("Выберите способ оплаты:", reply_markup=payment_kb())
    await state.set_state(OrderFSM.choosing_payment)

@dp.message(OrderFSM.choosing_payment)
async def handler_payment(message: types.Message, state: FSMContext):
    pay = message.text.strip().lower()
    if pay not in ("наличными", "переводом"):
        await message.answer("Пожалуйста, выберите способ оплаты кнопкой.")
        return

    data = await state.get_data()
    address = data.get("address", "не указан")
    user_id = message.from_user.id
    cart = CARTS.get(user_id, [])
    if not cart:
        await message.answer("Ваша корзина пуста. Повторите заказ.", reply_markup=main_menu_kb())
        await state.clear()
        return

    total = sum(it["qty"] * it["price"] for it in cart)

    # create order
    global ORDER_COUNTER
    ORDER_COUNTER += 1
    order_id = ORDER_COUNTER
    ORDERS[order_id] = {
        "user_id": user_id,
        "items": cart.copy(),
        "address": address,
        "payment": pay,
        "total": total,
        "status": "Принят"
    }
    save_storage()

    # clear cart
    clear_cart(user_id)
    save_storage()

    # prepare admin_text (HTML escaped)
    items_lines = []
    for it in ORDERS[order_id]["items"]:
        items_lines.append(f"{esc(it['name'])} — {it['qty']} × {it['price']}₽ = {it['qty']*it['price']}₽")
    items_text = "\n".join(items_lines)
    admin_text = (
        f"<b>🆕 Новый заказ #{order_id}</b>\n\n"
        f"{items_text}\n\n"
        f"Итого: <b>{total}₽</b>\n"
        f"📍 Адрес: {esc(address)}\n"
        f"💳 Оплата: {esc(pay)}\n"
        f"👤 Клиент: @{esc(message.from_user.username or 'без_ника')} (id: {user_id})"
    )

    # send to admin group only (as requested)
    if ADMIN_CHAT_ID:
        try:
            await bot.send_message(ADMIN_CHAT_ID, admin_text, parse_mode="HTML",
                                   reply_markup=admin_order_inline(order_id))
        except Exception as e:
            print("Error sending order to admin group:", e)

    await message.answer(f"✅ Заказ #{order_id} оформлен! Общая сумма: {total}₽\nСпасибо!", reply_markup=main_menu_kb())
    await state.clear()

# ---------------- admin panel (hidden menu) ----------------
@dp.message(Command("admin"))
async def cmd_admin_panel(message: types.Message):
    # only admins can open
    if message.from_user.id not in ADMINS and str(message.chat.id) != str(ADMIN_GROUP_ID):
        return
    # admin menu with inline buttons
    kb = InlineKeyboardBuilder()
    kb.button(text="Список заказов", callback_data="adm:orders")
    kb.button(text="Управление товарами", callback_data="adm:products")
    kb.button(text="Экспорт orders.json", callback_data="adm:export_orders")
    kb.adjust(1)
    await message.answer("Админ-панель:", reply_markup=kb.as_markup())

# callback for admin menu
@dp.callback_query(F.data.startswith("adm:"))
async def cb_admin_menu(query: types.CallbackQuery):
    if query.from_user.id not in ADMINS and str(query.message.chat.id) != str(ADMIN_GROUP_ID):
        await query.answer("Нет доступа", show_alert=True)
        return

    _, action = query.data.split(":", 1)
    if action == "orders":
        # list orders
        if not ORDERS:
            await query.message.answer("Нет заказов.")
            await query.answer()
            return
        lines = []
        for oid, od in ORDERS.items():
            lines.append(f"#{oid}: {od['total']}₽, статус: {esc(od['status'])}, user_id: {od['user_id']}")
        await query.message.answer("\n".join(lines))
        await query.answer()
    elif action == "products":
        # show products and instructions how to add/remove
        text = "Товары (текущие):\n"
        for name, p in PRODUCTS.items():
            text += f"• {esc(name)} — {p['price']}₽, {p['weight']} кг\n"
        text += ("\n\nКоманды для управления товарами (в личку боту или в админ-группу):\n"
                 "/add_product Название|цена|вес|photo_file_id\n"
                 "/remove_product Название\n"
                 "/list_products\n")
        await query.message.answer(text)
        await query.answer()
    elif action == "export_orders":
        # export to file and send
        p = "orders_export.json"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(ORDERS, f, ensure_ascii=False, indent=2)
        await query.message.answer_document(types.InputFile(p))
        await query.answer()

# Admin commands for managing products
@dp.message(Command("add_product"))
async def cmd_add_product(message: types.Message):
    if message.from_user.id not in ADMINS and str(message.chat.id) != str(ADMIN_GROUP_ID):
        return
    # format: /add_product Название|цена|вес|photo_file_id
    payload = message.get_args()
    if not payload:
        await message.answer("Формат: /add_product Название|цена|вес|photo_file_id")
        return
    try:
        name, price, weight, photo = [p.strip() for p in payload.split("|", 3)]
        price = int(price)
        weight = float(weight.replace(",", "."))
    except Exception:
        await message.answer("Неверный формат. Пример:\n/add_product Пицца|550|0.7|<file_id>")
        return
    PRODUCTS[name] = {"price": price, "weight": weight, "photo": photo, "description": "Описание отсутствует"}
    save_storage()
    await message.answer(f"Товар '{name}' добавлен.")

@dp.message(Command("remove_product"))
async def cmd_remove_product(message: types.Message):
    if message.from_user.id not in ADMINS and str(message.chat.id) != str(ADMIN_GROUP_ID):
        return
    name = message.get_args()
    if not name:
        await message.answer("Формат: /remove_product Название")
        return
    if name in PRODUCTS:
        del PRODUCTS[name]
        save_storage()
        await message.answer(f"Товар '{name}' удалён.")
    else:
        await message.answer("Товар не найден.")

@dp.message(Command("list_products"))
async def cmd_list_products(message: types.Message):
    if message.from_user.id not in ADMINS and str(message.chat.id) != str(ADMIN_GROUP_ID):
        return
    if not PRODUCTS:
        await message.answer("Нет товаров.")
        return
    text = "Товары:\n"
    for name, p in PRODUCTS.items():
        text += f"• {esc(name)} — {p['price']}₽, {p['weight']} кг\n"
    await message.answer(text)

# Admin inline callbacks for order status changes
@dp.callback_query(F.data.startswith("order:"))
async def cb_order_action(query: types.CallbackQuery):
    # data: order:ORDERID:ACTION
    try:
        _, order_id_str, action = query.data.split(":", 2)
        order_id = int(order_id_str)
    except Exception:
        await query.answer("Неверные данные")
        return

    if query.from_user.id not in ADMINS and str(query.message.chat.id) != str(ADMIN_GROUP_ID):
        await query.answer("Нет доступа", show_alert=True)
        return

    if order_id not in ORDERS:
        await query.answer("Заказ не найден")
        return

    if action == "Удалить":
        del ORDERS[order_id]
        save_storage()
        await query.answer("Заказ удалён")
        try:
            await query.message.edit_text(query.message.text + f"\n\n✅ Заказ {order_id} удалён")
        except:
            pass
        return

    ORDERS[order_id]["status"] = action
    save_storage()

    user_id = ORDERS[order_id]["user_id"]
    # notify client
    try:
        await bot.send_message(user_id, f"🔔 Обновление статуса заказа #{order_id}:\n{esc(action)}")
    except Exception:
        # если не удалось — просто логируем
        print("Не удалось уведомить пользователя", user_id)

    await query.answer("Статус обновлён")
    try:
        await query.message.edit_text(query.message.text + f"\n\n✅ Статус: {esc(action)}", parse_mode="HTML")
    except:
        pass

# Some small admin utilities
@dp.message(Command("orders"))
async def cmd_admin_orders(message: types.Message):
    if message.from_user.id not in ADMINS and str(message.chat.id) != str(ADMIN_GROUP_ID):
        return
    if not ORDERS:
        await message.answer("Нет заказов.")
        return
    for oid, od in ORDERS.items():
        items_desc = "\n".join([f"{it['name']} × {it['qty']} = {it['qty']*it['price']}₽" for it in od['items']])
        await message.answer(f"#{oid} — {od['total']}₽, статус: {od['status']}\n{items_desc}\nАдрес: {esc(od['address'])}",
                             reply_markup=admin_order_inline(oid))

# get file_id helper: send a photo to bot then reply: /fileid (not implemented as command; simple F.photo handler)
@dp.message(F.photo)
async def get_file_id_handler(message: types.Message):
    file_id = message.photo[-1].file_id
    await message.reply(f"file_id:\n<code>{file_id}</code>", parse_mode="HTML")

# ---------------- BOOT ----------------
async def main():
    load_storage()
    print(">>> Bot started. Storage loaded.")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
