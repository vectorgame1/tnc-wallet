import re
import unittest
from pathlib import Path


class MiniAppNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (Path(__file__).resolve().parents[1] / "webapp" / "index.html").read_text(encoding="utf-8")

    def test_every_navigation_item_has_a_matching_page(self):
        navigation = set(re.findall(r'data-page="([a-z0-9_-]+)"', self.html))
        pages = set(re.findall(r'id="page-([a-z0-9_-]+)"', self.html))
        self.assertTrue(navigation)
        self.assertEqual(navigation - pages, set())

    def test_all_product_sections_are_recomposed(self):
        for page in ("home", "season", "wallet", "transfer", "history",
                     "games", "rewards", "admin", "profile"):
            self.assertIn(f'id="page-{page}"', self.html)
        self.assertIn('id="mobile-more-menu"', self.html)
        self.assertIn('data-page="home"', self.html)
        self.assertIn('id="connection-label"', self.html)
        self.assertIn('id="home-photo"', self.html)
        self.assertNotIn("img.src=user.photo_url", self.html)

    def test_season_page_is_reachable_and_has_accessible_countdown(self):
        self.assertIn('id="page-season"', self.html)
        self.assertIn('data-page="season"', self.html)
        self.assertIn('id="season-countdown"', self.html)
        self.assertIn('aria-label="Обратный отсчёт до 1 января 2027"', self.html)
        self.assertIn("Сезонные задания", self.html)

    def test_transfer_form_has_client_side_safety_checks(self):
        self.assertIn("Нельзя отправить TOKENS самому себе.", self.html)
        self.assertIn("Недостаточно средств.", self.html)
        self.assertIn("не более 6 знаков после запятой", self.html)
        self.assertIn("Завершённый перевод нельзя отменить.", self.html)

    def test_new_forest_and_copper_visual_system_replaces_old_themes(self):
        self.assertIn("--canvas:#f2f0e9", self.html)
        self.assertIn("--forest:#173b32", self.html)
        self.assertIn("TOKENS — Winter Edition", self.html)
        self.assertIn("PRIVATE ACCOUNT", self.html)
        self.assertNotIn("--blue:#2855d9", self.html)
        self.assertNotIn("TNC REDLINE visual system", self.html)
        self.assertNotIn("--gold:#ff2638", self.html)

    def test_home_uses_new_editorial_dashboard_and_architecture_photos(self):
        self.assertIn('class="home-masthead"', self.html)
        self.assertIn("Ваш счёт.", self.html)
        self.assertIn("TOKENS WINTER EDITION", self.html)
        self.assertIn("WINTER EDITION 2026", self.html)
        self.assertIn(".home-masthead-photo", self.html)
        self.assertIn("images.unsplash.com", self.html)
        self.assertNotIn("COMPLETE TNC VISUAL RESET", self.html)
        self.assertNotIn('class="crypto-orbit"', self.html)
        self.assertNotIn("coin-core", self.html)

    def test_mobile_navigation_keeps_all_sections_reachable(self):
        self.assertIn(".mobilebar{", self.html)
        self.assertIn('id="mobile-more-menu"', self.html)
        self.assertIn("mobile-more-menu", self.html)
        self.assertIn("grid-template-columns:repeat(5,minmax(0,1fr))", self.html)
        for page in ("home", "wallet", "transfer", "history", "games", "rewards", "profile", "season"):
            self.assertIn(f'data-page="{page}"', self.html)

    def test_finance_screens_have_distinct_editorial_compositions(self):
        self.assertIn("wallet-layout", self.html)
        self.assertIn("transfer-layout", self.html)
        self.assertIn("history-hero", self.html)
        self.assertIn("page-season", self.html)
        self.assertIn('id="receiver"', self.html)
        self.assertIn('id="amount"', self.html)
        self.assertIn('id="history-search"', self.html)
        self.assertIn('id="season-countdown"', self.html)
        for required_id in ("balance", "wallet-balance", "receiver", "amount", "send",
                            "history-search", "gt-balance", "weekly-leaderboard",
                            "admin-tnc-credit", "profile-id"):
            self.assertIn(f'id="{required_id}"', self.html)
        self.assertIn("Ваш счёт.", self.html)
        self.assertIn("QUICK ACCESS", self.html)
        self.assertNotIn("img.src=user.photo_url", self.html)



    def test_winter_theme_does_not_override_game_page_background(self):
        winter_css = self.html.split("/* TOKENS WINTER EDITION — seasonal visual layer", 1)[1]
        self.assertIn('body:not([data-page="games"]){background:var(--tokens-night)!important}', winter_css)
        self.assertNotIn("html,body{background:var(--tokens-night)!important}", winter_css)

    def test_winter_account_layouts_have_small_screen_fallbacks(self):
        self.assertIn("WINTER EDITION — mobile layout hardening", self.html)
        self.assertIn('@media(max-width:700px)', self.html)
        self.assertIn('@media(max-width:390px)', self.html)
        for layout in ("dashboard", "profilegrid", "wallet-layout",
                       "transfer-layout", "history-hero", "ny-event-grid"):
            self.assertIn(f".{layout}", self.html)
        self.assertIn("overscroll-behavior-x:contain", self.html)
        self.assertIn("prefers-reduced-motion:reduce", self.html)

    def test_tokens_social_games_are_available_without_stakes(self):
        self.assertIn("TOKENS SOCIAL / FREE PLAY", self.html)
        for game in ("roulette", "dice", "coin"):
            self.assertIn(f'data-social-game="{game}"', self.html)
            self.assertIn(f"'/api/social-games/'+game", self.html)
        self.assertIn("Без ставок и платного входа.", self.html)
        self.assertIn("Получено +", self.html)

    def test_new_mobile_more_drawer_keeps_secondary_pages_reachable(self):
        self.assertIn('id="mobile-more-menu"', self.html)
        self.assertIn("$('mobile-more')?.addEventListener", self.html)
        self.assertIn("$('mobile-more-menu')?.classList.remove('open')", self.html)

    def test_bot_uses_compact_reply_menu_and_secondary_destinations(self):
        bot_source = (Path(__file__).resolve().parents[1] / "bot.py").read_text(encoding="utf-8-sig")
        for label in ("Кошелёк TKS", "Перевести TKS", "История операций", "Мой аккаунт",
                      "Баланс Game Tokens", "Магазин TOKENS", "Реферальная ссылка",
                      "Открыть TOKENS", "Мини-игры", "Поддержка"):
            self.assertIn(label, bot_source)
        self.assertIn("def main_keyboard():", bot_source)
        self.assertIn("WebAppInfo(url=webapp_url)", bot_source)
        self.assertIn("def show_home(", bot_source)
        self.assertIn("create_section_image(", bot_source)
        self.assertIn("BufferedInputFile(", bot_source)
        self.assertNotIn("images.unsplash.com", bot_source)
        self.assertNotIn("photo_by_section", bot_source)
        self.assertNotIn("photo_by_operation", bot_source)
        self.assertIn("def more_keyboard():", bot_source)
        self.assertIn('F.text == MORE', bot_source)
        self.assertIn('KeyboardButton(text=MORE)', bot_source)
        self.assertIn('ReplyKeyboardMarkup(', bot_source)
        self.assertIn('async def support_ticket_handler', bot_source)
        self.assertIn('message.answer_dice(emoji=emoji)', bot_source)


if __name__ == "__main__":
    unittest.main()
