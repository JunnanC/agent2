from unittest.mock import Mock

from django.test import SimpleTestCase

from apps.provisioning.adapters import DockerLocalAdapter


class ResourceUsageTests(SimpleTestCase):
    def docker_client(self):
        client = Mock()
        client.info.return_value = {"NCPU": 4, "MemTotal": 1024 * 1024 * 1024}
        client.containers.return_value = [{"Id": "one"}, {"Id": "two"}]
        client.stats.return_value = {
            "cpu_stats": {
                "cpu_usage": {"total_usage": 200},
                "system_cpu_usage": 1000,
                "online_cpus": 4,
            },
            "precpu_stats": {"cpu_usage": {"total_usage": 100}, "system_cpu_usage": 600},
            "memory_stats": {
                "usage": 100 * 1024 * 1024,
                "stats": {
                    "inactive_file": 20 * 1024 * 1024,
                },
            },
        }
        return client

    def test_sums_workloads_and_excludes_reclaimable_memory(self):
        client = self.docker_client()
        health = DockerLocalAdapter(client=client).health()
        self.assertEqual(health["status"], "HEALTHY")
        self.assertEqual(health["available_cpu_millicores"], 4000)
        usage = health["usage"]
        self.assertEqual(usage["cpu_percent"], 50.0)
        self.assertEqual(usage["memory_used_mb"], 160.0)
        self.assertEqual(usage["memory_percent"], 15.6)
        self.assertEqual(client.stats.call_args.kwargs, {"stream": False})

    def test_idle_and_failed_collection_are_distinct(self):
        client = self.docker_client()
        client.containers.return_value = []
        usage = DockerLocalAdapter(client=client).health()["usage"]
        self.assertEqual(usage["cpu_percent"], 0)
        self.assertEqual(usage["memory_percent"], 0)
        client.containers.side_effect = PermissionError()
        health = DockerLocalAdapter(client=client).health()
        self.assertEqual(health["status"], "HEALTHY")
        self.assertEqual(health["usage"]["status"], "UNAVAILABLE")
        self.assertNotIn("cpu_percent", health["usage"])

    def test_missing_cpu_baseline_is_not_reported_as_zero(self):
        client = self.docker_client()
        client.stats.return_value["precpu_stats"] = {}
        usage = DockerLocalAdapter(client=client).health()["usage"]
        self.assertEqual(usage["status"], "PARTIAL")
        self.assertIsNone(usage["cpu_percent"])
        self.assertEqual(usage["memory_percent"], 15.6)
