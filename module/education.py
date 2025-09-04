# module/education.py
# Standard library
import io
import random
import re
from datetime import datetime
from typing import Dict, Optional

# Third-party
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update
)
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    Application,
    ContextTypes
)
from telegram.constants import ParseMode

# Intra-project
from core.config import logger
from core.db_utils import get_async_db_connection
from core.tg_utils import is_bot_admin
from module.test_bank import test_questions 
from module.metrics import MetricsTracker
from module.referral import ReferralSystem

# Escape Markdown (not MarkdownV2) sensitive characters
def escape_markdown(text: str) -> str:
    return re.sub(r'(\*|_|\[|\]|`)', r'\\\1', text)

class FinancialEducation:
    QUESTIONS_PER_TEST = 20
    TOTAL_SCORE = 100
    POINTS_PER_QUESTION = TOTAL_SCORE // QUESTIONS_PER_TEST
    CERTIFICATION_RETAKE_DAYS = 7
    CERTIFICATION_SCORE_THRESHOLD = 70

    def __init__(self, metrics: MetricsTracker, referral_system: ReferralSystem):
        self.lessons = self._build_curriculum()
        self.user_progress: Dict[int, Dict] = {}
        self.user_test_progress: Dict[int, Dict] = {}
        self.metrics = metrics
        self.referral_system: ReferralSystem = referral_system  # Explicit type hint

    def _build_curriculum(self) -> dict:
        return {
            1: {
                "title": "Introduction to Basic Finance",
                "content": """Welcome! This course is for you — whether you earn a little, a lot, or just want to make better money choices. Basic finance simply means understanding how to manage your money. You don’t need a degree. You just need curiosity and the willingness to try new habits. Every single day, you either earn, spend, save, borrow, or give. That means you already interact with finance — this course just helps you do it better. We’ll talk about things like budgeting, saving, investing, debt, and protecting your money. No big grammar. Just real examples, local context, and simple tools you can use right away. If you’ve ever wondered why some people with low income still make progress while others stay stuck despite earning more, it’s usually because of financial literacy. Knowing how to control your money is the first step to building wealth — even if you’re starting small. By the end of these lessons, you’ll feel more confident, more in control, and more prepared for real-life money situations. You’re not too late, too young, or too broke to start. Let’s begin your financial growth journey — one simple step at a time. Exercise: Take a moment and imagine the kind of life you'd desire to live once you're financially stable and free."""
            },
            2: {
                "title": "Understanding Money & Value Exchange",
                "content": """Money is not just paper in your wallet or numbers on your screen — it’s a reward system. You earn money when you give something of value: a product, a service, or a solution. That’s why we call it value exchange. The cleaner who saves you time? Valuable. The hairdresser who gives you confidence? Valuable. The okada rider who helps you beat traffic? Valuable. If you want to earn more, think about how to solve real problems. You don’t need to chase money. You need to offer value — something useful that people are willing to pay for. Even if you’re not in business, you’re still part of this exchange. Your employer pays you because your time and skill are solving a need. Once you understand this, you’ll begin to think like a value creator, not a money beggar. For example, if you're good at fixing phones, you don’t have a phone skill — you have a money skill. This mindset helps you recognize opportunities, not just wait for them. The question is: what can you offer today that someone else needs — and is willing to pay for? Exercise: Use the [MFB Financial Assessment Sheet](https://docs.google.com/spreadsheets/d/1MUFBO-OgE4UgNAvJ0vc1Tagh7HTFB9gzIVFVfLZhmVw/edit?usp=drivesdk) to list as many things you're currently doing or can do that people pay or thank you for (Revenue). Then ask 3 friends: “What skill or help do you think I can offer others?” You’ll discover value you didn’t even know you had."""
            },
            3: {
                "title": "What are Assets & Liabilities?",
                "content": """This is one of the most important financial lessons you’ll ever learn: assets put money in your pocket, liabilities take money out. Simple. An asset could be land you rent out, a motorcycle you use for delivery, or even a social media page that brings customers. A liability could be a TV you bought on credit, an outfit you only wear once a year, or a loan you’re paying for something that doesn’t earn. Many people stay broke because they keep buying liabilities that look like wealth. “Big phone, empty wallet.” This lesson helps you pause and ask: “Will this make me money — or just cost me more money?” The goal isn’t to avoid spending, but to spend wisely. Even small things count. A sewing machine used to start a side hustle is an asset. But the same machine unused for months becomes a liability. When you shift your thinking like this, you’ll start building real wealth — not just appearances. The question to ask from now on is: Will this thing grow my money or shrink it? Exercise: Use the [MFB Financial Assessment Sheet](https://docs.google.com/spreadsheets/d/1MUFBO-OgE4UgNAvJ0vc1Tagh7HTFB9gzIVFVfLZhmVw/edit?usp=drivesdk) to list your Assets: things that make or grow money (e.g. tools, land, savings) and your Liabilities: things that cost you money (e.g. rent, food, loans, luxury items). Then mark one asset to grow this month and one liability to reduce."""
            },
            4: {
                "title": "Applying Budgeting & Goal Setting",
                "content": """Without a plan, your money disappears quickly — no matter how much you earn. Budgeting is simply giving your money instructions before it gets tempted to wander. Think of it as a personal money map. You decide what goes to food, transport, rent, savings — even enjoyment. You don’t need fancy apps. A notebook works. Write your monthly or weekly income at the top. Then list every need, and assign realistic amounts. And yes, your budget should include giving and small treats — but not at the cost of your goals. Speaking of goals, you need clear ones. Don’t just say, “I want to save.” Say, “I want to save ₦50,000 in 3 months for a phone.” That breaks down to ₦4,200 a week. Now it’s measurable. Now it feels doable. Someone earning ₦30,000 with a plan will go further than someone earning ₦100,000 with no control. The point of budgeting isn’t to restrict you — it’s to free you. When you tell your money where to go, it stops disappearing without explanation. And when you set goals, you give your money a mission. That’s how progress starts. Exercise: Use the [MFB Financial Assessment Sheet](https://docs.google.com/spreadsheets/d/1MUFBO-OgE4UgNAvJ0vc1Tagh7HTFB9gzIVFVfLZhmVw/edit?usp=drivesdk) to list the budget for your income to care for: food, transport, bills, saving, etc. Assign amounts to each. Pick one goal (e.g. save ₦30k in 3 months), break it down weekly, and start tracking progress."""
            },
            5: {
                "title": "How Can I Build a Saving Culture?",
                "content": """Saving is a habit, not a luxury. If you’re waiting to “have plenty” before you start, you may never start. The secret is to save first — even if it’s ₦200 a day. That’s ₦6,000 a month. That’s progress. Don’t wait until you’ve “handled everything” before you save. Life will always throw bills your way. Pay yourself first. Use whatever method works: a labeled envelope (“New Phone”), a locked savings box, or an app that removes money automatically. Consistency is more powerful than amount. Saving ₦500 a day is ₦15,000 a month — that’s school fees, rent, or even startup capital. Also, avoid treating your savings like your second wallet. Unless it’s an emergency or planned expense, don’t touch it. Learn to live on what’s left after saving — not the other way around. Some people even use daily group savings (ajo/esusu) to build accountability. Whatever keeps you disciplined, use it. You don’t need motivation — you need a routine. Over time, that small saving habit becomes a safety net. The best part? Saving builds confidence. You stop panicking when life happens. You move from survival to stability — one little deposit at a time. Exercise: Start saving ₦500–₦5000 daily using a savings app, locked box, or esusu group. Label your goal (e.g. "Emergency Fund"). Set a rule: save before you spend, not the other way around."""
            },
            6: {
                "title": "How Can I Start Investing?",
                "content": """Investing means putting your money into something that has the potential to grow in value or generate more money over time. It's how you stop working for money and start letting money work for you — even while you sleep. Most people think investing is only for the rich, but that’s false. You can start small. Let’s say you put ₦5,000 monthly into a cooperative farming project. By harvest, you might earn back ₦7,000 or more. That’s a return. You’ve multiplied what you had. Investing doesn’t mean gambling in forex or crypto without understanding. It means researching, asking questions, and starting with what feels safe and manageable. Even reselling items on WhatsApp counts if done with strategy. The goal is to build money gradually. You don’t need magic. You need patience. Apps that let you invest in mutual funds with ₦1,000 are everywhere. Don’t be afraid to try, but never invest in anything you don’t understand. Ask, read, test small. Investing is a long-term mindset. Every naira you invest wisely today is a gift to your future self — and the sooner you begin, the better your chances of growing wealth without stress. Exercise: Pick a small investment option you understand — e.g. mutual fund app or trusted farming project. Start with ₦1,000–₦5,000. Ask questions before investing. Never put money in what you don’t understand."""
            },
            7: {
                "title": "Applying Cashflow Management",
                "content": """Cashflow simply means tracking how money flows in and out of your hands — weekly, monthly, or even daily. You can earn ₦100,000 in a month and still feel broke if you’re not managing cashflow. For example, if ₦80,000 of that money is owed in loans, bills, and transport before the 10th of the month, you’ll be stuck. This lesson helps you take control. Write down your income sources: sales, salary, side hustle. Then list your fixed expenses (rent, food, transport) and flexible ones (snacks, data, impulse buys). Seeing your flow clearly helps you plan. If you notice more money is going out than coming in, you’ll need to adjust spending or increase income. For example, a food vendor who tracks which hours people buy more can plan better portions and waste less. Cashflow isn’t only for businesses — it’s for everyone. Whether you’re a student, artisan, or full-time worker, understanding cashflow helps you know when you can afford something — and when you can’t. Managing it means fewer surprises, smarter decisions, and more peace of mind. Without cashflow awareness, even rich people end up broke. Don’t just chase income. Control your flow. Exercise: Use a notebook or app to track everything you earn, spend, borrow, save, or give for the next 30 days. At the end, write what surprised you most. This helps you see where your money really goes — and where to start making changes."""
            },
            8: {
                "title": "Debt Management",
                "content": """Debt isn’t always a bad thing — but unmanaged debt can quickly turn your life upside down. There’s good debt and bad debt. A business loan that helps you buy inventory and make profits is useful. But borrowing ₦30,000 to throw a party or buy clothes? That’s a trap. This lesson helps you understand the difference. If you must borrow, be clear on how much, when you’ll pay back, and whether your income can support it. For instance, if you take ₦20,000 to resell thrift clothes, do you have a plan to sell, restock, and repay — with profit left over? Never borrow out of shame or pressure. Know the interest rate. Some loans double if you delay. And don’t borrow to pay another debt — that’s how traps deepen. Always prioritize repaying urgent or high-interest debts first. If someone asks you for a loan you can’t afford to lose, it’s okay to say no or offer less. Peace of mind is better than people-pleasing. Learning how to avoid unnecessary debt, and how to pay off what you owe, is one of the strongest forms of financial discipline you can build. Exercise: Use the [MFB Financial Assessment Sheet](https://docs.google.com/spreadsheets/d/1MUFBO-OgE4UgNAvJ0vc1Tagh7HTFB9gzIVFVfLZhmVw/edit?usp=drivesdk) to llist all your debts: how much, to whom, and deadlines. Rank them from most urgent to least. Create a realistic repayment plan. Avoid new debt unless it earns money."""
            },
            9: {
                "title": "Understanding Demand, Supply & Income Creation",
                "content": """If you understand how demand and supply work, you’ll never be broke for long. People pay money when they need something (demand) and there aren't many people offering it (supply). The bigger the need and the lower the supply, the more money you can make. For example, if there’s no one selling breakfast in your area before 8 AM, and you show up with bread and beans by 6:30 AM, you win. You filled a gap. That's income creation. You didn’t need big capital — just awareness and action. Same online. If everyone’s asking for help designing birthday flyers and you know how to use Canva, that's an income opportunity. This lesson teaches you how to listen better, watch closer, and create simple solutions. You don’t have to invent a big product. Just solve one everyday problem and charge fairly. Look around you: what are people complaining about? What do they wish they had? What service is slow or unreliable? That’s your starting point. The richest people you know simply understand demand and supply — and they positioned themselves early. You can do the same. Just start paying attention. Exercise: Ask: “What do people around me often complain about?” Pick one thing you can fix — cheaply and quickly. Offer your solution to 5 people this week and note the response."""
            },
            10: {
                "title": "Protecting Your Finances & Future",
                "content": """Your future is shaped by what you prepare for — not what you hope for. Life happens: sickness, job loss, inflation, emergencies. This lesson is about protection. First, get health coverage if possible. Even a basic plan can save you from big medical bills. Second, understand the taxes you’re supposed to pay. If you run a business, ask about small business tax expectations. Avoid surprises. Next, inflation: prices rise, but your income might not. That means saving in cash only is risky. Mix in savings that grow — like cooperative investments or mutual funds. Now, let’s talk about family. If you're always sending money to relatives without a plan, it can drain your progress. It’s okay to say, “I’m planning long-term. I’ll support next month.” Set boundaries with love. And don’t ignore your health — poor health becomes expensive fast. Finally, protect your energy too. Avoid scams, bad debt, or unnecessary comparison. Your money is your responsibility. The better protected you are today, the less fear you’ll feel tomorrow — and the more confident you’ll be to build the life you want. Exercise: Buy a basic health plan or start a small insurance savings plan. Check if you owe any tax as a hustler or small business owner. Set clear limits on how much you can give family or friends monthly."""
            }
        }

    def get_lesson(self, topic_number: int) -> Optional[str]:
            if topic_number not in self.lessons:
                return None
    
            topic = self.lessons[topic_number]
            return f"📚 {escape_markdown(topic['title'])}\n\n{escape_markdown(topic['content'])}"

    async def start_education(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        buttons = [
            [InlineKeyboardButton(topic["title"], callback_data=f"topic_{topic_num}")]
            for topic_num, topic in sorted(self.lessons.items())
        ]

        await update.message.reply_text(
            text="📖 Financial Education Center\n\nSelect a topic to learn:",
            reply_markup=InlineKeyboardMarkup(buttons)
        )

    async def show_topic(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()

        try:
            topic_num = int(query.data.replace("topic_", ""))
        except ValueError:
            await query.edit_message_text("❌ Invalid topic reference")
            return

        lesson = self.get_lesson(topic_num)
        if not lesson:
            await query.edit_message_text("❌ Lesson not found")
            return

        user_id = query.from_user.id
        if user_id not in self.user_progress:
            self.user_progress[user_id] = {"completed_lessons": []}

        if topic_num not in self.user_progress[user_id]["completed_lessons"]:
            self.user_progress[user_id]["completed_lessons"].append(topic_num)

        nav_buttons = [
            [InlineKeyboardButton("◀ Back to Topics", callback_data="back_to_topics")]
        ]

        await query.edit_message_text(
            text=lesson,
            reply_markup=InlineKeyboardMarkup(nav_buttons),
            parse_mode=ParseMode.MARKDOWN
        )

    async def back_to_topics(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()

        buttons = [
            [InlineKeyboardButton(topic["title"], callback_data=f"topic_{topic_num}")]
            for topic_num, topic in sorted(self.lessons.items())
        ]

        await query.edit_message_text(
            text="📖 Financial Education Center\n\nSelect a topic to learn:",
            reply_markup=InlineKeyboardMarkup(buttons)
        )

    async def update_user_status(self, user_id: int, status: str) -> bool:
        """Update user's status in database"""
        async with get_async_db_connection() as db:
            try:
                # Update or insert user record
                await db.execute("""
                    INSERT INTO users (user_id, status) 
                    VALUES (?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET status = ?
                """, (user_id, status, status))

                if status == 'certified':
                    await db.execute("""
                        UPDATE users 
                        SET last_test_date = ? 
                        WHERE user_id = ?
                    """, (datetime.now(), user_id))

                await db.commit()
                return True
            except Exception as e:
                print(f"Error updating user status: {e}")
                return False
    
    # Certification Test Methods
    
    async def handle_certification_intro(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handles /certify and also starts the test if eligible"""
        user_id = update.effective_user.id
        user_data = await self.get_user_data(user_id)
    
        # Optional: Check if user is already certified
        async with get_async_db_connection() as db:
            async with db.execute("SELECT is_certified FROM members WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
                if row and row[0] == 1:
                    await update.message.reply_text("✅ You are already certified!")
                    return
    
        # Check if user is retaking test too early
        last_test_date = user_data.get("last_test_date")  # Returns None if key doesn't exist

        if last_test_date and isinstance(last_test_date, datetime):  # Verify it's a datetime
            delta = datetime.now() - last_test_date
            if delta.days < self.CERTIFICATION_RETAKE_DAYS:
                remaining_days = self.CERTIFICATION_RETAKE_DAYS - delta.days
                await update.message.reply_text(
                    f"⏳ You must wait {remaining_days} more day(s) before retaking the test.",
                    parse_mode=ParseMode.MARKDOWN
                )
                return
        elif last_test_date:  # Exists but isn't a datetime
            logger.error(f"Invalid last_test_date type for user: {type(last_test_date)}")
    
        # Store state that user saw test intro
        context.user_data['certify_intro_seen'] = True
    
        # Intro message
        intro_text = (
            "*📘 Certification Test Overview*\n\n"
            "Welcome to the Certification Test — your next step to becoming a trusted and fully certified member of our community.\n\n"
            "*Here’s what you need to know:*\n"
            "• 💠 The test consists of *20 multiple-choice questions*\n"
            "• 🕓 You have unlimited time, but must complete it in one session\n"
            "• ✅ A minimum score of *15 out of 20* is required to pass\n"
            "• ⏳ If you fail, you must wait *7 days* before you can retake it\n\n"
            "*⛔ IMPORTANT:*\n"
            "You must complete this test within *30 days* of joining.\n"
            "If not, your membership will be revoked.\n\n"
            "Click below to begin."
        )
    
        # Generate and store test questions now (so test is ready when they click)
        selected_questions = random.sample(test_questions, self.QUESTIONS_PER_TEST)
        for q in selected_questions:
            options = q["options"]
            answer_index = q["answer"]
            shuffled = list(enumerate(options))
            random.shuffle(shuffled)
            q["shuffled_options"] = [opt for _, opt in shuffled]
            q["shuffled_answer"] = next(i for i, (orig_idx, _) in enumerate(shuffled)
                                        if orig_idx == answer_index)
    
        self.user_test_progress[user_id] = {
            "questions": selected_questions,
            "answers": [None] * self.QUESTIONS_PER_TEST,
            "current_index": 0,
            "points_per_question": self.POINTS_PER_QUESTION,
            "start_time": datetime.now()
        }
    
        buttons = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ BEGIN TEST", callback_data="start_test")]
        ])
    
        await update.message.reply_text(intro_text, reply_markup=buttons, parse_mode=ParseMode.MARKDOWN)

    async def handle_test_flow(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        user_id = query.from_user.id
        await query.answer()
    
        data = query.data
    
        if data == "start_test":
            if user_id not in self.user_test_progress:
                await query.edit_message_text("⚠️ No test session found. Please restart with /certify.")
                return
    
            await self.send_question(query, user_id)
            return
    
    async def send_question(self, query, user_id):
        progress = self.user_test_progress[user_id]
        idx = progress["current_index"]
        q = progress["questions"][idx]    
            
        buttons = [
            [InlineKeyboardButton(escape_markdown(opt), callback_data=f"a_{i}")]
            for i, opt in enumerate(q["shuffled_options"])
        ]
        
        nav_buttons = []
        if idx > 0:
            nav_buttons.append(InlineKeyboardButton("⬅️ Back", callback_data="q_prev"))
        if idx < len(progress["questions"]) - 1:
            nav_buttons.append(InlineKeyboardButton("➡️ Next", callback_data="q_next"))
        else:
            nav_buttons.append(InlineKeyboardButton("🚀 Submit", callback_data="submit_test"))
        
        buttons.append(nav_buttons)
        
        await query.edit_message_text(
            f"📘 Lesson {q['lesson']}\n\n{escape_markdown(q['question'])}",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(buttons)
        )
    
    async def submit_test(self, query, user_id): 
        progress = self.user_test_progress.pop(user_id, None) 
        if not progress: return
    
        score = sum(
            progress["points_per_question"]
            for i, q in enumerate(progress["questions"])
            if progress["answers"][i] == q["shuffled_answer"]
        )
        
        certified = score >= self.CERTIFICATION_SCORE_THRESHOLD
        status_msg = (
            "❌ You didn't pass. Come back in 7 days."
            if not certified else
            "🎉 Congratulations! You're now CERTIFIED."
        )
        
        await self.referral_system.update_bonus(user_id, 'attempt_certify')
        
        if certified:
            await self.referral_system.update_bonus(user_id, 'pass_certify')
        
        test_duration = (datetime.now() - progress["start_time"]).total_seconds()
        await self.save_test_result(user_id, score, datetime.now(), certified=certified, duration=test_duration)
        
        if certified:
            await self.update_user_status(user_id, "certified")
        
        await query.edit_message_text(
            f"📊 Test Completed!\n\nYour Score: `{score}/{self.TOTAL_SCORE}`\n\n{status_msg}",
            parse_mode=ParseMode.MARKDOWN
        )
    
    async def save_test_result( self, user_id: int, score: int, test_date: datetime, certified: bool, duration: Optional[float] = None ) -> bool: 
        """Save test results to database""" 
        async with get_async_db_connection() as db: 
            try: 
                await db.execute(""" INSERT OR IGNORE INTO users (user_id) VALUES (?) """, (user_id,))
    
                await db.execute("""
                        INSERT INTO test_results 
                        (user_id, score, certified, test_date, duration_seconds) 
                        VALUES (?, ?, ?, ?, ?)
                    """, (user_id, score, certified, test_date, int(duration) if duration else None))
            
                if certified:
                    await self.update_user_status(user_id, "certified")
            
                await db.commit()
                return True
            
            except Exception as e:
                logger.error(f"Error saving test result: {e}", exc_info=True)
                return False
   
    def register_education_handlers(self, app: Application, metrics_tracker: MetricsTracker, referral_system: ReferralSystem) -> None:
        """Register all education-related handlers with the application."""
        education_flow = FinancialEducation(metrics=metrics_tracker, referral_system=referral_system)
        
        # Learning module handlers
        app.add_handler(CommandHandler("learn_finances", education_flow.start_education))
        app.add_handler(CallbackQueryHandler(education_flow.show_topic, pattern="^topic_"))
        app.add_handler(CallbackQueryHandler(education_flow.back_to_topics, pattern="^back_to_topics$"))
        
        # Certification test handlers
        app.add_handler(CommandHandler("certify", education_flow.handle_certification_intro))
        app.add_handler(CallbackQueryHandler(
          education_flow.handle_test_flow,
          pattern=r"^(start_test|q_prev|q_next|a_\d+|submit_test)$"
        ))
