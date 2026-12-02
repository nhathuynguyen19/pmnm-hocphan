import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from app import app


class BMITests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def test_form_and_menu(self):
        html = self.client.get('/bmi').get_data(as_text=True)
        self.assertIn('href="/bmi" aria-current="page"', html)
        self.assertIn('action="/bmi"', html)
        self.assertNotIn('id="bmi-value"', html)

    def test_calculation_and_recommended_weight(self):
        html = self.client.post('/bmi', data=dict(height='170', weight='65,5')).get_data(as_text=True)
        self.assertIn('id="bmi-value">22.7</output>', html)
        self.assertIn('id="weight-range">53.5–66.2 kg</output>', html)
        self.assertIn('bmi-normal', html)
        self.assertIn('>Normal</p>', html)

    def test_category_boundaries_before_rounding(self):
        for weight, category, color, bmi in (
            ('73.96', 'Underweight', 'warning', '18.5'),
            ('74', 'Normal', 'normal', '18.5'),
            ('91.96', 'Normal', 'normal', '23.0'),
            ('92', 'Overweight', 'warning', '23.0'),
            ('99.96', 'Overweight', 'warning', '25.0'),
            ('100', 'Obese', 'danger', '25.0'),
        ):
            with self.subTest(weight=weight):
                html = self.client.post('/bmi', data=dict(height='200', weight=weight)).get_data(as_text=True)
                self.assertIn(f'>{category}</p>', html)
                self.assertIn(f'bmi-{color}', html)
                self.assertIn(f'id="bmi-value">{bmi}</output>', html)

    def test_weight_range_only_between_18_5_and_22_9(self):
        for weight, visible in (('73.99', False), ('74', True), ('91.6', True),
                                ('91.61', False), ('92', False), ('100', False)):
            with self.subTest(weight=weight):
                html = self.client.post('/bmi', data=dict(height='200', weight=weight)).get_data(as_text=True)
                self.assertEqual('id="weight-range"' in html, visible)

    def test_invalid_fields_preserve_input(self):
        for name, invalids in (
            ('height', ('', '49.9', '250.1', 'abc', 'NaN', '1,2.3', '1' * 101)),
            ('weight', ('', '9.9', '300.1', 'inf', '-65', '<script>')),
        ):
            for value in invalids:
                with self.subTest(name=name, value=value):
                    data = dict(height='170,5', weight='65,5')
                    data[name] = value
                    response = self.client.post('/bmi', data=data)
                    self.assertEqual(response.status_code, 200)
                    html = response.get_data(as_text=True)
                    self.assertIn(f'id="{name}-error" class="field-error"', html)
                    self.assertNotIn('id="bmi-value"', html)
                    other = 'weight' if name == 'height' else 'height'
                    self.assertIn(f'value="{data[other]}"', html)
                    if value == '<script>':
                        self.assertIn('value="&lt;script&gt;"', html)
                    else:
                        self.assertIn(f'value="{value}"', html)

    def test_inclusive_input_limits(self):
        for height in ('50', '250'):
            for weight in ('10', '300'):
                html = self.client.post('/bmi', data=dict(height=height, weight=weight)).get_data(as_text=True)
                self.assertIn('id="bmi-value"', html)
                self.assertNotIn('role="alert"', html)


if __name__ == '__main__':
    unittest.main()
