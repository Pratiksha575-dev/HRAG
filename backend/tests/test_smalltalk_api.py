"""Chat manners: greetings and help answered at once, suggestions built only from readable documents, follow-ups,
and clearly marked general-knowledge answers (never when documents or restricted content match)."""
import json
import unittest
from unittest import mock

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import answering, cli, db, general, smalltalk, suggest  # noqa: E402
from app.guard import check_answer, is_non_answer, strip_markup  # noqa: E402
from app.llm import FakeLLM, LLMError  # noqa: E402
from app.main import create_app  # noqa: E402
from app.profile import DEFAULTS  # noqa: E402


class SmallTalkRules(unittest.TestCase):
    def test_everyday_phrases_are_recognised(self):
        for text, kind in (("hi", "greet"), ("Hello there!", "greet"), ("hiii", "greet"), ("Good morning sir", "greet"),
                           ("namaste", "greet"), ("how are you?", "how"), ("Thank you so much!", "thanks"),
                           ("thanks a lot", "thanks"), ("ok", "ack"), ("great, thanks", "thanks"), ("bye", "bye"),
                           ("help", "help"), ("What can you do?", "help"), ("hello, what can you do?", "help"),
                           ("What can I see?", "access"), ("who am i", "access"), ("what is my access level", "access")):
            self.assertEqual(smalltalk.detect(text), kind, text)

    def test_real_questions_are_never_swallowed(self):
        for text in ("Hi, what is the budget of the turbine project?", "thanks, now show me the salary review",
                     "help me find the patent number", "what can i see about the genomics trial",
                     "Good results in the coating trial?", "ok what is the licence fee", "hello 4821",
                     "What is the capital of France?", ""):
            self.assertIsNone(smalltalk.detect(text), text)
        self.assertEqual(smalltalk.without_greeting("Hello team, what is the wear rate?"), "what is the wear rate?")
        self.assertEqual(smalltalk.without_greeting("highlights of the project"), "highlights of the project")
        self.assertEqual(smalltalk.first_name("Dr. Meera Rao", "x"), "Dr. Rao")
        self.assertEqual(smalltalk.first_name("Anita Das", "x"), "Anita")

    def test_only_plainly_general_questions_qualify(self):
        labels = dict(DEFAULTS, org_short_name="NIART")
        for q in ("What is a perovskite?", "Explain how a heat pump works", "What is the capital of France?"):
            self.assertTrue(general.is_general(q, labels), q)
        for q in ("What is our budget?", "What is the status of the Zephyr project?", "Explain the NIART structure",
                  "What is the salary of the director?", "what is purchase order 48213", "Write me a poem", "Zephyr?"):
            self.assertFalse(general.is_general(q, labels), q)
        self.assertEqual(general.clean("NOT_GENERAL"), "")
        self.assertEqual(general.clean("A mineral family [1]."), "A mineral family .")

    def test_rambling_not_found_replies_are_recognised_but_real_answers_are_not(self):
        ramble = ("Could not find any information on the menu in the available documents.\n\n"
                  "- No information on the menu is provided.\n- The document does not mention it [1].\n- [1]")
        self.assertTrue(is_non_answer(ramble))
        self.assertTrue(is_non_answer("I could not find that in the documents available to you."))
        self.assertTrue(is_non_answer("There is no information on the menu today.\n- The document focuses on benefits."))
        self.assertEqual(check_answer("Fruit set doubled [1].\n\n[1] notes.pdf\n[2] other_file.txt", "x", 2).answer,
                         "Fruit set doubled [1].")
        for real in ("No data was lost during the trial [1].", "The yield rose by 12 percent [1].",
                     "I could not find the exact date.\n- The pilot cost 45 lakh [1]",
                     "The documents do not mention a date.\nHowever the pilot has started [1].",
                     "I could not find the price, but the trial doubled the fruit set [1].\n- Rows were in a greenhouse [1]",
                     "The report does not mention delays; the pilot finished on time [1]."):
            self.assertFalse(is_non_answer(real), real)
        self.assertEqual(check_answer("- Fruit set doubled [1]\n- [1]", "fruit set doubled", 1).answer,
                         "- Fruit set doubled [1]")

    def test_only_the_sentence_with_an_unwritten_figure_is_left_out(self):
        sources = "Baseline error 4.8 percent. New model error 3.1 percent."
        good = check_answer("The new model is better [1].\n- Baseline: 4.8 percent [1]\n- New: 3.1 percent [1]\n"
                            "That is 1.7 points better [1].", sources, 1)
        self.assertTrue(good.ok)
        self.assertNotIn("1.7", good.answer)
        self.assertIn("3.1 percent", good.answer)
        self.assertIn("left out", good.answer)
        self.assertEqual(good.reasons, ["figure not in sources: 1.7"])
        half = check_answer("Error fell to 3.1 percent from 4.8 [1]. That is 1.7 lower [1]. Within 0.5 of it [1]. "
                            "Held for a year [1].", "Error fell to 3.1 percent from 4.8. Held for a year.", 1)
        self.assertTrue(half.ok, half.reasons)                           # the answer itself stands, the sums go
        self.assertNotRegex(half.answer, r"1\.7|0\.5")
        for bad in ("The budget is 123456789 dollars [1].",                                   # nothing else to show
                    "It is 9.9 percent [1]. It was 8.8 percent [1]. Fine [1]. Good [1].",     # half or more is wrong
                    "Baseline 4.8 percent [1]. New 3.1 percent [1]. Mail x@y.org for 1.7 [1]."):   # not only figures
            self.assertFalse(check_answer(bad, sources, 1).ok, bad)

    def test_follow_ups_ask_which_project_only_when_unclear(self):
        options, clarify = suggest.follow_ups("what are the risks?", ["Alpha Coating", "Beta Turbine"])
        self.assertTrue(clarify)
        self.assertEqual(options[0], "What does the Alpha Coating project say about this?")
        options, clarify = suggest.follow_ups("What is the budget of the Beta Turbine?", ["Alpha Coating", "Beta Turbine"])
        self.assertFalse(clarify)
        self.assertTrue(all("Beta Turbine" in o and "budget" not in o.lower() for o in options))
        self.assertEqual(suggest.follow_ups("anything", []), ([], False))


