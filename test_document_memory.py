"""Regression tests for grounded activity classification, no Ollama required."""
import unittest

import document_memory as dm


class DocumentGroundingTests(unittest.TestCase):
    def setUp(self):
        self.sections = [
            {"heading": "НОЯБРЬ. Четвёртая неделя. Тема: Игрушки",
             "content": "Трудовая деятельность:\n«Помоем игрушки»\nЦель: трудовые навыки."},
            {"heading": "ДЕКАБРЬ. Первая неделя. Тема: Уличное движение. Правила дорожного движения",
             "content": ("Общение:\n«Транспорт будущего»\nЦель: развивать речь.\n\n"
                         "Игровая деятельность:\n«Улица. Дорога»\n"
                         "Цель: закрепить правила дорожного движения.\n"
                         "«Светофор»\nЦель: действовать по сигналу.")},
            {"heading": "ДЕКАБРЬ. Вторая неделя. Тема: Зима. Сезонные изменения в природе",
             "content": "Общение:\n«дорога»\nЦель: понимать смену сезонов."},
        ]
        self.query = "Найди занятия по безопасности дорожного движения во второй части методички"
        self.rows = [{"content": "«Помоем игрушки» «Транспорт будущего» «Улица. Дорога» «Светофор» «дорога»"}]
        self.answer = "В документе: «Транспорт будущего», «Улица. Дорога», «Светофор»."

    def test_scoped_classification(self):
        result = dm.classify_activity_titles(
            self.rows, self.sections, topic=self.query, answer_text=self.answer
        )
        self.assertEqual(
            {(row["title"], row["category"]) for row in result},
            {("Транспорт будущего", "Общение:"),
             ("Улица. Дорога", "Игровая деятельность:"),
             ("Светофор", "Игровая деятельность:")},
        )
        self.assertTrue(all("Первая неделя" in row["week"] for row in result))

    def test_no_answer_titles_does_not_invent(self):
        result = dm.classify_activity_titles(
            self.rows, self.sections, topic=self.query, answer_text="Нет данных."
        )
        self.assertEqual(result, [])

    def test_skills_only_same_week(self):
        goals = dm.activity_goal_excerpts(self.sections, self.query, self.answer)
        self.assertEqual(len(goals), 3)
        self.assertFalse(any("Помоем игрушки" in row["excerpt"] for row in goals))
        self.assertFalse(any("смену сезонов" in row["excerpt"] for row in goals))

    def test_add_categories_preserves_original_answer(self):
        original = "1. «Транспорт будущего»\\nЦель: развивать речь.\\n2. «Светофор»."
        result = dm.classify_activity_titles(
            self.rows, self.sections, topic=self.query, answer_text=original,
        )
        enriched = dm.append_activity_categories(original, result, "part2.docx")
        self.assertTrue(enriched.startswith(original))
        self.assertIn("«Светофор»: Игровая деятельность", enriched)
        self.assertIn("«Транспорт будущего»: Общение", enriched)
        self.assertNotIn("Помоем игрушки", enriched)

    def test_double_quoted_activity_titles(self):
        original = 'Цели: ("Транспорт будущего"), ("Светофор")'
        result = dm.classify_activity_titles(
            self.rows, self.sections, topic=self.query, answer_text=original,
        )
        self.assertEqual(len(result), 2)

    def test_skills_have_no_fabricated_fragment_ids(self):
        self.assertTrue(dm.wants_activity_skills("Какие навыки они развивают?"))
        goals = dm.activity_goal_excerpts(self.sections, self.query, self.answer)
        rendered = "\\n".join(
            f"{goal['title']}: {goal['excerpt']}" for goal in goals
        )
        self.assertNotIn("Фрагмент 1", rendered)
        self.assertIn("закрепить правила", rendered)

    def test_followup_detection(self):
        self.assertTrue(dm.is_search_followup("Какие навыки они развивают?"))
        self.assertTrue(dm.is_search_followup("А теперь объясни подробнее"))
        self.assertFalse(dm.is_search_followup("Найди профессии, связанные с техникой"))


if __name__ == "__main__":
    unittest.main()
