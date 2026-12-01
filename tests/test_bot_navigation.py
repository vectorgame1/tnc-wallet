import unittest
from unittest.mock import patch

import bot


class BotNavigationTests(unittest.TestCase):
    def test_main_keyboard_is_compact_with_mini_app_and_more(self):
        with patch.object(bot.settings, "WEBAPP_URL", "https://example.test/app/"):
            keyboard = bot.main_keyboard()

        labels = [button.text for row in keyboard.keyboard for button in row]
        self.assertEqual(len(labels), 8)
        self.assertTrue({bot.WALLET, bot.TRANSFER, bot.MINI_APP, bot.HISTORY, bot.ACCOUNT, bot.GAMES, bot.SUPPORT, bot.MORE}.issubset(set(labels)))
        self.assertNotIn(bot.SHOP, labels)
        mini_app = next(button for row in keyboard.keyboard for button in row if button.text == bot.MINI_APP)
        self.assertIsNotNone(mini_app.web_app)
        self.assertEqual(mini_app.web_app.url, "https://example.test/app/")
        self.assertEqual(keyboard.is_persistent, True)

    def test_mini_app_remains_reachable_when_url_is_not_configured(self):
        with patch.object(bot.settings, "WEBAPP_URL", ""):
            keyboard = bot.main_keyboard()

        mini_app = next(button for row in keyboard.keyboard for button in row if button.text == bot.MINI_APP)
        self.assertIsNone(mini_app.web_app)
        labels = {button.text for row in keyboard.keyboard for button in row}
        self.assertIn(bot.WALLET, labels)
        self.assertIn(bot.TRANSFER, labels)
        self.assertIn(bot.MORE, labels)
        self.assertNotIn(bot.HISTORY, labels)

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

    def test_main_menu_exposes_support_and_free_animation_games(self):
        keyboard = bot.main_keyboard()
        labels = {button.text for row in keyboard.keyboard for button in row}
        self.assertIn(bot.GAMES, labels)
        self.assertIn(bot.SUPPORT, labels)
        self.assertNotIn(bot.SHOP, labels)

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
        self.assertIn("без ставок, платежей", source)
        for emoji in ("🎲", "🎯", "🏀", "⚽", "🎳"):
            self.assertIn(emoji, source)

    def test_menu_callbacks_route_to_existing_handlers(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        self.assertIn('@dp.callback_query(F.data.startswith("menu:"))', source)
        for action in ("wallet", "transfer", "history", "account", "shop", "community", "games", "help", "miniapp", "more", "back"):
            self.assertIn(f'action == "{action}"', source)

    def test_free_social_games_are_registered_without_wagers(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        self.assertIn('Command("roulette")', source)
        self.assertIn('Command("dice")', source)
        self.assertIn('Command("coin")', source)
        self.assertIn("без ставок и денежных призов", source)

    def test_social_game_commands_are_published_to_private_and_group_menus(self):
        source = open(bot.__file__, encoding="utf-8-sig").read()
        self.assertIn('BotCommand(command="roulette"', source)
        self.assertIn('BotCommand(command="dice"', source)
        self.assertIn('BotCommand(command="coin"', source)
        self.assertIn("BotCommandScopeAllPrivateChats()", source)
        self.assertIn("BotCommandScopeAllGroupChats()", source)


if __name__ == "__main__":
    unittest.main()