class AnswerStyleRules(unittest.TestCase):
    def test_requests_for_detail_are_recognised(self):
        for text in ("explain in detail", "Explain that in more detail please", "can you elaborate?", "tell me more",
                     "give me a detailed explanation"):
            self.assertTrue(answering.wants_detail(text) and answering.only_asks_for_detail(text), text)
        for text in ("Explain the saffron trial in detail", "tell me more about the licence fee"):
            self.assertTrue(answering.wants_detail(text), text)
            self.assertFalse(answering.only_asks_for_detail(text), text)
        for text in ("What is the budget?", "Which results are reported?", "explain the trial"):
            self.assertFalse(answering.wants_detail(text), text)

    def test_a_detailed_account_of_a_project_is_not_given_fixed_opening_words(self):
        passages = [{"text": "panels over crops", "filename": "pv_pilot.pdf", "project_name": "Agri-PV Baramati Pilot"}]
        question = "What is the Agri-PV Baramati Pilot about?"
        self.assertIn("Begin your reply", answering.instructions(question, passages))
        self.assertNotIn("Begin your reply", answering.instructions(question, passages, detail=True))

    def test_a_question_that_names_no_subject_leans_on_the_one_before(self):
        for text in ("What risks are noted?", "and the budget?", "How much was the funding?", "what are the results",
                     "Explain the risks in detail"):
            self.assertTrue(answering.leans_on_previous(text), text)
        for text in ("What is the budget for MotorSense?", "Which risks does the saffron trial face?",
                     "What is the leave policy?", "explain in detail", "hello"):
            self.assertFalse(answering.leans_on_previous(text), text)
        self.assertEqual(answering.about_project("Explain the risks in detail", "Vanilla Pollination"),
                         "Explain the risks in the Vanilla Pollination project?")

    def test_a_named_project_keeps_the_answer_on_that_project(self):
        passages = [{"text": "panels over crops", "filename": "pv_pilot.pdf", "project_name": "Agri-PV Baramati Pilot"},
                    {"text": "drone scouting results", "filename": "flights.pdf", "project_name": "AgriSwarm Crop-Scouting Drones"},
                    {"text": "AgriSwarm flights are logged monthly", "filename": "memo.pdf", "project_name": None}]
        about = answering.focus("What results has the AgriSwarm project reported?", passages, 4)
        self.assertEqual([p["filename"] for p in about], ["flights.pdf", "memo.pdf"])
        self.assertEqual(len(answering.focus("what results are reported on crops?", passages, 4)), 3)
        self.assertTrue(answering.names_project("how is the grid load work going", "Grid Load Forecasting"))
        self.assertFalse(answering.names_project("what is the load on the server", "Grid Load Forecasting"))

    def test_claims_the_sources_do_not_make_are_cut(self):
        sources = ("Monsoon wind above 30 km/h grounded the swarm on 9 mornings.\n"
                   "Battery endurance is 24 minutes per sortie.\n"
                   "Coverage of the 40 hectares took 41 minutes with five drones.")
        draft = ("Monsoon wind above 30 km/h grounded the swarm on 9 mornings.\n"
                 "- The limited battery endurance resulted in a 41 minute coverage time with five drones.\n"
                 "- This is a noteworthy achievement for the team.\n"
                 "- The report does not give further details on next steps.\n"
                 "- Battery endurance is 24 minutes per sortie.")
        g = check_answer(draft, sources, 1)
        self.assertTrue(g.ok)
        self.assertEqual(g.answer, "Monsoon wind above 30 km/h grounded the swarm on 9 mornings.\n"
                                   "- Battery endurance is 24 minutes per sortie.")
        self.assertEqual(len(g.reasons), 3)
        stated = "Monsoon wind above 30 km/h caused the swarm to be grounded on 9 mornings."   # one source says it
        self.assertEqual(check_answer(stated, sources, 1).answer, stated)
        self.assertFalse(check_answer("The wind led to a loss of the research funding.", sources, 1).ok)

    def test_a_plain_no_is_recognised(self):
        for text in ("I'm sorry, I could not find that information in the documents available to you.",
                     "I am sorry, but I couldn't find any source for this.", "I am sorry, I have no information regarding this.",
                     "No, I could not find that in the documents available to you.", "No.",
                     "The maximum payload is not mentioned in the documents."):
            self.assertTrue(is_non_answer(text), text)
        for text in ("Coverage took 41 minutes; the payload is not stated in the documents.",
                     "No, but the brief says five drones are used."):
            self.assertFalse(is_non_answer(text), text)

    def test_figures_just_given_survive_the_lines_that_deny_them(self):
        # written by llama3.2 for an owner asking for a cost and a supplier price: the whole answer used to be dropped
        source = ("The cost model shows cell cost of INR 6,100 per kWh at 100 MWh production, using cathode powder from "
                  "our preferred supplier Konkan Advanced Materials at INR 740 per kg.")
        draft = ("The cell cost per kWh is INR 6,100 at 100 MWh production.\n\n"
                 "- The cathode supplier price is INR 740 per kg.\n"
                 "- No specific information is available on the cathode supplier price in the documents available to you.\n"
                 "- No further details on the cathode supplier are mentioned in the documents.\n"
                 "- No comparison or context is provided regarding the cathode supplier price.")
        self.assertFalse(is_non_answer(draft))
        g = check_answer(draft, source, 1)
        self.assertEqual((g.ok, is_non_answer(g.answer)), (True, False), g.reasons)
        self.assertEqual(g.answer, "The cell cost per kWh is INR 6,100 at 100 MWh production.\n\n"
                                   "- The cathode supplier price is INR 740 per kg.")
        # two things it never told are still a no, figure or not
        self.assertTrue(is_non_answer("The trial ran in 2025.\n- No warranty information is available.\n"
                                      "- No warranty period is mentioned."))

    def test_an_invented_answer_that_then_admits_silence_is_a_no(self):
        draft = ("The forecasting model is written in Python.\n- The sources do not mention any specific programming "
                 "language.\n- No programming language is specified in the available documents.")
        self.assertTrue(is_non_answer(draft))
        self.assertTrue(is_non_answer("No information is available in the documents about farmers who bought it."))
        self.assertFalse(is_non_answer("No serious adverse events were found in the trial."))
        sources = "The forecasting model runs on a single CPU server."
        self.assertFalse(check_answer("The forecasting model is written in Python.", sources, 1).ok)
        kept = check_answer("The forecasting model runs on a single CPU server.", sources, 1)
        self.assertEqual((kept.ok, kept.reasons), (True, []))

    def test_a_target_is_not_reported_as_exceeded_unless_a_source_says_so(self):
        src = ("Keep the cost of a five-drone kit below INR 9 lakh.\nWater stress was detected 6.1 days on average "
               "before visible wilting, exceeding the 5-day target.")
        real = "Water stress was detected 6.1 days on average before visible wilting, exceeding the 5-day target [1]."
        made_up = "The cost of a five-drone kit exceeds the target of INR 9 lakh [1]."
        out = check_answer(f"{real} {made_up}", src, 1)
        self.assertEqual((out.ok, out.answer), (True, real))
        self.assertFalse(check_answer(made_up, src, 1).ok)

    def test_a_heading_stays_with_the_list_under_it(self):
        from app.chunking import chunk_text
        text = "Why sodium\n\n" + "Sodium is cheap. " * 40 + "\n\nTargets\n\n" + "- 140 Wh/kg at cell level.\n" * 12
        chunks = chunk_text(text)
        self.assertEqual(len(chunks), 2, chunks)
        self.assertTrue(chunks[1].startswith("Targets\n\n- 140"), chunks[1][:40])
        self.assertNotIn("Targets", chunks[0])
        long = chunk_text("Intro text here.\n\n4. Issues\n\n- " + "The swarm was grounded by wind. " * 40)
        self.assertTrue(long[1].startswith("4. Issues\n\n- The swarm"), long)

    def test_a_reply_never_opens_with_a_curt_no(self):
        out = strip_markup("No, I could not find that in the documents available to you. The trial used 12 rows [1].")
        self.assertTrue(out.startswith("I could not find"), out)
        self.assertEqual(strip_markup("No, the pilot was not delayed [1]."), "No, the pilot was not delayed [1].")

    def test_table_rows_carry_their_column_names(self):
        table = "Measured:\n\nMetric | Target | Measured\nDensity | 140 | 146\nCycles | 4,000 | 3,650\n\nNotes."
        self.assertEqual(answering.spell_out_tables(table),
                         "Measured:\n\nDensity: Target 140; Measured 146.\nCycles: Target 4,000; Measured 3,650.\n\nNotes.")
        headless = "Density | 140 | 146\nCycles | 4,000 | 3,650"      # the heading is in another passage: leave alone
        self.assertEqual(answering.spell_out_tables(headless), headless)

    def test_run_on_points_and_repeats_are_tidied(self):
        said = "The trial reported that water stress was found six days before the leaves wilted."
        tidy = strip_markup(f"{said} - The second point. [1] - The third point.\n\n{said}\n\nCover took 5 - 7 days.")
        self.assertEqual(tidy, f"{said}\n- The second point. [1]\n- The third point.\n\nCover took 5 - 7 days.")

    def test_a_detailed_reply_cannot_smuggle_in_what_no_source_says(self):
        source = ("Keep the cost of a five-drone kit below INR 9 lakh. Farmers lose yield to pests. "
                  "The forecasting model learns from SCADA readings. No incidents were recorded during the trial.")
        # a made-up tool, followed by the model's own refusal
        made_up = ("- The model is implemented using the PyTorch library.\n- The model is trained using PyTorch.\n\n"
                   "No, I could not find that in the documents available to you.")
        g = check_answer(made_up, source, 1)
        self.assertTrue(g.ok and is_non_answer(g.answer), g.answer)
        # "none of them" presented as fact, then admitted to be unknown
        none = ("No farmers have bought the drone kit.\n\n- \n- \nNo information is available in the documents about "
                "the number of farmers.")
        self.assertTrue(is_non_answer(none))
        g = check_answer("Farmers lose yield to pests. No farmers have bought the drone kit.", source, 1)
        self.assertEqual(g.answer, "Farmers lose yield to pests.")
        # a limit turned into a finding
        g = check_answer("Farmers lose yield to pests. The cost of a five-drone kit is above INR 9 lakh.", source, 1)
        self.assertEqual(g.answer, "Farmers lose yield to pests.")
        for stated in ("No incidents were recorded during the trial.", "Farmers lose yield to pests."):
            self.assertEqual(check_answer(stated, source, 1).answer, stated)
        self.assertEqual(strip_markup("Points:\n- \n- Farmers lose yield."), "Points:\n- Farmers lose yield.")

    def test_a_point_that_repeats_the_opening_is_dropped(self):
        first = "CDTRS is a desktop application that digitises the receipt and closure of official correspondence."
        said = (f"{first}\n\n- It is a desktop application that digitises the receipt and closure of official "
                "correspondence [2].\n- It is not a desktop application that digitises the receipt of letters.\n"
                "- It runs on the office network.")
        self.assertEqual(strip_markup(said), f"{first}\n\n- It is not a desktop application that digitises the receipt "
                                             "of letters.\n- It runs on the office network.")

    def test_asking_what_something_is_leads_with_its_summary(self):
        def passage(text, filename="CDTRS_Report.docx"):
            return {"text": text, "filename": filename, "project_name": None}
        found = [passage("The standard flow is:\n\nThe secretary closes it."), passage("Introduction\n\nLetters pile up."),
                 passage("Intended audience\n\nDepartment heads."), passage("Executive Summary\n\nCDTRS tracks letters."),
                 passage("Executive Summary\n\nPayroll runs monthly.", "payroll.docx")]
        for asked in ("explain what is CDTRS ?", "What is CDTRS?", "tell me about CDTRS", "explain CDTRS in detail"):
            order = [p["text"].split("\n")[0] for p in answering.focus(asked, found, 3)]
            self.assertEqual(order, ["Executive Summary", "Introduction", "The standard flow is:"], asked)
        # an ordinary question keeps the order search gave, and a long list of passages is not reshuffled for it
        for asked in ("what is the closing step?", "explain how CDTRS routes a letter to two departments at once",
                      "what is the budget of CDTRS?", "who closes a document in CDTRS?"):
            self.assertEqual(answering.focus(asked, found, 3)[0]["text"], found[0]["text"], asked)

    def test_an_answer_opens_on_what_was_asked(self):
        drone = "AgriSwarm Crop-Scouting Drones"
        passages = [{"text": "Farmers lose yield; drones scout fields.", "filename": "brief.pdf", "project_name": drone},
                    {"text": "Field trial results: stress found 6 days early.", "filename": "report.pdf", "project_name": drone}]
        asked = "What results has the AgriSwarm project reported?"
        self.assertEqual([p["filename"] for p in answering.focus(asked, passages, 4)], ["report.pdf", "brief.pdf"])
        self.assertEqual(answering.focus(asked, passages, 1)[0]["filename"], "report.pdf")
        self.assertEqual(answering.focus("what is the AgriSwarm project about?", passages, 4)[0]["filename"], "brief.pdf")
        for detail in (False, True):
            how = answering.instructions(asked, passages, detail)
            risks = answering.instructions("What risks are noted for AgriSwarm?", passages, detail)
            self.assertEqual("add every one of them" in risks, detail)
            self.assertNotIn("until that is covered", risks)
            self.assertIn('"The AgriSwarm Crop-Scouting Drones project reported"', how)
            self.assertIn("results", how)
        self.assertIn('"The KIN-7 Inhibitor Programme is"', answering.instructions(
            "What is the KIN-7 programme about?", [{"text": "x", "filename": "f", "project_name": "KIN-7 Inhibitor Programme"}]))
        # two projects and neither named, or an ordinary question: no opening words are put in the model's mouth
        mixed = passages + [{"text": "results of panels", "filename": "pv.pdf", "project_name": "Agri-PV Baramati Pilot"}]
        self.assertNotIn("Begin your reply", answering.instructions("which results were reported?", mixed))
        self.assertNotIn("Begin your reply", answering.instructions("How long does the battery last?", passages))
        self.assertNotIn("Begin your reply", answering.instructions("How accurate is the AgriSwarm project?", passages))
        # another project's paper that merely mentions the one asked about must not lend it its aims or figures
        other = {"text": "AgriSwarm will use our forecasts.", "filename": "grid.pdf", "project_name": "Grid Load Forecasting"}
        self.assertNotIn("grid.pdf", [p["filename"] for p in answering.focus(asked, passages + [other], 6)])


