import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import run_live_worker as worker
from incremental_update import main


class StationPipelineTests(unittest.TestCase):
    def test_station_forecast_precedes_next_collection_and_failure_isolated(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'state.json').write_text(json.dumps({'generation': 'generations/current'}))
            args = argparse.Namespace(workspace=directory, sources='giro,gfz', initial_hours=192,
                overlap_hours=3, job_timeout=30, api_url='http://api', http_timeout=5)
            events, commands = [], []
            def collect(command, timeout):
                code = command[command.index('--refresh-station')+1]
                events.append(('collect', code)); commands.append(command)
                if code == 'BAD00':
                    raise RuntimeError('source offline')
            def forecast(url, stations, timeout):
                events.append(('forecast', stations[0]))
                return [{'station': stations[0]}]
            with patch.object(worker, 'run_job', side_effect=collect), \
                 patch.object(worker, 'refresh_forecasts', side_effect=forecast), \
                 patch('api.services.forecast_ready', return_value=True):
                with self.assertRaises(worker.ForecastBatchError) as error:
                    worker.run_station_pipeline(args, ['GOOD0', 'BAD00', 'GOOD1'])
            self.assertEqual(events, [('collect','GOOD0'), ('forecast','GOOD0'),
                ('collect','BAD00'), ('collect','GOOD1'), ('forecast','GOOD1')])
            self.assertEqual(len(error.exception.forecasts), 2)
            self.assertNotIn('--reuse-shared-sources', commands[0])
            self.assertIn('--reuse-shared-sources', commands[2])

    def test_partial_commit_preserves_other_station_and_watermark(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = root/'generations/old'
            (old/'features/stations').mkdir(parents=True)
            (old/'normalized').mkdir()
            (old/'features/stations/OTHER_features.csv').write_text('unchanged-history')
            old_end = '2026-11-27T10:00:00+00:00'
            state = {'stations':['GOOD0','OTHER'], 'sources':'giro', 'batches':['batches/old'],
                     'last_end':old_end, 'generation':'generations/old',
                     'available_stations':['OTHER'], 'input_profile':'candidate-cs50-period-end-v1'}
            (root/'state.json').write_text(json.dumps(state))
            def prepare(data, normalized, features, stations, end):
                self.assertEqual(stations, ['GOOD0'])
                (features/'stations/GOOD0_features.csv').write_text('new-data')
            with patch('sys.argv', ['incremental_update.py','--stations','GOOD0,OTHER',
                    '--refresh-station','GOOD0','--input-profile','candidate-cs50-period-end-v1',
                    '--sources','giro','--workspace',directory,'--end','2026-11-27T10:15:00Z']), \
                 patch('incremental_update.worker_lock') as lock, \
                 patch('incremental_update.prepare_collection_config', return_value=''), \
                 patch('incremental_update.run_command'), \
                 patch('incremental_update.merge_batches'), \
                 patch('data_preparation.candidate_inputs.prepare_live', side_effect=prepare), \
                 patch('incremental_update.validate_generation'), \
                 patch('api.services.get_latest_features') as latest:
                lock.return_value.__enter__.return_value = True
                latest.return_value.model_dump.return_value = {}
                main()
            committed = json.loads((root/'state.json').read_text())
            generation = root/committed['generation']
            self.assertEqual((generation/'features/stations/OTHER_features.csv').read_text(), 'unchanged-history')
            self.assertEqual(committed['available_stations'], ['GOOD0','OTHER'])
            self.assertEqual(committed['station_last_end']['OTHER'], old_end)
            self.assertEqual(committed['station_last_end']['GOOD0'], '2026-11-27T10:15:00+00:00')


if __name__ == '__main__':
    unittest.main()
