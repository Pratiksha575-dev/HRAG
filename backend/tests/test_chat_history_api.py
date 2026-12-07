"""Renaming and deleting one's own conversations, and removing or replacing a question: only ever the owner's."""
import unittest

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402


class ChatHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.tok = {"hq": cls.login("hq")}
        lab = cls.c.post("/org/branches", json={"name": "History Lab"}, headers=cls.h("hq")).json()
        dept = cls.c.post("/org/departments", json={"branch_id": lab["id"], "name": "HY Archive"},
                          headers=cls.h("hq")).json()
        for user in ("hy_owner", "hy_other"):
            r = cls.c.post("/org/users", json={"username": user, "password": PW, "role": "employee",
                                               "dept_id": dept["id"]}, headers=cls.h("hq"))
            assert r.status_code < 300, r.text
            cls.tok[user] = cls.login(user)

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, user):
        return cls.c.post("/auth/login", json={"username": user, "password": PW}).json()["access_token"]

    @classmethod
    def h(cls, who):
        return {"Authorization": f"Bearer {cls.tok[who]}"}

    def conversation(self, *questions):
        sid, replies = None, []
        for q in questions:
            r = self.c.post("/chat", json={"message": q, **({"session_id": sid} if sid else {})},
                            headers=self.h("hy_owner"))
            self.assertEqual(r.status_code, 200, r.text)
            sid = r.json()["session_id"]
            replies.append(r.json()["message_id"])
        return sid, replies

    def messages(self, sid):
        return self.c.get(f"/chat/sessions/{sid}", headers=self.h("hy_owner")).json()

    def asked(self, sid):
        return [m["content"] for m in self.messages(sid) if m["role"] == "user"]

    def titles(self, who="hy_owner"):
        return {s["id"]: s["title"] for s in self.c.get("/chat/sessions", headers=self.h(who)).json()}

    def test_rename_and_back_to_the_first_question(self):
        sid, _ = self.conversation("hello")
        url, h = f"/chat/sessions/{sid}", self.h("hy_owner")
        self.assertEqual(self.c.patch(url, json={"title": "  My   notes "}, headers=h).json()["title"], "My notes")
        self.assertEqual(self.titles()[sid], "My notes")
        home = self.c.get("/dashboard", headers=h).json()["recent"]
        self.assertIn("My notes", [r["title"] for r in home])
        self.c.patch(url, json={"title": ""}, headers=h)
        self.assertEqual(self.titles()[sid], "hello")
        self.assertEqual(self.c.patch(url, json={"title": "x" * 121}, headers=h).status_code, 422)

    def test_one_question_goes_with_its_reply(self):
        sid, replies = self.conversation("hello", "thanks", "bye")
        r = self.c.delete(f"/chat/sessions/{sid}/messages/{replies[1]}", headers=self.h("hy_owner"))
        self.assertEqual(r.json(), {"session_deleted": False})
        self.assertEqual(self.asked(sid), ["hello", "bye"])
        self.assertEqual(len(self.messages(sid)), 4)
        # the question's own id names the same pair
        first = self.messages(sid)[0]["id"]
        self.c.delete(f"/chat/sessions/{sid}/messages/{first}", headers=self.h("hy_owner"))
        self.assertEqual(self.asked(sid), ["bye"])
        r = self.c.delete(f"/chat/sessions/{sid}/messages/{replies[2]}", headers=self.h("hy_owner"))
        self.assertEqual(r.json(), {"session_deleted": True})
        self.assertNotIn(sid, self.titles())

    def test_editing_removes_that_question_and_all_after_it_but_keeps_the_conversation(self):
        sid, replies = self.conversation("hello", "thanks", "bye")
        self.c.delete(f"/chat/sessions/{sid}/messages/{replies[1]}?and_later=true", headers=self.h("hy_owner"))
        self.assertEqual(self.asked(sid), ["hello"])
        self.c.delete(f"/chat/sessions/{sid}/messages/{replies[0]}?and_later=true", headers=self.h("hy_owner"))
        self.assertEqual(self.messages(sid), [])
        again = self.c.post("/chat", json={"message": "good morning", "session_id": sid}, headers=self.h("hy_owner"))
        self.assertEqual(again.json()["session_id"], sid)

    def test_deleting_a_conversation(self):
        sid, _ = self.conversation("hello")
        self.assertEqual(self.c.delete(f"/chat/sessions/{sid}", headers=self.h("hy_owner")).status_code, 204)
        self.assertNotIn(sid, self.titles())
        self.assertEqual(self.c.get(f"/chat/sessions/{sid}", headers=self.h("hy_owner")).status_code, 404)
        log = str(self.c.get("/audit", headers=self.h("hq")).json())
        self.assertIn("Deleted one of their conversations", log)

    def test_nobody_else_can_touch_it_not_even_headquarters(self):
        sid, replies = self.conversation("hello")
        for who in ("hy_other", "hq"):
            for r in (self.c.patch(f"/chat/sessions/{sid}", json={"title": "taken"}, headers=self.h(who)),
                      self.c.delete(f"/chat/sessions/{sid}", headers=self.h(who)),
                      self.c.delete(f"/chat/sessions/{sid}/messages/{replies[0]}", headers=self.h(who))):
                self.assertEqual(r.status_code, 404, (who, r.text))
        self.assertEqual(self.asked(sid), ["hello"])
        # a message of one conversation cannot be removed through another
        mine, _ = self.conversation("thanks")
        r = self.c.delete(f"/chat/sessions/{mine}/messages/{replies[0]}", headers=self.h("hy_owner"))
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
