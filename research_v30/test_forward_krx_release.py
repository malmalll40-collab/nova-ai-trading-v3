import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import datetime
from unittest.mock import patch,MagicMock
from urllib.error import HTTPError
from research_v30.forward_krx_daily import PublicationPending,fetch
from research_v30.forward_krx_release import run_slot

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'release.sqlite'
        self.day='20261127'
        self.open=datetime.fromisoformat('2026-11-30T09:00:00+09:00')
        self.t=self.open.replace(hour=8,minute=10)
        self.calls=0

    def stage(self):
        self.calls+=1

    def pending(self):
        self.calls+=1
        raise PublicationPending('empty')

    def run_at(self,minute,stage=None,verified=True):
        self.t=self.open.replace(hour=8,minute=minute)
        return run_slot(self.db,self.day,self.open,stage or self.stage,calendar_verified=verified,clock=lambda:self.t)

    def test_calendar_and_slot_guard(self):
        self.assertEqual(self.run_at(10,verified=False),'CALENDAR_UNVERIFIED')
        self.assertEqual(self.run_at(0),'WAIT_SLOT')
        self.assertEqual(self.run_at(15),'WAIT_SLOT')
        self.assertEqual(self.run_at(50),'DEADLINE_MISSED')
        self.assertEqual(self.calls,0)

    def test_empty_then_success_and_no_duplicate(self):
        self.assertEqual(self.run_at(10,self.pending),'WAIT_PUBLICATION')
        self.assertEqual(self.run_at(11,self.pending),'ALREADY_ATTEMPTED')
        self.assertEqual(self.run_at(25),'STAGED')
        self.assertEqual(self.run_at(40),'TERMINAL')
        self.assertEqual(self.calls,2)

    def test_three_empty_attempts_stop(self):
        self.assertEqual(self.run_at(10,self.pending),'WAIT_PUBLICATION')
        self.assertEqual(self.run_at(25,self.pending),'WAIT_PUBLICATION')
        self.assertEqual(self.run_at(40,self.pending),'DEADLINE_MISSED')
        self.assertEqual(self.run_at(41,self.pending),'TERMINAL')
        self.assertEqual(self.calls,3)

    def test_nonpublication_failure_stops(self):
        def bad():
            self.calls+=1
            raise RuntimeError('HTTP 401')
        self.assertEqual(self.run_at(10,bad),'FAILED')
        self.assertEqual(self.run_at(25),'TERMINAL')
        self.assertEqual(self.calls,1)

    def test_late_staging_not_eligible(self):
        def late():
            self.stage()
            self.t=self.open.replace(hour=8,minute=50)
        self.assertEqual(self.run_at(40,late),'DEADLINE_MISSED')
        self.assertEqual(self.run_at(41),'TERMINAL')

    def test_uncertain_claim_and_changed_open(self):
        def crash():
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.run_at(10,crash)
        self.assertEqual(self.run_at(25),'UNCERTAIN_PRIOR_ATTEMPT')
        self.open=self.open.replace(minute=5)
        self.assertEqual(self.run_at(30),'CALENDAR_CHANGED')
        self.assertEqual(self.calls,0)

    def test_http_success_empty_is_distinct(self):
        endpoint='sto/stk_bydd_trd'
        with patch('research_v30.forward_krx_daily.build_opener') as factory:
            response=MagicMock()
            response.__enter__.return_value=response
            factory.return_value.open.return_value=response
            response.read.return_value=b'{"OutBlock_1":[]}'
            with self.assertRaises(PublicationPending):fetch(endpoint,self.day,'dummy')
            response.read.return_value=b'{"error":"invalid"}'
            with self.assertRaises(ValueError) as caught:fetch(endpoint,self.day,'dummy')
            self.assertNotIsInstance(caught.exception,PublicationPending)
            factory.return_value.open.side_effect=HTTPError('https://example.invalid',401,'denied',{},None)
            with self.assertRaisesRegex(RuntimeError,'HTTP 401'):fetch(endpoint,self.day,'dummy')

if __name__=='__main__':unittest.main()
