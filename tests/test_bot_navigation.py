import unittest
from unittest.mock import patch

import bot


class BotNavigationTests(unittest.TestCase):
    def test_main_keyboard_is_compact_with_autoria_mini_app(self):
        with patch.object(bot.settings, "WEBAPP_URL", "https://example.test"):
            keyboard = bot.main_keyboard()

        labels = [button.text for row in keyboard.keyboard for button in row]
        self.assertEqual(len(labels), 9)
        self.assertTrue({"🚗 AUTORIA · Гараж и маркет", "🚗 Мой гараж", "📚 Мой альбом",
                         "🏎 Автосалон", "🔄 Маркет", "🎁 Бесплатный кейс", "👤 Профиль", bot.SUPPORT, "Помощь"}.issubset(set(labels)))
        mini_app = next(button for row in keyboard.keyboard for button in row if button.text == bot.MINI_APP)
        self.assertIsNotNone(mini_app.web_app)
        self.assertEqual(mini_app.web_app.url, "https://example.test/app/garage/")
        self.assertEqual(keyboard.is_persistent, True)

    def test_mini_app_remains_reachable_when_url_is_not_configured(self):
        with patch.object(bot.settings, "WEBAPP_URL", ""):
            keyboard = bot.main_keyboard()

        mini_app = next(button for row in keyboard.keyboard for button in row if button.text == bot.MINI_APP)
        self.assertIsNone(mini_app.web_app)
        labels = {button.text for row in keyboard.keyboard for button in row}
        self.assertIn("🚗 Мой гараж", labels)
        self.assertIn("📚 Мой альбом", labels)
        self.assertIn("🎁 Бесплатный кейс", labels)
        self.assertIn("👤 Профиль", labels)

    def test_secondary_menu_is_reply_keyboard_and_contains_less_used_actions(self):
        keyboard = bot.more_keyboard()
        labels = [button.text for row in keyboard.keyboard for button in row]
        self.assertEqual(len(labels), 4)
        self.assertTrue({bot.GT_BALANCE, bot.COMMUNITY, "Помощь", "← Главное меню"}.issubset(set(labels)))
        self.assertNotIn(bot.SHOP, labels)


    def test_more_menu_uses_clear_label_and_does_not_promote_paid_or_game_sections(self):
        self.assertEqual(bot.MORE, "Все разделы")
        keyboard = bot.more_keyboard()
        labels = {button.text for row in keyboard.keyboard for button in row}
        self.assertNotIn(bot.SHOP, labels)

    def test_section_and_receipt_messages_do_not_depend_on_external_photo_hosts(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        section_source = source.split("async def send_section(", 1)[1].split("async def send_operation_image(", 1)[0]
        receipt_source = source.split("async def send_operation_image(", 1)[1].split("async def show_home(", 1)[0]
        self.assertNotIn("unsplash.com", section_source)
        self.assertNotIn("unsplash.com", receipt_source)
        self.assertIn("message.answer_photo(", section_source)
        self.assertIn("bot.send_photo(", receipt_source)
        self.assertIn("asyncio.to_thread", section_source)
        self.assertIn("asyncio.to_thread", receipt_source)

    def test_autoria_section_routes_have_real_deep_links_and_artwork(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        self.assertIn("async def send_autoria_section", source)
        self.assertIn("create_autoria_section_image", source)
        self.assertIn('Command("profile")', source)
        self.assertIn('Command("catalog")', source)
        self.assertIn('Command("market")', source)
        self.assertIn("web_app=WebAppInfo(url=url)", source)
        self.assertIn("message.answer_photo(", source)

    def test_main_menu_exposes_autoria_shortcuts_and_support(self):
        keyboard = bot.main_keyboard()
        labels = {button.text for row in keyboard.keyboard for button in row}
        self.assertIn("🚗 AUTORIA · Гараж и маркет", labels)
        self.assertIn("🎁 Бесплатный кейс", labels)
        self.assertIn("🏎 Автосалон", labels)
        self.assertIn("🔄 Маркет", labels)
        self.assertIn(bot.SUPPORT, labels)
        self.assertNotIn(bot.SHOP, labels)

    def test_welcome_screen_uses_autoria_branding(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        self.assertIn("AUTORIA — THE AUTOMOTIVE COLLECTION.", source)
        self.assertIn("ТВОЙ АВТОМОБИЛЬНЫЙ МИР", source)
        self.assertIn("бесплатные кейсы", source)

    def test_admin_wallet_adjustment_handlers_keep_orm_transaction_fields(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        admin_source = source.split('@dp.message(Command("credit"))', 1)[1].split("# TOKENS SHOP", 1)[0]
        self.assertIn("fmt(tx.amount_units)", admin_source)
        self.assertNotIn('tx["amount_units"]', admin_source)

    def test_support_ticket_flow_and_admin_reply_are_registered(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        self.assertIn("class SupportFlow(StatesGroup)", source)
        self.assertIn("async def support_ticket_handler", source)
        self.assertIn('Command("support")', source)
        self.assertIn('Command("reply")', source)
        self.assertIn("ADMIN_IDS", source)

    def test_telegram_animation_games_are_free_and_have_no_currency_prizes(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        self.assertIn('message.answer_dice(emoji=emoji)', source)
        self.assertIn("Никаких ставок, платежей", source)
        for emoji in ("🎲", "🎯", "🏀", "⚽", "🎳"):
            self.assertIn(emoji, source)

    def test_menu_callbacks_route_to_existing_handlers(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        self.assertIn('@dp.callback_query(F.data.startswith("menu:"))', source)
        for action in ("wallet", "transfer", "history", "account", "shop", "community", "games", "help", "miniapp", "more", "back"):
            self.assertIn(f'action == "{action}"', source)

    def test_telegram_animation_games_are_registered_without_stakes(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        for command in ("dice", "dart", "basketball", "football", "bowling"):
            self.assertIn(f'Command("{command}")', source)
        self.assertIn("без ставок и списаний TKS/GT", source)
        self.assertIn("message.answer_dice(emoji=emoji)", source)

    def test_bot_command_menu_exposes_help_support_and_free_animations(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        for command in ("start", "menu", "help", "support", "games", "dice", "dart", "basketball", "football", "bowling"):
            self.assertIn(f'BotCommand(command="{command}"', source)
        self.assertIn("BotCommandScopeAllPrivateChats()", source)
        self.assertIn("BotCommandScopeAllGroupChats()", source)


if __name__ == "__main__":
    unittest.main()
