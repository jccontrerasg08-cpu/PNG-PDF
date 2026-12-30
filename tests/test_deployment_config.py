import re
import subprocess
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_k8s_deployment_name_matches_service_selector() -> None:
    deployment = yaml.safe_load((REPO_ROOT / "k8s" / "deployment.yaml").read_text())
    service = yaml.safe_load((REPO_ROOT / "k8s" / "service.yaml").read_text())

    deployment_name = deployment["metadata"]["name"]
    assert service["spec"]["selector"]["app"] == deployment["spec"]["selector"]["matchLabels"]["app"]
    assert deployment_name == "anythingintopdfbot"

    pod_spec = deployment["spec"]["template"]["spec"]
    container = pod_spec["containers"][0]
    assert pod_spec["automountServiceAccountToken"] is False
    assert pod_spec["securityContext"]["seccompProfile"]["type"] == "RuntimeDefault"
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["capabilities"]["drop"] == ["ALL"]
    assert container["startupProbe"]["failureThreshold"] == 30
    assert deployment["spec"]["strategy"]["rollingUpdate"]["maxUnavailable"] == 0


def test_deploy_script_requires_an_image_argument() -> None:
    result = subprocess.run(
        [str(REPO_ROOT / "scripts" / "deploy.sh")],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "Usage" in result.stderr


def test_runtime_and_dockerfile_python_versions_match() -> None:
    runtime_version = (REPO_ROOT / "runtime.txt").read_text().strip()
    dockerfile = (REPO_ROOT / "Dockerfile").read_text()

    match = re.search(r"FROM python:([\d.]+)", dockerfile)
    assert match, "Dockerfile base image version not found"
    dockerfile_version = match.group(1)

    assert runtime_version == f"python-{'.'.join(dockerfile_version.split('.')[:2])}"


def test_pyproject_limits_setuptools_to_app_package() -> None:
    pyproject = (REPO_ROOT / "pyproject.toml").read_text()

    assert 'include = ["app*"]' in pyproject


def test_obsolete_tencent_workflow_and_credentials_are_absent() -> None:
    workflows = REPO_ROOT / ".github" / "workflows"
    assert not (workflows / "tencent.yml").exists()
    for workflow in workflows.glob("*.yml"):
        content = workflow.read_text(encoding="utf-8")
        assert "TENCENT_CLOUD" not in content
        assert "TKE_REGISTRY" not in content


def test_tests_workflow_is_reusable_and_validates_pull_requests() -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert "workflow_call:" in workflow
    assert "pull_request:" in workflow
    assert 'branches: ["fix/**"]' in workflow
    assert "python -m pytest -q" in workflow
    assert "docker build --pull --tag anythingintopdfbot:test ." in workflow


def test_production_workflow_is_main_only_and_gated_by_tests() -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "build-and-deploy.yml").read_text()
    assert 'branches: ["main"]' in workflow
    assert "uses: ./.github/workflows/tests.yml" in workflow
    assert "needs: test" in workflow
    assert "workflow_dispatch" not in workflow
    assert "pull_request:" not in workflow
    assert "secrets.KUBE_CONFIG" in workflow
    assert "vars.INGRESS_HOST" in workflow
    assert "environment: production" in workflow
    assert "azure/setup-kubectl@bda439f5f36b99b262ebdcd3613869bddb064c8e" in workflow
    assert ":latest" not in workflow


def test_kustomization_uses_the_canonical_ghcr_image_without_bootstrapping_namespace() -> None:
    config = yaml.safe_load((REPO_ROOT / "k8s" / "kustomization.yaml").read_text())
    assert "namespace.yaml" not in config["resources"]
    assert config["images"] == [
        {
            "name": "anythingintopdfbot",
            "newName": "ghcr.io/jccontrerasg08-cpu/anythingintopdfbot",
            "newTag": "placeholder",
        }
    ]


def test_github_actions_uses_the_documented_ghcr_pipeline() -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "build-and-deploy.yml").read_text()
    assert "GITHUB_REPOSITORY_OWNER,,}" in workflow
    assert "IMAGE_NAME}" in workflow
    assert "GITHUB_SHA}" in workflow
    assert "secrets.GITHUB_TOKEN" in workflow
    assert "kubectl rollout status deployment/anythingintopdfbot" in workflow
    assert "INGRESS_HOST" in workflow
