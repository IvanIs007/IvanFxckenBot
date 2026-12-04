"""Document answer edit regression tests, no Ollama or PostgreSQL required."""
import unittest
import response_edit as edits


ORIGINAL = """📚 Навыки и цели занятий из «manual.docx»:

**«Транспорт будущего»**
Рубрика: Общение
Неделя: ДЕКАБРЬ. Первая неделя.
Из документа: «Транспорт будущего»
Цель: развивать воображение, речь; закреплять навыки
безопасного поведения на проезжей части.

**«Светофор»**
Рубрика: Игровая деятельность
Неделя: ДЕКАБРЬ. Первая неделя.
Из документа: «Светофор»
Цель: закреплять правила перехода проезжей части.
Развивать выдержку.

**«Улица. Дорога»**
Рубрика: Трудовая деятельность
Неделя: ДЕКАБРЬ. Первая неделя.
Из документа: «Улица. Дорога»
Цель: развивать умения конструировать по образцам.
"""


class EditAnswerTests(unittest.TestCase):
    def setUp(self):
        self.history = [{"role": "assistant", "content": ORIGINAL}]

    def test_exact_intent(self):
        self.assertEqual(
            edits.edit_intent("оставь в этом тексте только Рубрика: Цель:"),
            "rubric_goal_only",
        )
        self.assertEqual(
            edits.edit_intent("добавь в этот текст названия занятий"),
            "include_names",
        )
        self.assertIsNone(edits.edit_intent("Найди занятия по безопасности движения"))

    def test_keep_only_rubric_goal(self):
        output = edits.edit_goal_response(
            self.history, "оставь в этом тексте только Рубрика: Цель:",
        )
        self.assertEqual(output.count("Рубрика:"), 3)
        self.assertEqual(output.count("Цель:"), 3)
        self.assertNotIn("Название занятия:", output)
        self.assertNotIn("Неделя:", output)
        self.assertIn("безопасного поведения на проезжей части", output)

    def test_recover_names_after_edited_result(self):
        stripped = edits.edit_goal_response(
            self.history, "оставь в этом тексте только Рубрика: Цель:",
        )
        history = self.history + [
            {"role": "user", "content": "оставь только рубрику и цель"},
            {"role": "assistant", "content": stripped},
        ]
        enriched = edits.edit_goal_response(
            history, "добавь в этот текст названия занятий",
        )
        self.assertEqual(enriched.count("Название занятия:"), 3)
        self.assertIn("Название занятия: «Транспорт будущего»", enriched)
        self.assertIn("Название занятия: «Улица. Дорога»", enriched)
        self.assertIn("Рубрика: Трудовая деятельность", enriched)
        self.assertNotIn("Неделя:", enriched)

    def test_no_source_does_not_invent(self):
        self.assertIsNone(edits.edit_goal_response(
            [{"role": "assistant", "content": "Не найдено."}],
            "добавь названия занятий в этот текст",
        ))


if __name__ == "__main__":
    unittest.main()
