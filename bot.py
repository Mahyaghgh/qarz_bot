import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
import sqlite3
import os
from datetime import datetime, timedelta

# --------------------------------------
# تنظیمات اولیه
# --------------------------------------
BOT_NAME = "ربات قرض‌الحسنه برکت"
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_PATH = "barkat.db"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --------------------------------------
# اتصال دیتابیس
# --------------------------------------

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            phone TEXT,
            registered INTEGER DEFAULT 0
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS loans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount INTEGER,
            months INTEGER,
            status TEXT,
            created_at TEXT,
            FOREIGN KEY(user_id) REFERENCES users(user_id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS installments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            loan_id INTEGER,
            amount INTEGER,
            due_date TEXT,
            paid INTEGER DEFAULT 0,
            paid_at TEXT,
            receipt_path TEXT,
            FOREIGN KEY(loan_id) REFERENCES loans(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT,
            amount INTEGER,
            description TEXT,
            created_at TEXT
        )
    """)

    conn.commit()
    conn.close()

# --------------------------------------
# شروع ربات
# --------------------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.first_name

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("SELECT registered FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()

    if not row:
        c.execute("INSERT INTO users (user_id, full_name) VALUES (?, ?)", (user_id, username))
        conn.commit()

    registered = row[0] if row else 0

    if not registered:
        await update.message.reply_text(
            "👋 کاربر گرامی، برای استفاده از خدمات قرض‌الحسنه برکت لازم است فرآیند ثبت‌نام را تکمیل کنید.
"
            "لطفاً نام کامل خود را ارسال نمایید."
        )
        context.user_data['register_step'] = 'name'
    else:
        await update.message.reply_text(
            f"به {BOT_NAME} خوش آمدید. لطفاً از منوی زیر انتخاب نمایید:",
            reply_markup=main_menu()
        )

    conn.close()

# --------------------------------------
# منوی اصلی
# --------------------------------------
def main_menu():
    keyboard = [
        [InlineKeyboardButton("درخواست وام", callback_data="request_loan")],
        [InlineKeyboardButton("وضعیت وام من", callback_data="loan_status")],
        [InlineKeyboardButton("پرداخت قسط", callback_data="pay_installment")],
        [InlineKeyboardButton("پرسش‌های متداول", callback_data="faq")]
    ]
    return InlineKeyboardMarkup(keyboard)
# --------------------------------------
# ادامه فرآیند ثبت‌نام
# --------------------------------------
async def handle_registration(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    step = context.user_data.get('register_step')

    if step == 'name':
        c.execute("UPDATE users SET full_name=? WHERE user_id=?", (text, user_id))
        conn.commit()
        context.user_data['register_step'] = 'phone'
        await update.message.reply_text("لطفاً شماره تماس خود را ارسال نمایید:")

    elif step == 'phone':
        if not text.isdigit():
            await update.message.reply_text("شماره تماس باید فقط شامل ارقام باشد. دوباره ارسال کنید.")
            return

        c.execute("UPDATE users SET phone=?, registered=1 WHERE user_id=?", (text, user_id))
        conn.commit()
        context.user_data.pop('register_step', None)

        await update.message.reply_text(
            "ثبت‌نام شما با موفقیت تکمیل شد. اکنون می‌توانید از خدمات صندوق استفاده نمایید.",
        )
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب نمایید:",
            reply_markup=main_menu()
        )

    conn.close()

# --------------------------------------
# درخواست وام
# --------------------------------------
async def request_loan_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "لطفاً مبلغ وام مورد نظر خود را به تومان وارد نمایید:")
    context.user_data['loan_step'] = 'amount'

async def handle_loan_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text

    step = context.user_data.get('loan_step')
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    if step == 'amount':
        if not text.isdigit():
            await update.message.reply_text("مبلغ باید فقط شامل ارقام باشد.")
            return

        context.user_data['loan_amount'] = int(text)
        context.user_data['loan_step'] = 'months'
        await update.message.reply_text("مدت بازپرداخت (به ماه) را وارد نمایید:")

    elif step == 'months':
        if not text.isdigit():
            await update.message.reply_text("مدت باید فقط شامل ارقام باشد.")
            return

        months = int(text)
        amount = context.user_data['loan_amount']

        c.execute(
            "INSERT INTO loans (user_id, amount, months, status, created_at) VALUES (?, ?, ?, 'در انتظار بررسی', ?)",
            (user_id, amount, months, datetime.now().isoformat())
        )
        conn.commit()
        context.user_data.pop('loan_step', None)

        await update.message.reply_text(
            "درخواست وام شما با موفقیت ثبت شد و در انتظار بررسی مدیر می‌باشد.")

    conn.close()

# --------------------------------------
# نمایش وضعیت وام
# --------------------------------------
async def loan_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, amount, months, status FROM loans WHERE user_id=? ORDER BY id DESC LIMIT 1", (user_id,))
    loan = c.fetchone()

    if not loan:
        await query.edit_message_text("شما تاکنون درخواستی برای وام ثبت نکرده‌اید.")
        conn.close()
        return

    loan_id, amount, months, status = loan

    c.execute("SELECT COUNT(*) FROM installments WHERE loan_id=? AND paid=1", (loan_id,))
    paid_count = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM installments WHERE loan_id=?", (loan_id,))
    total_count = c.fetchone()[0]

    conn.close()

    text = (
        f"📌 **وضعیت آخرین وام ثبت‌شده:**
"
        f"مبلغ وام: {amount:,} تومان
"
        f"مدت بازپرداخت: {months} ماه
"
        f"وضعیت: {status}
"
        f"اقساط پرداخت‌شده: {paid_count} از {total_count}"
    )

    await query.edit_message_text(text)

# --------------------------------------
# منوی پرداخت قسط
# --------------------------------------
async def pay_installment_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id FROM loans WHERE user_id=? AND status='تأیید شده' ORDER BY id DESC LIMIT 1", (user_id,))
    loan = c.fetchone()

    if not loan:
        await query.edit_message_text("شما وام فعال برای پرداخت قسط ندارید.")
        conn.close()
        return

    loan_id = loan[0]
    c.execute("SELECT id, amount, due_date FROM installments WHERE loan_id=? AND paid=0 ORDER BY id LIMIT 1", (loan_id,))
    ins = c.fetchone()
    conn.close()

    if not ins:
        await query.edit_message_text("تمام اقساط شما پرداخت شده است.")
        return

    ins_id, amount, due = ins
    text = (
        f"💰 مبلغ قسط: {amount:,} تومان
"
        f"تاریخ سررسید: {due}
"
        f"لطفاً تصویر رسید پرداخت خود را ارسال نمایید."
    )

    context.user_data['paying_installment'] = ins_id
    await query.edit_message_text(text)

# --------------------------------------
# دریافت عکس رسید پرداخت
# --------------------------------------
async def handle_receipt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if 'paying_installment' not in context.user_data:
        return

    ins_id = context.user_data['paying_installment']
    photo = update.message.photo[-1]
    file = await photo.get_file()

    save_path = f"receipts/{ins_id}_{datetime.now().timestamp()}.jpg"
    os.makedirs("receipts", exist_ok=True)
    await file.download_to_drive(save_path)

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE installments SET receipt_path=?, paid=1, paid_at=? WHERE id=?", (
        save_path, datetime.now().isoformat(), ins_id
    ))
    conn.commit()

    # ثبت تراکنش در صندوق
    c.execute("INSERT INTO transactions (type, amount, description, created_at) VALUES ('دریافت قسط', (SELECT amount FROM installments WHERE id=?), 'پرداخت قسط', ?)", (
        ins_id, datetime.now().isoformat()
    ))
    conn.commit()
    conn.close()

    context.user_data.pop('paying_installment', None)

    await update.message.reply_text(
        "رسید پرداخت با موفقیت ثبت شد و پس از بررسی نهایی تأیید می‌گردد."
    )

# --------------------------------------
# یادآوری خودکار اقساط
# --------------------------------------
async def daily_reminder(app):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    today = datetime.now().strftime("%Y-%m-%d")

    # یادآوری سررسید فردا
    c.execute("SELECT user_id FROM loans l JOIN installments i ON l.id=i.loan_id WHERE i.due_date=? AND i.paid=0", (tomorrow,))
    rows = c.fetchall()
    for (uid,) in rows:
        try:
            await app.bot.send_message(uid, "🔔 یادآوری: فردا موعد پرداخت قسط شما است.")
        except:
            pass

    # هشدار اقساط عقب افتاده
    c.execute("SELECT user_id FROM loans l JOIN installments i ON l.id=i.loan_id WHERE i.due_date<? AND i.paid=0", (today,))
    late = c.fetchall()
    for (uid,) in late:
        try:
            await app.bot.send_message(uid, "⚠️ شما یک قسط عقب‌افتاده دارید. لطفاً هرچه سریع‌تر اقدام نمایید.")
        except:
            pass

    conn.close()


# --------------------------------------
# پنل مدیریت
# --------------------------------------
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id != ADMIN_ID:
        await update.message.reply_text("شما دسترسی مدیر ندارید.")
        return

    keyboard = [
        [InlineKeyboardButton("بررسی درخواست‌های وام", callback_data="admin_loans")],
        [InlineKeyboardButton("تراکنش‌های مالی", callback_data="admin_transactions")],
        [InlineKeyboardButton("گزارش ماهانه", callback_data="admin_monthly_report")],
        [InlineKeyboardButton("اعضای بدهکار", callback_data="admin_debtors")]
    ]
    await update.message.reply_text("پنل مدیریت:", reply_markup=InlineKeyboardMarkup(keyboard))

# --------------------------------------
# بررسی درخواست‌های وام
# --------------------------------------
async def admin_loans(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, user_id, amount, months FROM loans WHERE status='در انتظار بررسی'")
    rows = c.fetchall()
    conn.close()

    if not rows:
        await query.edit_message_text("در حال حاضر درخواست بررسی‌نشده‌ای وجود ندارد.")
        return

    text = "📌 درخواست‌های وام منتظر بررسی:

"
    keyboard = []
    for loan_id, uid, amount, months in rows:
        text += f"وام #{loan_id} | کاربر: {uid} | مبلغ: {amount:,} | مدت: {months} ماه
"
        keyboard.append([
            InlineKeyboardButton(f"تأیید #{loan_id}", callback_data=f"approve_{loan_id}"),
            InlineKeyboardButton(f"رد #{loan_id}", callback_data=f"reject_{loan_id}")
        ])

    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

# --------------------------------------
# تأیید / رد وام
# --------------------------------------
async def admin_decide(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    action, loan_id = data.split("_")
    loan_id = int(loan_id)

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    if action == "approve":
        # ساخت اقساط خودکار
        c.execute("SELECT amount, months, user_id FROM loans WHERE id=?", (loan_id,))
        loan = c.fetchone()
        if loan:
            amount, months, user_id = loan
            installment_amount = amount // months
            today = datetime.now().date()
            for i in range(months):
                due = today + timedelta(days=30 * (i + 1))
                c.execute("INSERT INTO installments (loan_id, amount, due_date) VALUES (?, ?, ?)",
                          (loan_id, installment_amount, str(due)))

        c.execute("UPDATE loans SET status='تأیید شده' WHERE id=?", (loan_id,))
        conn.commit()
        conn.close()

        await query.edit_message_text(f"وام #{loan_id} با موفقیت تأیید شد.")
        await update.get_bot().send_message(user_id, "درخواست وام شما تأیید شد.")

    elif action == "reject":
        c.execute("UPDATE loans SET status='رد شده' WHERE id=?", (loan_id,))
        conn.commit()
        conn.close()

        await query.edit_message_text(f"وام #{loan_id} رد شد.")

# --------------------------------------
# مدیریت تراکنش‌ها
# --------------------------------------
async def admin_transactions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("ثبت تراکنش جدید", callback_data="add_tx")],
        [InlineKeyboardButton("مشاهده تراکنش‌ها", callback_data="list_tx")]
    ]
    await query.edit_message_text("مدیریت تراکنش‌ها:", reply_markup=InlineKeyboardMarkup(keyboard))

# --------------------------------------
# ثبت تراکنش جدید
# --------------------------------------
async def add_transaction_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    context.user_data['tx_step'] = 'type'
    await query.edit_message_text("نوع تراکنش را وارد کنید (دریافت / پرداخت):")

async def handle_transaction(update: Update, context: ContextTypes.DEFAULT_TYPE):
    step = context.user_data.get('tx_step')
    text = update.message.text

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    if step == 'type':
        context.user_data['tx_type'] = text
        context.user_data['tx_step'] = 'amount'
        await update.message.reply_text("مبلغ تراکنش را وارد نمایید:")

    elif step == 'amount':
        if not text.isdigit():
            await update.message.reply_text("مبلغ باید عددی باشد.")
            return
        context.user_data['tx_amount'] = int(text)
        context.user_data['tx_step'] = 'desc'
        await update.message.reply_text("توضیحات تراکنش را وارد نمایید:")

    elif step == 'desc':
        c.execute("INSERT INTO transactions (type, amount, description, created_at) VALUES (?, ?, ?, ?)", (
            context.user_data['tx_type'],
            context.user_data['tx_amount'],
            text,
            datetime.now().isoformat()
        ))
        conn.commit()
        conn.close()

        context.user_data.pop('tx_step', None)

        await update.message.reply_text("تراکنش با موفقیت ثبت شد.")

# --------------------------------------
# مشاهده تراکنش‌ها
# --------------------------------------
async def list_transactions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, type, amount, description, created_at FROM transactions ORDER BY id DESC LIMIT 10")
    rows = c.fetchall()
    conn.close()

    if not rows:
        await query.edit_message_text("تراکنشی یافت نشد.")
        return

    text = "📘 آخرین تراکنش‌ها:

"
    for tx in rows:
        tid, ttype, amount, desc, created = tx
        text += f"#{tid} | {ttype} | {amount:,} تومان | {desc} | {created[:10]}
"

    await query.edit_message_text(text)

# --------------------------------------
# گزارش ماهانه
# --------------------------------------
async def admin_monthly_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    month = datetime.now().month
    year = datetime.now().year

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("SELECT SUM(amount) FROM transactions WHERE type='دریافت' AND created_at LIKE ?", (f"{year}-{month:02}-%",))
    income = c.fetchone()[0] or 0

    c.execute("SELECT SUM(amount) FROM transactions WHERE type='پرداخت' AND created_at LIKE ?", (f"{year}-{month:02}-%",))
    expense = c.fetchone()[0] or 0

    conn.close()

    balance = income - expense

    text = (
        f"📊 گزارش ماه {month}/{year}:

"
        f"مجموع دریافتی‌ها: {income:,} تومان
"
        f"مجموع پرداختی‌ها: {expense:,} تومان
"
        f"مانده صندوق: {balance:,} تومان"
    )

    await query.edit_message_text(text)

# --------------------------------------
# اعضای بدهکار
# --------------------------------------
async def admin_debtors(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    today = datetime.now().strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("""
        SELECT DISTINCT user_id
        FROM loans l
        JOIN installments i ON l.id = i.loan_id
        WHERE i.paid = 0 AND i.due_date < ?
    """, (today,))
    rows = c.fetchall()
    conn.close()

    if not rows:
        await query.edit_message_text("هیچ کاربری بدهکار نیست.")
        return

    text = "📕 لیست بدهکاران:

"
    for (uid,) in rows:
        text += f"کاربر {uid} دارای قسط معوق است.
"

    await query.edit_message_text(text)

# --------------------------------------
# پرسش‌های متداول (FAQ)
# --------------------------------------
async def faq(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    text = (
        "❓ **پرسش‌های متداول صندوق قرض‌الحسنه برکت**

"
        "🔹 *چگونه می‌توانم وام درخواست کنم؟*
"
        "از منوی اصلی گزینه «درخواست وام» را انتخاب نمایید.

"
        "🔹 *چه زمانی وام من بررسی می‌شود؟*
"
        "مدیر صندوق معمولاً طی ۲۴ ساعت درخواست را بررسی می‌کند.

"
        "🔹 *چگونه قسط پرداخت کنم؟*
"
        "از گزینه «پرداخت قسط» استفاده کنید و رسید پرداخت را ارسال نمایید.

"
        "🔹 *چطور وضعیت وام خود را مشاهده کنم؟*
"
        "از گزینه «وضعیت وام من» استفاده کنید.
"
    )

    await query.edit_message_text(text)

# --------------------------------------
# یادآوری ماهانه جمع‌آوری سرمایه
# --------------------------------------
async def monthly_capital_reminder(app):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT user_id FROM users WHERE registered=1")
    users = c.fetchall()
    conn.close()

    for (uid,) in users:
        try:
            await app.bot.send_message(uid, "🔔 یادآوری ماهانه: لطفاً سهم ماهانه صندوق را واریز نمایید.")
        except:
            pass

# --------------------------------------
# اتصال تمامی Callback‌ها
# --------------------------------------
def register_handlers(app: Application):
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))

    # Callbacks
    app.add_handler(CallbackQueryHandler(request_loan_menu, pattern="request_loan"))
    app.add_handler(CallbackQueryHandler(loan_status, pattern="loan_status"))
    app.add_handler(CallbackQueryHandler(pay_installment_menu, pattern="pay_installment"))
    app.add_handler(CallbackQueryHandler(faq, pattern="faq"))

    # مدیریت
    app.add_handler(CallbackQueryHandler(admin_loans, pattern="admin_loans"))
    app.add_handler(CallbackQueryHandler(admin_transactions, pattern="admin_transactions"))
    app.add_handler(CallbackQueryHandler(add_transaction_start, pattern="add_tx"))
    app.add_handler(CallbackQueryHandler(list_transactions, pattern="list_tx"))
    app.add_handler(CallbackQueryHandler(admin_monthly_report, pattern="admin_monthly_report"))
    app.add_handler(CallbackQueryHandler(admin_debtors, pattern="admin_debtors"))
    app.add_handler(CallbackQueryHandler(admin_decide, pattern="^approve_.*|^reject_.*"))

    # پیام‌ها
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_registration))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_loan_request))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_transaction))
    app.add_handler(MessageHandler(filters.PHOTO, handle_receipt))

# --------------------------------------
# اجرای اصلی ربات (main)
# --------------------------------------
async def main():
    init_db()

    token = os.getenv("BOT_TOKEN")
    if not token:
        print("⚠️ BOT_TOKEN تنظیم نشده است.")
        return

    app = Application.builder().token(token).build()

    register_handlers(app)

    # وظایف زمان‌بندی شده
    job_queue = app.job_queue
    job_queue.run_daily(daily_reminder, time=datetime.now().time())
    job_queue.run_monthly(monthly_capital_reminder, when=1)

    print(f"✅ {BOT_NAME} فعال شد.")
    await app.run_polling()

# اجرا
if __name__ == "__main__":
    import asyncio
    asyncio.run(main())

