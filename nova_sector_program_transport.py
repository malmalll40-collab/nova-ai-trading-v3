"""Bounded research transport, NOT installed in the production server.

Uses the existing shared gate and independent quota-evidence checks.
No credentials, token renewal, routes, automatic execution, or ledger mutation
outside the existing admission protocol. No retry or continuation.
"""
import time
from datetime import datetime
from market_sessions import KST
from nova_v579_admission import ResearchBlocked, ResearchHistoryClient, QuotaEvidence
from krx_publication import local
import nova_sector_program_pilot as pilot
import nova_sector_program_observation as observation

MAX_RUN_SECONDS=60
MIN_PAUSE_SECONDS=2.1


class SectorProgramTransport:
    def __init__(self,kis,telemetry,proof_source,*,symbol,market,sector_code,asof,
                 clock=lambda:datetime.now(KST),pause=time.sleep):
        self._telemetry=telemetry
        self._clock=clock
        self._pause=pause
        self._start=local(clock())
        self._scope=dict(symbol=symbol,market=market,sector_code=sector_code,asof=asof)
        _,self._plan=pilot.request_plan(**self._scope,now=self._start)
        self._position=0
        self._failed=False
        # Never let a local policy permit stand in for independent quota evidence.
        def evidence():
            if not telemetry.shared_gate_installed() or not callable(proof_source):
                raise ResearchBlocked('SECTOR_SHARED_ADMISSION_UNAVAILABLE')
            p=proof_source()
            if not isinstance(p,QuotaEvidence) or p.covers_all_consumers is not True or p.reserved_for_research is not True:
                raise ResearchBlocked('ACCOUNT_QUOTA_UNVERIFIED')
            return p
        self._client=ResearchHistoryClient(kis,telemetry,evidence)

    def _allowed(self,path,tr,params,index):
        try:
            now=local(self._clock())
            return (self._telemetry.shared_gate_installed()
                    and now.date()==self._start.date()
                    and 0<=(now-self._start).total_seconds()<=MAX_RUN_SECONDS
                    and 0<=index<len(self._plan)
                    and type(params) is dict
                    and (path,tr,params)==self._plan[index])
        except Exception:return False

    def get(self,path,tr,params):
        if self._failed:raise ResearchBlocked('SECTOR_PILOT_ALREADY_STOPPED')
        i=self._position
        if not self._allowed(path,tr,params,i):
            self._failed=True
            raise ResearchBlocked('SECTOR_REQUEST_BLOCKED')
        try:
            if i:self._pause(MIN_PAUSE_SECONDS)
            if not self._allowed(path,tr,params,i):raise ResearchBlocked('SECTOR_REQUEST_BLOCKED')
            # Existing history allowlist remains unchanged. Program endpoint is
            # reachable ONLY for this exact scoped request via this adapter.
            result=self._client._get_admitted(path,tr,params,recheck=lambda:self._allowed(path,tr,params,i))
        except BaseException:
            self._failed=True
            raise
        self._position+=1
        return result


def guarded_capture(kis,telemetry,proof_source,*,symbol,market,sector_code,asof,
                    clock=lambda:datetime.now(KST),pause=time.sleep):
    scope=dict(symbol=symbol,market=market,sector_code=sector_code,asof=asof)
    adapter=SectorProgramTransport(kis,telemetry,proof_source,**scope,clock=clock,pause=pause)
    # Observation capture records response completion, not historical availability.
    receipt=observation.capture(adapter,**scope,clock=clock)
    if adapter._position!=3:raise ResearchBlocked('SECTOR_PILOT_INCOMPLETE')
    return receipt
