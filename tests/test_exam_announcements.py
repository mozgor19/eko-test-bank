import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from utils import exam_announcements as exams

MIDTERM = "https://econ.itu.edu.tr/haber-detay/2026/11/24/eko201e-midterm-classes-and-chapters-2026-fall"
EARLIER = "https://econ.itu.edu.tr/haber-detay/2026/10/14/eko201e-quiz-and-midterm-dates-2026-fall"
FINAL = "https://econ.itu.edu.tr/haberdetay/2026/06/07/eko201e-final-classes-and-chapters-2026-spring"
QUIZ = "https://econ.itu.edu.tr/haber-detay/2026/11/02/eko201e-quiz-chapters-2026-fall"
MAKEUP = "https://econ.itu.edu.tr/haber-detay/2026/06/15/eko201e-make-up-date-and-class-2026-spring"


def article(body):
    return f'<div class="content-area news"><p>{body}</p></div>'


def link(url, title):
    return f'<a href="{url}">{title}</a><a href="{url}">Devamı</a>'


class ExamAnnouncementsTests(unittest.TestCase):
    def parse(self, title, url, body):
        return exams.parse_article(title, url, exams.publication(url), article(body))

    def test_official_midterm(self):
        r, = self.parse("EKO201E Midterm Classes and Chapters 2026 Fall", MIDTERM,
                        "EKO201E Midterm(Face-to-face) will be held on 13&nbsp;December 2026, 10:00.")
        self.assertEqual(r["starts_at"], "2026-12-13T10:00:00+03:00")
        self.assertEqual(r["mode"], "face-to-face")
        self.assertEqual(exams.format_exam(r)[4], "13 Aralık 2026, 10:00")

    def test_official_final(self):
        r, = self.parse("EKO201E Final Classes and Chapters 2026 Spring", FINAL,
                        "EKO201E Final (Face-to-face) will be held on 11 June 2026 at 15:00.")
        self.assertEqual(r["starts_at"], "2026-06-11T15:00:00+03:00")

    def test_multiple_dates_and_missing_year(self):
        quiz, midterm = self.parse("EKO201E Quiz and Midterm Dates 2026 Fall", EARLIER,
            "EKO201E Quiz(Online on Moodle) will be held on 9 November at 21:00. "
            "EKO201E Midterm(Face-to-face) will be held on 13 December at 10:00.")
        self.assertEqual((quiz["kind"], quiz["starts_at"], quiz["mode"]), ("quiz", "2026-11-09T21:00:00+03:00", "online"))
        self.assertEqual(midterm["starts_at"], "2026-12-13T10:00:00+03:00")

    def test_generic_quiz_format(self):
        r, = self.parse("EKO201E Quiz Chapters 2026 Fall", QUIZ,
                        "Please note that the Quiz covers 5 chapters. The exam will take place on November 9 at 21:00 and will be held online via Moodle.")
        self.assertEqual((r["starts_at"], r["mode"]), ("2026-11-09T21:00:00+03:00", "online"))

    def test_makeup_comma_at(self):
        r, = self.parse("EKO201E Make-up Date and Class 2026 Spring", MAKEUP,
                        "The Make-up exam will be held on 18 June 2026, at 10:00.")
        self.assertEqual((r["kind"], r["starts_at"]), ("makeup", "2026-06-18T10:00:00+03:00"))

    def test_year_rollover(self):
        dt = exams.parse_datetime("10 January at 14:00", date(2026, 12, 30))
        self.assertEqual(dt.isoformat(), "2027-01-10T14:00:00+03:00")
        self.assertIsNone(exams.parse_datetime("16 January at 14:00", date(2026, 7, 1)))

    def test_chapters_without_date_does_not_create_announcement(self):
        self.assertEqual(self.parse("EKO201E Final Chapters 2026 Spring", FINAL, "Final chapters are 1, 2, 3."), [])

    def test_filter_grades_and_external_link(self):
        html = link(MIDTERM, "EKO201E Midterm Classes and Chapters 2026 Fall") + link(QUIZ, "EKO201E Quiz Grades") + link("https://example.com/duyuru", "EKO201E Final Dates")
        self.assertEqual([x[1] for x in exams.discover(html)], [MIDTERM])

    def test_update_newest_and_retain_on_failure(self):
        pages = {exams.NEWS_URL: link(MIDTERM, "EKO201E Midterm Classes 2026 Fall") + link(EARLIER, "EKO201E Quiz and Midterm Dates 2026 Fall"),
                 MIDTERM: article("EKO201E Midterm will be held on 13 December 2026 at 10:00."),
                 EARLIER: article("EKO201E Quiz will be held on 9 November at 21:00. EKO201E Midterm will be held on 12 December at 10:00.")}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "exams.json"
            r, = exams.refresh(path, date(2026, 12, 6), pages.__getitem__)
            self.assertEqual(r["starts_at"], "2026-12-13T10:00:00+03:00")
            before = path.read_bytes()
            self.assertEqual(json.loads(before)["last_successful_check"], "2026-12-06")
            self.assertEqual(exams.load_records(path), [r])
            exams.refresh(path, date(2026, 12, 6), pages.__getitem__)
            self.assertEqual(path.read_bytes(), before)
            pages[MIDTERM] = article("EKO201E Midterm will be held on an unspecified day.")
            with self.assertRaises(ValueError):
                exams.refresh(path, date(2026, 12, 6), pages.__getitem__)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(exams.upcoming_exams([r], datetime(2026, 12, 13, 10, 1, tzinfo=exams.ISTANBUL)), [])


if __name__ == "__main__":
    unittest.main()
