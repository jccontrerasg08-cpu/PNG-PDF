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


def test_obsolete_tencent_placeholder_workflow_is_not_active() -> None:
    assert not (REPO_ROOT / ".github" / "workflows" / "tencent.yml").exists()


def test_github_actions_uses_the_documented_ghcr_pipeline() -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "build-and-deploy.yml").read_text()
    assert "ghcr.io/${GITHUB_REPOSITORY_OWNER}/${IMAGE_NAME}:${GITHUB_SHA}" in workflow
    assert "secrets.KUBE_CONFIG" in workflow
    assert "kubectl rollout status deployment/anythingintopdfbot" in workflow
