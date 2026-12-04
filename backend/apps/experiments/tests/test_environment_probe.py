from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from docker.errors import DockerException, ImageNotFound

from apps.experiments.environments import run_environment_test
from apps.provisioning.stdio import resolve_stdio_image


class EnvironmentProbeTests(SimpleTestCase):
    def test_uncached_approved_registry_image_is_pulled_by_digest(self):
        client = Mock()
        reference = "registry.example/stdio@sha256:approved"
        client.images.get.side_effect = [
            ImageNotFound("missing repository digest"),
            ImageNotFound("missing local image ID"),
            SimpleNamespace(id="sha256:config"),
        ]
        assert resolve_stdio_image(client, reference, "sha256:approved") == reference
        client.images.pull.assert_called_once_with(reference)

    def test_local_build_uses_only_matching_approved_image_id(self):
        client = Mock()
        client.images.get.side_effect = [
            ImageNotFound("missing"),
            SimpleNamespace(id="sha256:approved"),
        ]
        assert (
            resolve_stdio_image(client, "repo@sha256:approved", "sha256:approved")
            == "sha256:approved"
        )
        client.images.get.side_effect = [
            ImageNotFound("missing"),
            SimpleNamespace(id="sha256:other"),
        ]
        with self.assertRaises(RuntimeError):
            resolve_stdio_image(client, "repo@sha256:approved", "sha256:approved")

    def test_probe_checks_output_and_distinguishes_missing_images_from_docker_failure(self):
        config = {
            "language": "java",
            "image_registry": "localhost:5000",
            "image_repository": "stdio",
            "image_digest": "sha256:approved",
            "runtime_adapter_config_ref": "local",
            "environment_id": "java",
            "cpu_millicores": 1000,
            "memory_mb": 512,
        }
        with (
            patch("apps.experiments.environments.runtime_cache") as cache,
            patch("apps.experiments.environments.runtime_client") as runtime,
            patch("apps.experiments.environments.StdioExecutor") as executor,
        ):
            client = runtime.return_value.__enter__.return_value
            executor.return_value.execute.return_value = (
                None,
                [SimpleNamespace(status="PASSED", stdout="environment-ok\n", stderr="")],
            )
            run_environment_test.run("test", config)
            assert cache.return_value.set.call_args.args[1]["status"] == "PASSED"
            assert executor.return_value.execute.call_args.kwargs["compile_memory_mb"] == 1024
            executor.return_value.close.assert_called_once()
            client.images.get.side_effect = ImageNotFound("missing")
            run_environment_test.run("test", config)
            assert cache.return_value.set.call_args.args[1]["reason"] == "image_unavailable"
            client.images.get.side_effect = DockerException("offline")
            run_environment_test.run("test", config)
            assert cache.return_value.set.call_args.args[1]["reason"] == "runtime_unavailable"
