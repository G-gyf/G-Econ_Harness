import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook
from openpyxl.worksheet._reader import WorkSheetParser
from data_tools import headers
from excel_cache import fast_dimensions


class Execution(unittest.TestCase):
    def test_dimensions(self):
        for tag in (b'', b'<dimension ref="B2:D8"/>'):
            xml = (b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   + tag + b'<sheetData>' + b'<row/>' * 30000 + b'</sheetData></worksheet>')
            expected = WorkSheetParser(io.BytesIO(xml), []).parse_dimensions()
            stream = io.BytesIO(xml)
            with patch.object(WorkSheetParser, 'parse_dimensions', WorkSheetParser.parse_dimensions):
                fast_dimensions()
                self.assertEqual(expected, WorkSheetParser(stream, []).parse_dimensions())
                self.assertLess(stream.tell(), len(xml))

    def test_header_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            (p/'data').mkdir()
            file = p/'data/book.xlsx'
            wb = Workbook()
            wb.active.append(['key','year'])
            wb.active.append([1,2020])
            wb.create_sheet('Returns').append(['return'])
            wb.save(file)
            self.assertFalse(headers(p,file.name)['cache_hit'])
            hit = headers(p,file.name,offset=1)
            self.assertTrue(hit['cache_hit'])
            self.assertEqual(hit['columns'],['year'])
            self.assertEqual(headers(p,file.name,'Returns')['columns'],['return'])
            wb.active['B1']='date'
            wb.save(file)
            self.assertEqual(headers(p,file.name)['columns'],['key','date'])
            with self.assertRaises(ValueError):
                headers(p,'../book.xlsx')
