import ast
import importlib.util
import json
from pathlib import Path
import unittest

from mail_config import mail_environment

spec = importlib.util.spec_from_file_location('deploy', Path(__file__).with_name('deploy-three-node.py'))
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


class DeploymentTests(unittest.TestCase):
    def test_api_release_receives_mail_secret_while_existing_manifest_is_unchanged(self):
        mail = mail_environment({
            'EMAIL_HOST_PASSWORD': 'fake-smtp-code', 'EMAIL_HOST': 'smtp.163.com',
            'EMAIL_HOST_USER': 'sender@example.test', 'DEFAULT_FROM_EMAIL': 'sender@example.test',
            'EMAIL_PORT': '465', 'EMAIL_USE_SSL': 'true', 'EMAIL_USE_TLS': 'false',
        })
        manifest = {'services': {
            'django': {'image': 'old', 'environment': {'EMAIL_HOST_PASSWORD_FILE': '/old'}},
            'mysql': {'image': 'existing-data'},
        }}
        result = deploy.render_release(manifest, 'A', 'new', '/new', {'backend': 'new'}, mail=mail)
        env = result['services']['django']['environment']
        self.assertEqual(env['EMAIL_HOST_PASSWORD'], 'fake-smtp-code')
        self.assertEqual(env['EMAIL_USE_SSL'], 'true')
        self.assertNotIn('EMAIL_HOST_PASSWORD_FILE', env)
        self.assertNotIn('environment', result['services']['mysql'])
        self.assertEqual(manifest['services']['django']['environment'], {'EMAIL_HOST_PASSWORD_FILE': '/old'})

    def test_resolved_release_mounts_follow_new_source_and_secret(self):
        old = '/opt/agent2-cd/releases/old'
        volumes = [{'type':'bind','source':old,'target':'/workspace'},
                   {'type':'bind','source':old+'/secrets/workspace_upstream_token','target':'/run/secrets/token'}]
        result = deploy.render_release({'services':{'django':{'volumes':volumes}}}, 'A', 'new', '/opt/agent2-cd/releases/new', {'backend':'new-image'})
        self.assertEqual([v['source'] for v in result['services']['django']['volumes']],
                         ['/opt/agent2-cd/releases/new','/opt/agent2-cd/releases/new/secrets/workspace_upstream_token'])

    def test_release_changes_executable_images_but_preserves_frozen_adapters(self):
        adapters = {'runtime/local-docker': {'image': 'sha256:historical-A'},
                    'runtime/remote-121-43-28-192': {'image': 'sha256:historical-B'},
                    'runtime/remote-47-96-228-53': {'image': 'sha256:historical-C'}}
        manifest = {'services': {'django': {'image': 'old-backend',
            'environment': {'GIT_REVISION': 'old', 'RUNTIME_ADAPTER_CONFIGS': json.dumps(adapters)},
            'volumes': [{'type': 'bind', 'source': '/opt/agent2-cd/current', 'target': '/workspace'}]},
            'mysql': {'image': 'reviewed-data-image'}}}
        result = deploy.render_release(manifest, 'A', 'new-revision', '/opt/agent2-cd/releases/new', {'backend': 'new-backend'})
        service = result['services']['django']
        self.assertEqual(service['image'], 'new-backend')
        self.assertEqual(service['environment']['GIT_REVISION'], 'new-revision')
        self.assertEqual(json.loads(service['environment']['RUNTIME_ADAPTER_CONFIGS']), adapters)
        self.assertEqual(service['volumes'][0]['source'], '/opt/agent2-cd/releases/new')
        self.assertEqual(result['services']['mysql']['image'], 'reviewed-data-image')
        self.assertEqual(manifest['services']['django']['image'], 'old-backend')

    def test_remote_python_programs_are_valid_before_deployment(self):
        tree = ast.parse(Path(deploy.__file__).read_text())
        checked = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'python' and node.args and isinstance(node.args[0], ast.Constant):
                compile('import json\nDATA=None\n' + node.args[0].value, '<remote operation>', 'exec')
                checked += 1
        self.assertGreaterEqual(checked, 7)

    def test_ssh_arguments_are_shell_quoted_at_remote_boundary(self):
        node = deploy.Node('A', {'ssh': ['ssh', 'root@server']})
        self.assertEqual(node.command(['tar', '-C', '/path with spaces']), ['ssh', 'root@server', "tar -C '/path with spaces'"])


if __name__ == '__main__':
    unittest.main()
