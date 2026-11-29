import json
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from station_activity import activity_map, record_prepared_observation


def test_partial_publication_renews_only_verified_station():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        now = datetime.now(UTC)
        start = now.replace(minute=now.minute//15*15, second=0, microsecond=0)-timedelta(minutes=15)
        observation = start+timedelta(minutes=10)
        old = (now-timedelta(hours=2)).isoformat()
        (root/'station_registry.json').write_text(json.dumps({'checked_at':old, 'max_age_minutes':60,
            'stations':[{'station':code,'active':True,'reason':'fresh_fof2',
                         'last_observation':observation.isoformat()} for code in ['NEW00','OLD00']]}))
        with patch('api.services._read_latest_row', return_value={
            'time_utc':start.isoformat(), 'foF2_source_timestamp':observation.isoformat(), 'foF2':'5.2'}):
            record_prepared_observation(root, 'NEW00', root/'generation')
        state = activity_map(root)
        assert state['NEW00']['active'] is True
        assert state['OLD00']['active'] is False


def test_unverified_interval_cannot_renew_activity():
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        original=json.dumps({'checked_at':datetime.now(UTC).isoformat(), 'max_age_minutes':60,
            'stations':[]})
        (root/'station_registry.json').write_text(original)
        with patch('api.services._read_latest_row', return_value={'foF2':'5','time_utc':'','foF2_source_timestamp':''}):
            record_prepared_observation(root,'BAD00',root/'generation')
        assert (root/'station_registry.json').read_text() == original
