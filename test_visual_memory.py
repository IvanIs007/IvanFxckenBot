"""Regression tests: universal image understanding and grounded corrections."""
import unittest
import visual_memory as vm


class VisualContextTests(unittest.TestCase):
    def setUp(self):
        self.history = [
            {"role": "user", "content": "[Изображение] Сколько снялось, если было $10?"},
            {"role": "assistant", "content": "Ошибочный ответ про сумму оплаты."},
        ]
        self.observation = (
            "Скриншот личного кабинета. "
            "Подпись 'Total available' соответствует '$9.87'. "
            "Подпись 'Amount' соответствует '10'. "
            "Подпись 'Total due' соответствует '$10.5'."
        )

    def test_followup_corrects_previous_wrong_interpretation(self):
        question = "Не обращай внимания на сумму оплаты. Речь идёт о текущем балансе."
        self.assertTrue(vm.is_image_followup(question, self.history, True))
        prompt = vm.reasoning_request(
            self.observation, question, "Сколько снялось, если было $10?",
        )
        self.assertIn("Total available", prompt)
        self.assertIn("$9.87", prompt)
        self.assertIn("Total due", prompt)
        self.assertIn("было $10", prompt)
        self.assertIn("Речь идёт о текущем балансе", prompt)
        self.assertNotIn("Ошибочный ответ про сумму оплаты.", prompt)

    def test_new_dialog_no_cross_contamination(self):
        self.assertFalse(vm.is_image_followup(
            "Какие навыки они развивают?", [], False
        ))
        self.assertFalse(vm.is_image_followup(
            "Что на фото?", self.history, False
        ))

    def test_forest_photo_no_financial_prejudice(self):
        prompt = vm.observation_focus("Какие деревья видны в лесу?")
        self.assertIn("Какие деревья", prompt)
        self.assertNotIn("total available", prompt.lower())
        self.assertNotIn("total due", prompt.lower())
        self.assertNotIn("баланс", vm.REASONING_SYSTEM.lower())

    def test_unrelated_question_not_hijacked(self):
        self.assertFalse(vm.is_image_followup(
            "Найди занятия по дорожной безопасности в методичке",
            self.history, True,
        ))
        self.assertFalse(vm.is_image_followup(
            "Привет, как твои дела?", self.history, True,
        ))

    def test_short_followup_after_image(self):
        self.assertTrue(vm.is_image_followup(
            "А почему?", self.history, True,
        ))
        self.assertTrue(vm.is_image_followup(
            "Сколько снялось?", self.history, True,
        ))
        self.assertTrue(vm.is_image_followup(
            "Проверь ещё раз, ты ошибся", self.history, True,
        ))

    def test_document_mode_only_explicit_image_reference(self):
        self.assertFalse(vm.is_image_followup(
            "Какие цели у этих занятий?", self.history, True,
            allow_implicit=False,
        ))
        self.assertTrue(vm.is_image_followup(
            "Обрати внимание на этот скриншот", self.history, True,
            allow_implicit=False,
        ))

    def test_image_turn_marker_keeps_followups_but_not_unrelated_topic(self):
        image_thread = self.history + [
            {"role": "user", "content": "[Уточнение изображения] Не про оплату"},
            {"role": "assistant", "content": "Исправленный ответ"},
        ]
        self.assertTrue(vm.is_image_followup("А почему?", image_thread, True))
        unrelated = image_thread + [
            {"role": "user", "content": "Найди главу из методички"},
            {"role": "assistant", "content": "Найдена глава"},
        ]
        self.assertFalse(vm.is_image_followup("А почему?", unrelated, True))
        self.assertTrue(vm.is_image_followup("На фото что было?", unrelated, True))

    def test_forget_image_exchanges_keeps_normal_chat(self):
        turns = self.history + [
            {"role": "user", "content": "[Уточнение изображения] Уточни число"},
            {"role": "assistant", "content": "Исправленный ответ"},
            {"role": "user", "content": "Как дела?"},
            {"role": "assistant", "content": "Обычный ответ"},
        ]
        cleaned = vm.strip_visual_exchanges(turns)
        self.assertEqual(cleaned, [
            {"role": "user", "content": "Как дела?"},
            {"role": "assistant", "content": "Обычный ответ"},
        ])

    def test_old_image_not_implicit_context(self):
        old = self.history + [
            {"role": "user", "content": "Вопрос о другом"},
            {"role": "assistant", "content": "Ответ"},
            {"role": "user", "content": "Ещё одна тема"},
            {"role": "assistant", "content": "Ответ"},
            {"role": "user", "content": "Другой разговор"},
            {"role": "assistant", "content": "Ответ"},
            {"role": "user", "content": "Ещё сообщение"},
            {"role": "assistant", "content": "Ответ"},
        ]
        self.assertFalse(vm.is_image_followup("А почему?", old, True))
        self.assertTrue(vm.is_image_followup("Что было на фото?", old, True))

    def test_no_user_content_from_fake_assistant(self):
        history = self.history + [
            {"role": "user", "content": "Не про оплату"},
            {"role": "assistant", "content": "Неверная интерпретация"},
            {"role": "user", "content": "Сейчас про остаток"},
        ]
        self.assertEqual(
            vm.recent_refinements(history),
            ["Не про оплату", "Сейчас про остаток"],
        )


if __name__ == "__main__":
    unittest.main()
