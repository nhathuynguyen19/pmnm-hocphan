import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app import app, validate_score


class CourseGradeTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def test_shared_validation(self):
        for raw in ('', 'abc', 'NaN', 'Infinity', '1,2.3', '-0,1', '10.01', '1' * 101):
            with self.subTest(raw=raw):
                score, error = validate_score(raw)
                self.assertIsNone(score)
                self.assertTrue(error)
        for raw in ('0', '10', ' 8,5 ', '.5', ',5'):
            self.assertIsNone(validate_score(raw)[1])

    def test_get_and_active_menu(self):
        html = self.client.get('/course-grade').get_data(as_text=True)
        self.assertIn('action="/course-grade"', html)
        self.assertIn('href="/course-grade" aria-current="page"', html)
        self.assertNotIn('<output', html)
        for name in ('attendance', 'midterm', 'final'):
            self.assertIn(f'name="{name}"', html)

    def test_weighted_total_rounding_and_letters(self):
        cases = [
            ('10', '8', '7', '7.6', 'B'),
            ('8,5', '8,5', '8,5', '8.5', 'A'),
            ('7', '7', '7', '7.0', 'B'),
            ('5.5', '5.5', '5.5', '5.5', 'C'),
            ('4', '4', '4', '4.0', 'D'),
            ('3.9', '3.9', '3.9', '3.9', 'F'),
            ('8.45', '8.45', '8.45', '8.5', 'A'),
            ('6.95', '6.95', '6.95', '7.0', 'B'),
            ('5.45', '5.45', '5.45', '5.5', 'C'),
            ('3.95', '3.95', '3.95', '4.0', 'D'),
            ('10', '10', '0,99', '4.6', 'F (Automatic fail)'),
            ('10', '10', '1', '4.6', 'D'),
            ('0', '0', '0', '0.0', 'F (Automatic fail)'),
            ('10', '10', '10', '10.0', 'A'),
        ]
        for a, m, f, total, letter in cases:
            with self.subTest(a=a, m=m, f=f):
                response = self.client.post('/course-grade', data=dict(attendance=a, midterm=m, final=f))
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn(f'id="course-total">{total}</output>', html)
                self.assertIn(f'id="course-letter">{letter}</output>', html)

    def test_each_field_error_and_preserved_values(self):
        for name in ('attendance', 'midterm', 'final'):
            for invalid in ('', '11', '-1', 'abc'):
                with self.subTest(name=name, invalid=invalid):
                    data = dict(attendance='8,5', midterm='7', final='6')
                    data[name] = invalid
                    html = self.client.post('/course-grade', data=data).get_data(as_text=True)
                    self.assertIn(f'id="{name}-error" class="field-error"', html)
                    self.assertNotIn('<output', html)
                    for value in data.values():
                        self.assertIn(f'value="{value}"', html)


if __name__ == '__main__':
    unittest.main()
