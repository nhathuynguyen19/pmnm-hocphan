import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app import app


class CalculatorTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def test_menu_and_form_on_both_urls(self):
        for url in ("/", "/calculator"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn('action="' + url + '"', html)
                self.assertIn('name="op"', html)
                self.assertIn('href="/calculator"', html)
                self.assertNotIn('<output>', html)
        with self.client.get('/static/css/style.css') as response:
            self.assertEqual(response.status_code, 200)

    def test_selected_operation_and_decimal_formats(self):
        cases = [
            ('0,1', '0.2', '+', '0.3'),
            ('5.5', '2,5', '-', '3.0'),
            ('-1,5', '2', '*', '-3.0'),
            ('7', '2', '/', '3.5'),
            ('1', '3', '/', '0.3'),
            ('1,25', '0', '+', '1.3'),
            ('-1.25', '0', '+', '-1.3'),
            ('-0.01', '1', '*', '0.0'),
            ('.5', ',5', '+', '1.0'),
            ('0', '2', '*', '0.0'),
        ]
        for url in ('/', '/calculator'):
            for a, b, op, expected in cases:
                with self.subTest(url=url, a=a, b=b, op=op):
                    html = self.client.post(url, data=dict(a=a, b=b, op=op)).get_data(as_text=True)
                    self.assertIn(f'<output>{expected}</output>', html)
                    self.assertEqual(html.count('<output>'), 1)
                    self.assertNotIn('role="alert"', html)

    def test_errors_belong_to_fields_and_hide_output(self):
        cases = [
            ('', '2', '+', 'a'),
            ('1', '', '+', 'b'),
            ('abc', '2', '+', 'a'),
            ('1.2,3', '2', '+', 'a'),
            ('NaN', '2', '+', 'a'),
            ('inf', '2', '+', 'a'),
            ('1', '2', '%', 'op'),
            ('1', '2', '', 'op'),
            ('1', '-0,0', '/', 'b'),
            ('1' * 101, '2', '+', 'a'),
        ]
        for a, b, op, field in cases:
            with self.subTest(a=a, b=b, op=op):
                response = self.client.post('/calculator', data=dict(a=a, b=b, op=op))
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn(f'id="{field}-error" class="field-error"', html)
                self.assertIn(f'aria-describedby="{field}-error"', html)
                self.assertNotIn('<output>', html)

    def test_input_is_preserved_and_escaped(self):
        html = self.client.post('/', data=dict(a='<script>', b='2,5', op='-')).get_data(as_text=True)
        self.assertIn('value="&lt;script&gt;"', html)
        self.assertIn('value="2,5"', html)
        self.assertIn('value="-" selected', html)


if __name__ == '__main__':
    unittest.main()
