"""Offline tests of the Pulumi program with Pulumi's mocks (no Google Cloud access).

    cd infrastructure && uv run --with pytest pytest -q tests
"""
import importlib.util
from pathlib import Path

import pulumi
import pytest
from pulumi.runtime.config import set_all_config

PROGRAM = Path(__file__).resolve().parents[1] / "__main__.py"
BASE_CONFIG = {
    "gcp:project": "deploy-proj",
    "gcp:region": "us-central1",
    "turbo-infrastructure:trainingProject": "train-proj",
    "turbo-infrastructure:clusterName": "everfit",
    "turbo-infrastructure:zone": "us-central1-a",
    "turbo-infrastructure:machineType": "e2-medium",
    "turbo-infrastructure:nodeCount": "1",
    "turbo-infrastructure:diskSizeGb": "30",
    "turbo-infrastructure:trainingBucket": "training-bucket",
    "turbo-infrastructure:artifactsBucket": "artifacts-bucket",
    "turbo-infrastructure:trainingJob": "training-job",
    "turbo-infrastructure:trainingRegion": "us-central1",
    "turbo-infrastructure:adminCidr": "203.0.113.7/32",
    "turbo-infrastructure:referenceModelPath": "reference_model/model.pkl",
}


class Mocks(pulumi.runtime.Mocks):
    def __init__(self):
        self.resources = []

    def new_resource(self, args):
        self.resources.append((args.typ, args.name, args.inputs))
        outputs = dict(args.inputs)
        if args.typ == "gcp:serviceaccount/account:Account":     # computed by Google Cloud
            outputs["email"] = f"{args.inputs['accountId']}@{args.inputs['project']}.iam.gserviceaccount.com"
            outputs["name"] = f"projects/{args.inputs['project']}/serviceAccounts/{outputs['email']}"
        return f"{args.name}-id", outputs

    def call(self, args):
        return {}


def load_program(extra=None):
    mocks = Mocks()
    pulumi.runtime.set_mocks(mocks, project="turbo-infrastructure", stack="test", preview=False)
    set_all_config({**BASE_CONFIG, **(extra or {})})
    spec = importlib.util.spec_from_file_location("everfit_infra_program", PROGRAM)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, mocks


@pulumi.runtime.test
def test_node_pool_autoscales_from_one_to_three_nodes():
    program, mocks = load_program()

    def check(_):
        pools = [i for t, _n, i in mocks.resources if t == "gcp:container/nodePool:NodePool"]
        assert pools[0]["autoscaling"] == {"minNodeCount": 1, "maxNodeCount": 3}
        assert pools[0]["nodeCount"] == 1 and pools[0]["nodeConfig"]["machineType"] == "e2-medium"
        assert program.node_pool._protect is True

    return program.node_pool.urn.apply(check)


@pulumi.runtime.test
def test_artifact_registry_survives_shutdown():
    program, _ = load_program()
    assert program.registry._protect is True            # skipped by destroy --exclude-protected
    return program.registry.urn


@pulumi.runtime.test
def test_cloud_run_and_secret_manager_apis_are_enabled():
    program, mocks = load_program()

    def check(_):
        services = {i["service"] for t, _n, i in mocks.resources if t == "gcp:projects/service:Service"}
        assert {"run.googleapis.com", "secretmanager.googleapis.com", "container.googleapis.com"} <= services

    return program.cluster.urn.apply(check)


@pytest.mark.parametrize("extra, message", [
    ({"turbo-infrastructure:maxNodeCount": "5"}, "maxNodeCount"),
    ({"turbo-infrastructure:nodeCount": "2"}, "exactly one node"),
    ({"turbo-infrastructure:machineType": "n2-highmem-8"}, "Machine type"),
])
def test_cost_guardrails(extra, message):
    with pytest.raises(ValueError, match=message):
        load_program(extra)
