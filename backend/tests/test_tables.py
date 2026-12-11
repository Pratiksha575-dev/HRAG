"""Figures and charts worked out by code from table passages (app/tables.py), and the summary checks. No database."""
import unittest

from app import chat_service, guard, quotes, tables
from app.llm import Cut


def passage(text, filename="specimens.xlsx", doc="d1", project="Anti-fouling coating trial", chunk=1):
    return {"text": text, "filename": filename, "document_id": doc, "project_name": project, "chunk_id": chunk}


RESULTS = passage("""Sheet: Results
Specimen | Stage (days) | Adhesion (MPa) | Loss (%) | Remark
Coating A-100 | 30 | 14.2 | 2
Coating A-100 | 120 | 11.8 | 14
Coating B-200 | 30 | 16.8 | 1
Coating B-200 | 120 | 15.2 | 8
Coating C-300 | 30 | 12.5 | 4
Coating C-300 | 120 | 8.1 | 26""")
SUMMARY = passage("""Sheet: Summary
Specimen | Final adhesion (MPa) | Final loss (%)
Coating A-100 | 11.8 | 14
Coating B-200 | 15.2 | 8
Coating C-300 | 8.1 | 26
Conclusion | Coating B-200 kept the most""", chunk=2)
BUDGET = passage("""Sheet: Budget
Head of expenditure | Amount (INR lakh)
Panels and test rigs | 4.2
Sea-water exposure | 6.8
Instruments | 3.5
Staff | 9.1
Reporting | 1.4
Total | 25""", "budget.xlsx", "d2")
OTHER_BUDGET = passage("""Sheet: Budget
Head of expenditure | Amount (INR lakh)
Staff | 20.3
Instruments | 5""", "fatigue_budget.xlsx", "d3", "Alloy fatigue study")
EVERYTHING = [RESULTS, SUMMARY, BUDGET]


class TableAnswerTests(unittest.TestCase):
    def ask(self, question, passages=EVERYTHING):
        result = tables.answer(question, passages)
        self.assertIsNotNone(result, question)
        return result

    def test_difference_between_two_named_rows(self):
        r = self.ask("What is the difference in loss % of coating A and coating B?")
        self.assertIn("6 percentage points", r.text)
        self.assertIn("Coating A-100 is higher", r.text)

    def test_total_matches_the_rows_and_names_each(self):
        r = self.ask("What is the total budget of the anti-fouling coating trial?")
        self.assertIn("The total budget is 25 INR lakh", r.text)
        self.assertIn("Sea-water exposure: 6.8 INR lakh", r.text)
        self.assertEqual(r.used[0]["filename"], "budget.xlsx")

    def test_highest_loss_and_a_remark_row_is_not_data(self):
        r = self.ask("Which specimen lost the most adhesion?")
        self.assertTrue(r.text.startswith("Coating C-300"))
        self.assertNotIn("Conclusion", r.text)

    def test_degraded_fastest_means_the_most_loss(self):
        self.assertTrue(self.ask("Which coating degraded the fastest?").text.startswith("Coating C-300"))
        self.assertTrue(self.ask("Which coating degraded the slowest?").text.startswith("Coating B-200"))
        only = passage("Specimen | Adhesion (MPa)\nCoating A | 11\nCoating B | 15", "adhesion.csv")
        self.assertIsNone(tables.answer("Which coating degraded the fastest?", [only]))

    def test_average_uses_every_stage(self):
        self.assertIn("10.3 MPa", self.ask("What is the average adhesion of coating C?").text)

    def test_average_of_the_final_figures_takes_the_last_stage_only(self):
        r = self.ask("What is the average final adhesion of the coatings?", [RESULTS])
        self.assertIn("11.7 MPa, over 3 figures", r.text)

    def test_a_column_row_by_row(self):
        r = self.ask("What is the loss % of each coating?", [RESULTS])
        for line in ("Coating A-100 (at 120 days): 14%", "Coating B-200 (at 120 days): 8%",
                     "Coating C-300 (at 120 days): 26%"):
            self.assertIn(line, r.text)
        self.assertIsNone(tables.answer("What is the warranty of each coating?", [RESULTS]))

    def test_line_chart_over_time(self):
        chart = self.ask("Draw a line chart of adhesion against time").charts[0]
        self.assertEqual((chart["type"], chart["labels"]), ("line", ["30", "120"]))
        self.assertEqual([s["name"] for s in chart["series"]], ["Coating A-100", "Coating B-200", "Coating C-300"])
        self.assertEqual(chart["series"][2]["values"], [12.5, 8.1])

    def test_pie_leaves_out_the_total_row(self):
        chart = self.ask("Make a pie chart of the budget").charts[0]
        self.assertEqual((chart["type"], sum(chart["series"][0]["values"])), ("pie", 25.0))

    def test_two_projects_are_compared_on_the_same_column(self):
        r = self.ask("What is the difference in total budget between the Anti-fouling coating trial and the Alloy fatigue study?",
                     [RESULTS, BUDGET, OTHER_BUDGET])
        self.assertIn("by 0.3 INR lakh", r.text)

    def test_profit_is_not_invented_from_costs(self):
        self.assertIn("cannot be worked out", self.ask("What is the overall profit this month?", [BUDGET]).text)

    def test_profit_from_revenue_and_cost(self):
        sales = passage("Month | Revenue (INR) | Cost (INR)\nOctober 2026 | 500 | 300\nNovember 2026 | 900 | 350", "sales.csv")
        self.assertIn("550", self.ask("What is the overall profit this month?", [sales]).text)

    def test_words_alone_are_left_to_the_model(self):
        for question in ("Why was the trial carried out?", "Who leads the project?"):
            self.assertFalse(tables.may_apply(question) and tables.answer(question, EVERYTHING), question)


