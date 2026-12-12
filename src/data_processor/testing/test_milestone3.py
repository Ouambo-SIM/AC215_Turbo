import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import numpy as np

from data_processor.config import CustomerConfig, TrainerConfig, load_customer_config, load_trainer_config
from data_processor.config_builder import generate_trainer_config, save_config
from data_processor.preprocessing import prepare_records
from data_processor.preprocessor_builder import preprocessor_builder
from data_processor.supabase_source import fetch_records
from data_processor.integration_demo import build_example_record


ROOT = Path(__file__).resolve().parents[1]


class FakeResponse:
    def __init__(self, records):
        self.data = json.dumps(records).encode()
    def read(self):
        return self.data
    def close(self):
        pass


class TestMilestone3(unittest.TestCase):
    def test_existing_m5_data_and_trainer(self):
        cfg = load_customer_config(ROOT / 'configs/customer_m5.yaml')
        frame, report = prepare_records([build_example_record(0), build_example_record(1)], cfg)
        self.assertEqual(frame.shape, (2, 1672))
        self.assertEqual(report['feature_count'], 1672)
        trainer = generate_trainer_config(cfg, list(frame.columns))
        self.assertEqual(len(trainer.numeric_features) + len(trainer.categorical_features), 1672)
        self.assertEqual(len(trainer.categorical_features), 4 * 129)  # current + each lag
        transformed = preprocessor_builder(trainer).fit_transform(frame)
        self.assertEqual(transformed.shape[0], 2)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'config.json'
            save_config(trainer, path)
            reloaded = load_trainer_config(path)
            self.assertEqual(reloaded.model_dump(), trainer.model_dump())

    def test_reject_schema_and_collision(self):
        cfg = load_customer_config(ROOT / 'configs/customer_m5.yaml')
        row = build_example_record()
        del row['lag_features']['wday_lag2']
        with self.assertRaisesRegex(ValueError, 'Missing'):
            prepare_records([row], cfg)
        row = build_example_record()
        row['lag_features']['month'] = 12
        with self.assertRaisesRegex(ValueError, 'collision'):
            prepare_records([row], cfg)

    def test_raw_lags_grouped_without_leakage(self):
        cfg = CustomerConfig.model_validate({
            'customer_id':'demo',
            'source': {'table':'sales_records'},
            'features': {'mode':'raw_timeseries', 'current':['price', 'store_id'],
                         'history':['sales'], 'lag_count':2,'date_column':'date',
                         'group_columns':['store_id'],'target':'sales',
                         'numeric':['price','sales'], 'categorical':['store_id']}
        })
        records=[]
        for store in ['A','B']:
            for day in range(1,5):
                records.append({'store_id':store,'date':f'2026-01-0{day}',
                                'price':1.0,'sales': day+(100 if store=='B' else 0)})
        frame,report=prepare_records(records,cfg)
        self.assertEqual(frame.shape,(4,5))
        self.assertEqual(frame['sales_lag1'].tolist(),[2,3,102,103])
        self.assertEqual(frame['sales_lag2'].tolist(),[1,2,101,102])

    def test_dynamic_flat_schema(self):
        cfg=CustomerConfig.model_validate({'customer_id':'test', 'source': {},
             'features':{'mode':'flat','numeric':['price'],'categorical':['city'],
                         'target':'sales','nonnegative':['price']}})
        frame, report=prepare_records([{'id':1,'price':2,'city':'B','sales':3}],cfg)
        self.assertEqual(list(frame.columns),['price','city','sales'])
        trainer=generate_trainer_config(cfg,list(frame.columns))
        self.assertEqual(trainer.numeric_features,['price'])
        self.assertEqual(trainer.categorical_features,['city'])
        with self.assertRaisesRegex(ValueError,'nonnegative'):
            prepare_records([{'price':-2,'city':'B','sales':3}],cfg)

    def test_config_rejects_unsafe_and_unknown_transforms(self):
        with self.assertRaises(ValueError):
            CustomerConfig.model_validate({'customer_id':'foo','source':{'table':'sales_records;DROP'},'features':{'mode':'flat'}})
        with self.assertRaises(ValueError):
            TrainerConfig.model_validate({'customer_id':'a','numeric_features':['x'], 'categorical_features':[], 'transformations':{'scaler':'arbitrary_code'}})

    def test_supabase_paginated_read_only(self):
        cfg=CustomerConfig.model_validate({'customer_id':'demo','source':{'table':'sales_records','batch_size':2,'max_rows':5},'features':{'mode':'flat'}})
        seen=[]
        def fake_request(req,timeout):
            seen.append((req.full_url,req.get_method()))
            if 'offset=0' in req.full_url:
                return FakeResponse([{'id':1},{'id':2}])
            if 'offset=2' in req.full_url:
                return FakeResponse([{'id':3}])
            return FakeResponse([])
        with patch.dict(os.environ, {'SUPABASE_URL':'https://demo.supabase.co','SUPABASE_KEY':'dummy'},clear=False):
            records=fetch_records(cfg, fake_request)
        self.assertEqual([x['id'] for x in records],[1,2,3])
        self.assertEqual(len(seen),2)
        self.assertTrue(all(method=='GET' for _,method in seen))


if __name__=='__main__':unittest.main()