class Spy(FakeLLM):
    def __init__(self, reply=None, error=None):
        super().__init__()
        self.calls, self.reply, self.error = 0, reply, error

    def chat(self, messages, max_tokens=None):
        self.calls += 1
        self.last_messages, self.last_max_tokens = messages, max_tokens
        if self.error:
            raise self.error
        return self.reply if self.reply is not None else super().chat(messages, max_tokens)


class ChatMannersApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.tok = {"hq": cls.login("hq")}
        b = cls.post("hq", "/org/branches", {"name": "SM Lab"})
        d = cls.post("hq", "/org/departments", {"branch_id": b["id"], "name": "SM Orchids"})
        other = cls.post("hq", "/org/departments", {"branch_id": b["id"], "name": "SM Lichens"})
        for name, role, dept, full in (("sm_hod", "hod", d, "Dr. Lata Orchid"), ("sm_emp", "employee", d, "Ravi Orchid"),
                                       ("sm_out", "employee", other, "Uma Lichen")):
            cls.post("hq", "/org/users", {"username": name, "password": PW, "role": role, "full_name": full,
                                          "dept_id": dept["id"]})
            cls.tok[name] = cls.login(name)
        project = cls.post("sm_hod", "/projects", {"name": "Vanilla Pollination", "owner_dept_id": d["id"]})
        cls.upload(d, "pollination_notes.txt", "Vanilla pollination trial doubled the fruit set in greenhouse rows.",
                   project["id"], "internal")
        hidden = cls.post("sm_hod", "/projects", {"name": "Secretive Saffron", "owner_dept_id": d["id"]})
        cls.upload(d, "saffron_budget.txt", "Saffron corm purchase budget is kept for management only.", hidden["id"],
                   "confidential")

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, u):
        return cls.c.post("/auth/login", json={"username": u, "password": PW}).json()["access_token"]

    @classmethod
    def h(cls, who):
        return {"Authorization": f"Bearer {cls.tok[who]}"}

    @classmethod
    def post(cls, who, path, body):
        r = cls.c.post(path, json=body, headers=cls.h(who))
        assert r.status_code < 300, (path, r.text)
        return r.json()

    @classmethod
    def upload(cls, dept, name, text, project, level):
        r = cls.c.post("/documents", files={"file": (name, text.encode(), "text/plain")},
                       data={"dept_id": dept["id"], "project_id": project, "default_level": level}, headers=cls.h("sm_hod"))
        assert r.status_code == 201, r.text

    def ask(self, who, message, llm=None):
        llm = llm or Spy()
        with mock.patch("app.chat_service.get_llm", return_value=llm):
            r = self.c.post("/chat", json={"message": message}, headers=self.h(who))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json(), llm

    def test_greeting_is_instant_personal_and_touches_no_documents(self):
        with mock.patch("app.chat_service.get_embedder", side_effect=AssertionError("must not search")):
            r, llm = self.ask("sm_emp", "Hello!")
        self.assertEqual((r["status"], r["citations"], r["restricted"], llm.calls), ("smalltalk", [], None, 0))
        self.assertIn("Hello Ravi", r["answer"])
        self.assertTrue(r["suggestions"])
        saved = self.c.get(f"/chat/sessions/{r['session_id']}", headers=self.h("sm_emp")).json()
        self.assertEqual([m["status"] for m in saved if m["role"] == "assistant"], ["smalltalk"])

    def test_access_summary_describes_the_callers_own_role(self):
        r, _ = self.ask("sm_emp", "what can I see?")
        self.assertIn("SM Orchids", r["answer"])
        self.assertIn("lead or are cleared for", r["answer"])
        r, _ = self.ask("sm_hod", "what can I see?")
        self.assertIn("everything in SM Orchids", r["answer"])

    def test_suggestions_only_name_what_the_caller_may_read(self):
        get = lambda who: json.dumps(self.c.get("/chat/suggestions", headers=self.h(who)).json())
        self.assertIn("Vanilla Pollination", get("sm_emp"))
        self.assertNotIn("Saffron", get("sm_emp"))                         # confidential project
        self.assertIn("Saffron", get("sm_hod") + get("hq"))
        self.assertNotIn("Vanilla", get("sm_out"))                         # another department
        self.assertEqual(self.c.get("/chat/suggestions").status_code, 401)

    def test_greeting_plus_question_is_answered_from_documents_with_follow_ups(self):
        r, llm = self.ask("sm_emp", "Hi, how did the vanilla pollination trial change fruit set?")
        self.assertEqual(r["status"], "answered")
        self.assertTrue(r["suggestions"] and all("Vanilla Pollination" in s for s in r["suggestions"]))
        self.assertNotIn("Saffron", json.dumps(r))
        self.assertEqual(llm.calls, 1)

    def test_explain_in_detail_continues_the_last_topic_with_a_longer_answer(self):
        question = "vanilla pollination trial greenhouse rows fruit set"
        first, brief = self.ask("sm_emp", question)
        self.assertEqual((first["status"], brief.last_max_tokens), ("answered", None))
        self.assertIn("Stay under 150 words", brief.last_messages[-1]["content"])
        llm = Spy()
        with mock.patch("app.chat_service.get_llm", return_value=llm):
            r = self.c.post("/chat", json={"message": "explain in detail", "session_id": first["session_id"]},
                            headers=self.h("sm_emp")).json()
        self.assertEqual((r["status"], llm.calls), ("answered", 1))
        self.assertGreater(llm.last_max_tokens, 300)
        prompt = llm.last_messages[-1]["content"]
        # put to the model as the earlier question asked in detail, not as "explain in detail" after it
        self.assertIn(f"QUESTION: {question}. Explain in detail.", prompt)
        self.assertNotIn("EARLIER QUESTIONS", prompt)
        self.assertIn("detailed explanation", prompt)
        self.assertNotIn("Saffron", prompt)                                # still only what the caller may read

    def test_a_bare_follow_up_stays_on_the_project_just_discussed(self):
        first, _ = self.ask("sm_emp", "vanilla pollination trial greenhouse rows fruit set")
        llm = Spy()
        with mock.patch("app.chat_service.get_llm", return_value=llm):
            for message in ("What results are noted?", "and the budget?"):
                r = self.c.post("/chat", json={"message": message, "session_id": first["session_id"]},
                                headers=self.h("sm_emp")).json()
                self.assertEqual(r["status"], "answered", message)
                prompt = llm.last_messages[-1]["content"]
                self.assertIn(f"QUESTION: {message.rstrip('?')} in the Vanilla Pollination project?", prompt)
                self.assertNotIn("Saffron", prompt)

    def test_risks_are_not_made_up_when_the_files_note_none(self):
        first, _ = self.ask("sm_emp", "vanilla pollination trial greenhouse rows fruit set")
        llm = Spy()
        llm.last_messages = None
        with mock.patch("app.chat_service.get_llm", return_value=llm):
            r = self.c.post("/chat", json={"message": "What risks are noted?", "session_id": first["session_id"]},
                            headers=self.h("sm_emp")).json()
        self.assertEqual(r["status"], "no_match")
        self.assertIn("couldn't find any risks noted", r["answer"])
        self.assertIsNone(llm.last_messages)                               # the model was not asked

    def test_explain_in_detail_does_not_press_for_an_answer_that_was_not_there(self):
        question = "vanilla pollination trial greenhouse rows warranty"
        first, _ = self.ask("sm_emp", question, Spy(reply="No, I could not find that in the documents available to you."))
        self.assertEqual(first["status"], "no_match")
        llm = Spy(reply="No, I could not find that in the documents available to you.")
        with mock.patch("app.chat_service.get_llm", return_value=llm):
            r = self.c.post("/chat", json={"message": "explain in detail", "session_id": first["session_id"]},
                            headers=self.h("sm_emp")).json()
        self.assertEqual((r["status"], llm.last_max_tokens), ("no_match", None))
        prompt = llm.last_messages[-1]["content"]
        self.assertIn(f"QUESTION: {question}\n", prompt)                  # asked again as it was
        self.assertNotIn("detailed explanation", prompt)

    def test_not_found_is_said_politely_and_names_only_what_was_asked_about(self):
        r, _ = self.ask("sm_emp", "vanilla pollination trial greenhouse rows warranty",
                        Spy(reply="I'm sorry, I could not find that information in the documents available to you."))
        self.assertEqual((r["status"], r["citations"]), ("no_match", []))
        self.assertIn("I'm sorry, I couldn't find that information about the Vanilla Pollination project", r["answer"])
        r, _ = self.ask("sm_emp", "greenhouse rows fruit set doubled warranty", Spy(reply="No."))     # no project named
        self.assertIn("I'm sorry, I couldn't find any information about this", r["answer"])

    def test_not_found_reply_is_shown_once_without_sources(self):
        r, llm = self.ask("sm_emp", "vanilla pollination trial greenhouse rows warranty",
                          Spy(reply="Could not find that in the documents.\n- No information is provided [1]."))
        self.assertEqual((r["status"], r["citations"], llm.calls), ("no_match", [], 1))
        self.assertNotIn("No information is provided", r["answer"])

    def test_a_refusal_is_replaced_by_the_lines_when_the_document_has_them(self):
        r, llm = self.ask("sm_emp", "vanilla pollination trial greenhouse rows", Spy(reply="No."))
        self.assertEqual((r["status"], llm.calls), ("answered", 1))
        self.assertIn("quoted as written", r["answer"])
        self.assertIn("doubled the fruit set in greenhouse rows. [1]", r["answer"])
        self.assertEqual([c["filename"] for c in r["citations"]], ["pollination_notes.txt"])

    @staticmethod
    def general_on():
        """General knowledge is off unless an installation asks for it."""
        from dataclasses import replace
        from app.config import get_settings
        return mock.patch("app.chat_service.get_settings", return_value=replace(get_settings(), general_knowledge=True))

    def test_by_default_nothing_is_answered_without_documents(self):
        from app.config import get_settings
        self.assertFalse(get_settings().general_knowledge)
        r, llm = self.ask("sm_emp", "What is photosynthesis?")
        self.assertEqual((r["status"], r["citations"], llm.calls), ("no_match", [], 0))
        self.assertTrue(r["answer"].startswith("I'm sorry, "))

    def test_general_question_is_marked_and_gets_no_documents(self):
        llm = Spy(reply="Photosynthesis is how plants turn light into chemical energy.")
        with self.general_on():
            r, _ = self.ask("sm_emp", "What is photosynthesis?", llm)
        self.assertEqual((r["status"], r["citations"], r["restricted"]), ("general", [], None))
        self.assertIn("chemical energy", r["answer"])
        prompt = json.dumps(llm.last_messages)
        for word in ("<source", "Vanilla", "Saffron", "SM Orchids"):
            self.assertNotIn(word, prompt)

    def test_a_new_general_question_is_not_dragged_back_to_the_last_topic(self):
        first, _ = self.ask("sm_emp", "vanilla pollination trial greenhouse rows fruit set")
        with mock.patch("app.chat_service.get_llm", return_value=Spy(reply="Plants use light.")), self.general_on():
            r = self.c.post("/chat", json={"message": "What is photosynthesis?", "session_id": first["session_id"]},
                            headers=self.h("sm_emp")).json()
        self.assertEqual((r["status"], r["citations"]), ("general", []))
        self.assertTrue(general.refers_back("How does it work?"))
        self.assertFalse(general.refers_back("What is a heat pump?"))

    def test_declined_or_unreachable_general_answer_becomes_no_match(self):
        for llm in (Spy(reply="NOT_GENERAL"), Spy(error=LLMError("down"))):
            with self.general_on():
                r, _ = self.ask("sm_emp", "What is photosynthesis?", llm)
            self.assertEqual(r["status"], "no_match")
            self.assertTrue(r["suggestions"])

    def test_no_general_knowledge_when_restricted_content_matches_or_it_is_switched_off(self):
        r, llm = self.ask("sm_out", "What is the vanilla pollination trial fruit set in greenhouse rows?")
        self.assertEqual((r["status"], llm.calls), ("restricted", 0))
        from dataclasses import replace
        from app.config import get_settings
        off = replace(get_settings(), general_knowledge=False)
        with mock.patch("app.chat_service.get_settings", return_value=off):
            r, llm = self.ask("sm_emp", "What is photosynthesis?")
        self.assertEqual((r["status"], llm.calls), ("no_match", 0))

    def test_streaming_a_greeting_and_a_general_answer(self):
        events = lambda msg: [json.loads(x) for x in self.c.post(
            "/chat/stream", json={"message": msg}, headers=self.h("sm_emp")).text.splitlines()]
        hello = events("thank you")
        self.assertEqual([e["type"] for e in hello], ["stage", "final"])
        self.assertEqual(hello[-1]["status"], "smalltalk")
        with mock.patch("app.chat_service.get_llm", return_value=Spy(reply="Plants use light.")), self.general_on():
            gen = events("What is photosynthesis?")
        self.assertEqual(gen[-1]["status"], "general")
        self.assertIn("token", [e["type"] for e in gen])
        self.assertNotIn("sources", [e["type"] for e in gen])

class FollowUpTests(unittest.TestCase):
    def test_full_questions_stand_alone_and_short_or_pointing_ones_lean_on_the_last(self):
        from app import answering
        for q in ("What is the total budget of the anti-fouling coating trial?", "What does Figure 1 in the test report show?",
                  "Which coating had the highest adhesion after 120 days?"):
            self.assertFalse(answering.is_follow_up(q), q)
        for q in ("and the risks?", "What about Hyderabad?", "What is it about?", "Who is the PI?", "explain more"):
            self.assertTrue(answering.is_follow_up(q), q)


if __name__ == "__main__":
    unittest.main()
