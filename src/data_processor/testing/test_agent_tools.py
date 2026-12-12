import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from data_processor.agent_tools import create_preprocessor_config, inspect_preprocessor_config

class TestAgentTools(unittest.TestCase):
    def test_create_and_inspect_config(self):
        from shutil import copyfile
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            (base/'configs').mkdir()
            copyfile(root/'configs/customer_m5.yaml',base/'configs/customer_m5.yaml')
            old=Path.cwd()
            try:
                os.chdir(base)
                response=create_preprocessor_config('configs/customer_m5.yaml','configs/m5.json')
                self.assertEqual(response['feature_count'],1672)
                self.assertEqual(inspect_preprocessor_config('configs/m5.json')['features'],1672)
                with self.assertRaises(ValueError):
                    create_preprocessor_config('../secret.yaml','configs/m5.json')
            finally:
                os.chdir(old)