class QuoteTests(unittest.TestCase):
    """The safety net for a model that says no to something the passages do say."""
    REVIEW = passage("Slide 2: Key findings\n- Coating B-200 kept the highest adhesion after 120 days\n"
                     "- Next step: repeat with a longer exposure", "review.pptx")
    REPORT = passage("2. Method\nEach specimen was measured at 30, 60, 90 and 120 days.", "report.pdf", "d2")

    def test_lines_are_quoted_as_written_with_their_source(self):
        text, used = quotes.find("What are the next steps for the anti-fouling coating trial?", [self.REPORT, self.REVIEW])
        self.assertIn("- Next step: repeat with a longer exposure [1]", text)
        self.assertEqual([u["filename"] for u in used], ["review.pptx"])

    def test_a_word_the_passages_never_use_means_no_answer(self):
        for question in ("What is the warranty period of coating B?", "What colour is the coating?",
                         "Tell me about the anti-fouling coating trial"):
            self.assertIsNone(quotes.find(question, [self.REPORT, self.REVIEW]), question)


class LengthLimitTests(unittest.TestCase):
    def test_a_reply_stopped_by_the_limit_ends_on_a_whole_sentence(self):
        class Model:
            def chat_stream(self, messages, max_tokens=None):
                yield "Alloy Y-22 lasted longest. It lost 3 percent.\n\n### Next steps\nThe next ste"
                yield Cut()

        out = []
        events = chat_service._write(Model(), [], {}, out)
        try:
            while True:
                next(events)
        except StopIteration as end:
            self.assertTrue(end.value)
        self.assertEqual(out[0], "Alloy Y-22 lasted longest. It lost 3 percent.")


class SummaryGuardTests(unittest.TestCase):
    SOURCE = "Coating B-200 kept 15.2 MPa after 120 days."

    def test_paraphrase_stays_and_invented_figures_go(self):
        g = guard.check_summary("**Results**\n- B-200 held on best, with 15.2 MPa after 120 days [1].\n"
                                "- It cost 40 lakh [1].", self.SOURCE, 1)
        self.assertIn("held on best", g.answer)
        self.assertNotIn("40 lakh", g.answer)

    def test_empty_parts_lose_their_heading_and_named_points_become_headings(self):
        g = guard.check_summary("- Results\n- 15.2 MPa after 120 days [1].\n\n**Money**\n- No financial information is "
                                "provided in the report.", self.SOURCE, 1)
        self.assertEqual(g.answer, "**Results**\n- 15.2 MPa after 120 days [1].")


if __name__ == "__main__":
    unittest.main()
