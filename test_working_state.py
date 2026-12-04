"""Regression tests for persistent activity working state, no DB or Ollama."""
import unittest
import working_state as ws


TOPIC = "Найди занятия по безопасности дорожного движения во второй части методички"
SOURCE = [
    {
        "section_no": 1,
        "heading": "НОЯБРЬ. Четвёртая неделя. Тема: Игрушки",
        "content": "Трудовая деятельность:\n«Помоем игрушки»\nЦель: трудовые навыки.",
    },
    {
        "section_no": 2,
        "heading": "ДЕКАБРЬ. Первая неделя. Тема: Уличное движение. Правила дорожного движения",
        "content": (
            "Общение:\n«Транспорт будущего»\nЦель: развивать речь и воображение.\n"
            "«Опасности нашего двора»\nЦель: узнавать опасные места.\n\n"
            "Игровая деятельность:\n«Светофор»\nЦель: действовать по сигналу.\n"
            "«Улица. Дорога»\nЦель: соблюдать правила.\n\n"
            "Трудовая деятельность:\n«Улица. Дорога»\nЦель: конструировать по образцам."
        ),
    },
    {
        "section_no": 3,
        "heading": "ДЕКАБРЬ. Вторая неделя. Тема: Зима. Сезонные изменения в природе",
        "content": "Общение:\n«Зимняя дорога»\nЦель: говорить о зиме.",
    },
]
ANSWER = ("Занятия: «Светофор», «Транспорт будущего», "
          "«Улица. Дорога», «Опасности нашего двора».")


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.base = ws.make_workspace(5, "Ostapyuk_2_chast.docx",
                                      TOPIC, ANSWER, SOURCE)
        self.assertIsNotNone(self.base)

    def test_exact_document_week_and_duplicate_title_categories(self):
        self.assertEqual(len(self.base["items"]), 5)
        self.assertEqual(
            {item["rubric"] for item in self.base["items"]},
            {"Общение", "Игровая деятельность", "Трудовая деятельность"},
        )
        self.assertTrue(all("Первая неделя" in item["week"]
                            for item in self.base["items"]))
        self.assertFalse(any("Помоем игрушки" == item["name"]
                             for item in self.base["items"]))

    def test_goals_stay_with_own_names(self):
        titles = {(i["name"], i["rubric"]): i["goal"]
                  for i in self.base["items"]}
        self.assertIn("действовать по сигналу", titles[("Светофор", "Игровая деятельность")])
        self.assertIn("конструировать", titles[("Улица. Дорога", "Трудовая деятельность")])
        self.assertNotIn("трудовые навыки", ws.render(self.base))

    def test_sequence_hide_then_restore_names(self):
        stripped = ws.apply(self.base, "оставь в этом тексте только Рубрика: Цель:")
        self.assertEqual(stripped["visible_fields"], ["rubric", "goal"])
        self.assertEqual(stripped["items"], self.base["items"])
        restored = ws.apply(stripped, "теперь добавь названия занятий")
        self.assertEqual(restored["visible_fields"], ["name", "rubric", "goal"])
        self.assertEqual(restored["items"], self.base["items"])
        self.assertIn("Название: Светофор", ws.render(restored))
        self.assertNotIn("Неделя:", ws.render(restored))

    def test_quote_names_styling_and_reversible_view(self):
        styled = ws.apply(
            self.base, "В этом списке названия занятий сделай в ковычках"
        )
        self.assertIsNotNone(styled)
        self.assertEqual(styled["items"], self.base["items"])
        self.assertTrue(styled["quote_names"])
        self.assertIn("Название: «Светофор»", ws.render(styled))
        self.assertNotIn("Название: ««Светофор»»", ws.render(styled))
        self.assertNotIn("Название: «Светофор»", ws.render(self.base))
        removed = ws.apply(styled, "Убери кавычки вокруг названий")
        self.assertFalse(removed["quote_names"])
        self.assertEqual(removed["items"], self.base["items"])

    def test_quote_names_does_not_hide_rubrics_goals(self):
        styled = ws.apply(self.base, "Сделай названия занятий в кавычках")
        self.assertEqual(styled["visible_fields"], ["name", "rubric", "goal"])
        self.assertIn("Рубрика: Игровая деятельность", ws.render(styled))
        self.assertIn("Цель: действовать по сигналу", ws.render(styled))

    def test_source_field_not_erased_by_view_change(self):
        stripped = ws.apply(self.base, "оставь только цель")
        self.assertTrue(all("source" in item and item["source"]["document_id"] == 5
                            for item in stripped["items"]))
        self.assertEqual(self.base["visible_fields"], ["name", "rubric", "goal"])

    def test_new_lookup_not_an_edit(self):
        self.assertIsNone(ws.instruction(
            "Покажи нерегламентированную деятельность за первую неделю декабря"
        ))
        self.assertIsNone(ws.instruction(
            "Найди занятия по безопасности дорожного движения"
        ))

    def test_new_search_with_edit_words_does_not_modify_old_workspace(self):
        self.assertIsNone(ws.instruction(
            "Найди занятия и добавь названия к списку из другой методички"
        ))
        self.assertIsNone(ws.instruction(
            "Поищи занятия с названиями и целями в четвертой части"
        ))

    def test_restore_fields_without_retrieval(self):
        without_names = ws.apply(
            self.base, "оставь только рубрику и цель"
        )
        with_names = ws.apply(
            without_names, "теперь добавь названия занятий"
        )
        self.assertEqual(len(with_names["items"]), len(self.base["items"]))
        self.assertEqual(with_names["items"], self.base["items"])
        self.assertEqual(with_names["visible_fields"], ["name", "rubric", "goal"])
        all_fields = ws.apply(with_names, "верни все поля")
        self.assertEqual(all_fields["visible_fields"], ["name", "rubric", "goal", "week"])
        self.assertEqual(all_fields["items"], self.base["items"])

    def test_distinct_source_identity(self):
        duplicates = [i for i in self.base["items"] if i["name"] == "Улица. Дорога"]
        self.assertEqual(len(duplicates), 2)
        self.assertNotEqual(duplicates[0]["rubric"], duplicates[1]["rubric"])
        self.assertEqual(
            {i["source"]["section_no"] for i in duplicates}, {2}
        )

    def test_pronoun_followup(self):
        self.assertTrue(ws.is_goal_question("Какие цели у этих занятий?"))
        self.assertTrue(ws.is_rubric_question(
            "К какой нерегламентированной деятельности относятся эти занятия?"
        ))

    def test_missing_sources_fail_closed(self):
        self.assertIsNone(ws.make_workspace(5, "x.docx", TOPIC,
                                            "«Помоем игрушки»", SOURCE))
        self.assertIsNone(ws.make_workspace(5, "x.docx", TOPIC,
                                            "Нет информации", SOURCE))


if __name__ == "__main__":
    unittest.main()
