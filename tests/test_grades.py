import unittest

from client import Client
from grades import available_semesters, project_grades


def record(subject, defined, values, absences=0, notes=''):
    return {
        'grade': 0, 'absences': absences, 'notes': notes, 'old_perigrafiki': '',
        'extragrades': values,
        'grades_collect': {
            'class': {'name': 'secret', 'masterteacher': {'name': 'secret', 'lastname': 'secret'}},
            'lesson': {'name': subject, 'lesson_extragrades': [
                {'name': key, 'title': title, 'type': 'Selection', 'options': []}
                for key, title in defined]},
        },
    }


class GradesTests(unittest.TestCase):
    def test_projection_order_and_privacy(self):
        data = [{'students': [{'name': 'secret', 'lastname': 'secret'}], 'eclass_grades': [
            record('ΦΥΣΙΚΗ ΑΓΩΓΗ', [('epidosi1', 'Ενδιαφέρεται.')], {'epidosi1': 'Συχνά'}),
            record('ΓΛΩΣΣΑ', [('epidosi1', 'Διαβάζει  με ευχέρεια. *'),
                              ('epidosi2', 'ΣΧΟΛΙΚΗ ΕΠΙΔΟΣΗ - ΣΥΝΟΛΙΚΑ')],
                   {'epidosi1': 'Επιλέξτε...', 'epidosi2': 'Πολύ Καλή'}, notes=' Μπράβο '),
            record('ΓΕΝΙΚΑ ΧΑΡΑΚΤΗΡΙΣΤΙΚΑ', [('epidosi1', 'Προσέχει.')], {'epidosi1': None},
                   absences=4),
        ]}]
        subjects = project_grades(data)
        self.assertEqual([s['subject'] for s in subjects],
                         ['ΓΕΝΙΚΑ ΧΑΡΑΚΤΗΡΙΣΤΙΚΑ', 'ΓΛΩΣΣΑ', 'ΦΥΣΙΚΗ ΑΓΩΓΗ'])
        self.assertEqual(subjects[0]['absences'], 4)
        self.assertEqual(subjects[0]['criteria'], [{'criterion': 'Προσέχει.', 'value': None}])
        self.assertEqual(subjects[1], {
            'subject': 'ΓΛΩΣΣΑ', 'overall': 'Πολύ Καλή', 'grade': None, 'absences': 0,
            'criteria': [{'criterion': 'Διαβάζει με ευχέρεια. *', 'value': None}],
            'notes': ['Μπράβο']})
        self.assertNotIn('secret', repr(subjects))

    def test_empty_and_bad_schema(self):
        self.assertEqual(project_grades([]), [])
        for data in [None, {}, [{}], [{'eclass_grades': [{}]}],
                     [{'eclass_grades': [record('Χ', [('a', 'T')], {'a': 5})]}]]:
            with self.subTest(data=data), self.assertRaises(RuntimeError):
                project_grades(data)

    def test_availability_is_per_year(self):
        semesters = [{'name': 'Α ΤΡΙΜΗΝΟ', 'available_grades': [
                         {'yearid': 10, 'is_available': True}, {'yearid': 11, 'is_available': True}]},
                     {'name': 'Β ΤΡΙΜΗΝΟ', 'available_grades': [
                         {'yearid': 10, 'is_available': True}, {'yearid': 11, 'is_available': False}]}]
        self.assertEqual(available_semesters(semesters, 11), [
            {'name': 'Α ΤΡΙΜΗΝΟ', 'available': True}, {'name': 'Β ΤΡΙΜΗΝΟ', 'available': False}])
        with self.assertRaises(RuntimeError):
            available_semesters([{'name': 'Α'}], 11)

    def test_grade_query_is_the_only_new_post(self):
        client = Client('anna')
        with self.assertRaises(ValueError):
            client.post('/api/eclass/grades/setGrades', {})


if __name__ == '__main__':
    unittest.main()
