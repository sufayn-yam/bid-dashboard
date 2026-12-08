import tempfile, unittest
from pathlib import Path
from bid_search import index, sam_api, usaspending_api
from detach_from_bid_analysis import detach
class LayoutTests(unittest.TestCase):
    def test_paths(self):
        root=Path(__file__).resolve().parents[2]
        self.assertEqual(index.ROOT,root)
        self.assertEqual(index.DB,root/'data/bid_search/search.sqlite3')
        self.assertEqual(sam_api.STATE,root/'data/bid_search/api_state.sqlite3')
        self.assertEqual(usaspending_api.STATE,root/'data/bid_search/usa_api_state.sqlite3')
    def test_detach(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'app.py'; old=b'import streamlit as st\r\nnav=st.navigation([\r\n    st.Page("views/4_Opportunities.py"),\r\n    st.Page("views/6_Search_Engine.py", title="Search Engine", icon=":material/search:"),\r\n])\r\n';p.write_bytes(old)
            backup=detach(p);self.assertEqual(backup.read_bytes(),old);self.assertEqual(p.read_bytes(),old.replace(old.splitlines(keepends=True)[3],b''));self.assertIsNone(detach(p))
            bad=b'x="views/6_Search_Engine.py"\n';p.write_bytes(bad);self.assertRaises(ValueError,detach,p);self.assertEqual(p.read_bytes(),bad)
