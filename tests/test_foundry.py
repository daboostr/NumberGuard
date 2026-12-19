import json
import subprocess
import threading
import time
import types
import unittest
import uuid
from dataclasses import replace
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from numberguard.app import _foundry_client, parser
from numberguard.foundry import (
    Delivery, FoundryClient, FoundryError, ROLES, az_token, azure_cli_token, managed_identity_token,
    synthetic_envelope,
)
from src.seed import create_database
from src.simulation.service import StreamService


class Response:
    def __init__(self, value):
        self.value = value
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
    def read(self, size):
        return json.dumps(self.value).encode()


class Opener:
    def __init__(self):
        self.requests = []
        self.tools = []
        self.error = None
    def open(self, request, timeout):
        self.requests.append(request)
        if self.error:
            raise HTTPError(request.full_url, self.error, 'error', {}, None)
        if request.method == 'GET':
            name = request.full_url.split('/agents/')[1].split('/')[0]
            return Response({'object': 'agent.version', 'id': name + ':1', 'name': name,
                             'version': '1', 'created_at': 1, 'metadata': None,
                             'definition': {'kind': 'prompt', 'model': 'gpt-4.1', 'tools': self.tools}})
        return Response({'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'Synthetic review'}]}]})


class AzureCliTokenTests(unittest.TestCase):
    @patch('numberguard.foundry.subprocess.run')
    def test_success_uses_noninteractive_powershell_and_validates_output(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, stdout=b'abc.DEF-123_xyz\r\n')
        self.assertEqual(azure_cli_token(), 'abc.DEF-123_xyz')
        args, kwargs = run.call_args
        self.assertEqual(args[0][:4], ['pwsh', '-NoProfile', '-NonInteractive', '-Command'])
        self.assertIn('az account get-access-token --resource https://ai.azure.com', args[0][4])
        self.assertIn('--query accessToken --output tsv', args[0][4])
        self.assertNotIn('abc.DEF-123_xyz', str(args[0]))
        self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
        self.assertEqual(kwargs['stderr'], subprocess.DEVNULL)
        self.assertEqual(kwargs['stdout'], subprocess.PIPE)
        self.assertEqual(kwargs['timeout'], 20)
        self.assertTrue(kwargs['check'])
        self.assertNotIn('shell', kwargs)

    @patch('numberguard.foundry.subprocess.run')
    def test_errors_are_safe_and_no_fallback_occurs(self, run):
        problems = [
            subprocess.CalledProcessError(1, 'secret-argument', output=b'secret-output', stderr=b'secret-error'),
            subprocess.TimeoutExpired('secret-argument', 20, output=b'secret-output'),
            FileNotFoundError('secret-executable'),
        ]
        with patch('numberguard.foundry.az_token') as fallback:
            for problem in problems:
                with self.subTest(problem=type(problem).__name__):
                    run.side_effect = problem
                    with self.assertRaises(FoundryError) as caught:
                        azure_cli_token()
                    self.assertIn('Azure CLI token unavailable', str(caught.exception))
                    self.assertNotIn('secret', str(caught.exception))
                    self.assertTrue(caught.exception.__suppress_context__)
            fallback.assert_not_called()

    @patch('numberguard.foundry.subprocess.run')
    def test_invalid_token_output_is_rejected(self, run):
        for output in (b'', b' ', b'token with spaces', b'token\nextra', b'\xff', b'x' * 32769):
            with self.subTest(output=output[:20]):
                run.return_value = subprocess.CompletedProcess([], 0, stdout=output)
                with self.assertRaises(FoundryError):
                    azure_cli_token()

    def test_auth_option_wires_only_selected_provider(self):
        endpoint = 'https://example.services.ai.azure.com/api/projects/NumberGuard'
        for option, provider in (([], az_token), (['--foundry-auth', 'az-accounts'], az_token),
                                 (['--foundry-auth', 'azure-cli'], azure_cli_token),
                                 (['--foundry-auth', 'managed-identity'], managed_identity_token)):
            args = parser().parse_args(['--foundry', '--foundry-endpoint', endpoint] + option)
            client = _foundry_client(args)
            self.assertIs(client.token_provider, provider)
        with self.assertRaises(SystemExit):
            parser().parse_args(['--foundry-auth', 'other'])


class ManagedIdentityTests(unittest.TestCase):
    def test_only_managed_identity_is_used_and_scope_is_correct(self):
        class Credential:
            def __init__(self, *, client_id):
                self_scope.append(client_id)
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def get_token(self, scope):
                self_scope.append(scope)
                return types.SimpleNamespace(token="abc.def")

        self_scope = []
        identity = types.ModuleType("azure.identity")
        identity.ManagedIdentityCredential = Credential
        azure = types.ModuleType("azure")
        azure.identity = identity
        with patch.dict("sys.modules", {"azure": azure, "azure.identity": identity}), \
                patch.dict("os.environ", {"NUMBERGUARD_MANAGED_IDENTITY_CLIENT_ID":
                                          "44444444-4444-4444-8444-444444444444"}):
            self.assertEqual(managed_identity_token(), "abc.def")
        self.assertEqual(self_scope, ["44444444-4444-4444-8444-444444444444",
                                      "https://ai.azure.com/.default"])

    def test_failure_is_sanitized_and_does_not_fall_back(self):
        identity = types.ModuleType("azure.identity")
        def fail(**kwargs):
            raise RuntimeError("sensitive diagnostic")
        identity.ManagedIdentityCredential = fail
        azure = types.ModuleType("azure")
        azure.identity = identity
        with patch.dict("sys.modules", {"azure": azure, "azure.identity": identity}), \
                patch("numberguard.foundry.azure_cli_token") as cli, \
                patch("numberguard.foundry.az_token") as az:
            with self.assertRaises(FoundryError) as caught:
                managed_identity_token()
            self.assertNotIn("sensitive", str(caught.exception))
            cli.assert_not_called()
            az.assert_not_called()


class FoundryTests(unittest.TestCase):
    def setUp(self):
        self.path = Path.cwd() / ('test-foundry-' + uuid.uuid4().hex + '.sqlite3')
        create_database(self.path)
        self.now = 1_000_000
        self.stream = StreamService(self.path, cadence_seconds=30, clock=lambda: self.now)
        self.stream.start(duration_seconds=60)
        self.now += 60_000
        self.events = self.stream.list_events()
        self.agents = {role: ('numberguard-' + role, '1') for role in ROLES}
        self.opener = Opener()
        self.client = FoundryClient('https://example.services.ai.azure.com/api/projects/NumberGuard', self.agents,
                                    token_provider=lambda: 'not-a-real-token', opener=self.opener)

    def tearDown(self):
        self.stream.close()
        self.path.unlink(missing_ok=True)

    def wait(self, delivery, count):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            results = delivery.snapshot()
            if len(results) == count and all(x['status'] not in ('running', 'queued') for x in results):
                return results
            time.sleep(.01)
        self.fail('Background delivery did not finish')

    def test_closed_schema_and_egress_request(self):
        event = self.events[0]
        envelope = synthetic_envelope(event, 'a' * 32)
        self.assertNotIn(event.phone, json.dumps(envelope))
        self.assertNotIn(event.actor, json.dumps(envelope))
        self.assertEqual(self.client.invoke(ROLES[0], event, 'a' * 32), 'Synthetic review')
        request = self.opener.requests[-1]
        body = json.loads(request.data)
        self.assertEqual(body['agent_reference'], {'type': 'agent_reference', 'name': self.agents[ROLES[0]][0], 'version': '1'})
        self.assertEqual(body['tool_choice'], 'none')
        self.assertEqual(body['max_output_tokens'], 1024)
        self.assertFalse(body['store'])
        self.assertNotIn(event.phone, request.data.decode())
        self.assertTrue(request.full_url.endswith('/openai/v1/responses'))
        self.assertTrue(self.opener.requests[0].full_url.endswith(
            '/agents/numberguard-authentication/versions/1?api-version=v1'))

    def test_related_evidence_contains_actual_prior_event(self):
        hero = next(event for event in self.events if event.risk == 'high')
        previous = next(event for event in self.events if event.sequence == hero.evidence[0])
        self.client.invoke(ROLES[2], hero, 'a' * 32, related=(previous,))
        body = json.loads(self.opener.requests[-1].data)
        payload = json.loads(body['input'][body['input'].index('{'):])
        self.assertEqual(payload['event']['kind'], 'sim_swap')
        self.assertEqual(payload['related_evidence'][0]['kind'], 'insider_access')
        self.assertEqual(payload['related_evidence'][0]['sequence'], previous.sequence)
        self.assertEqual(payload['event']['line'], payload['related_evidence'][0]['line'])
        self.assertNotIn(hero.phone, json.dumps(payload))

    def test_long_completed_responses_are_not_silently_truncated(self):
        long_text = "x" * 1500
        original_open = self.opener.open

        def open_response(request, timeout):
            if request.method == 'POST':
                return Response({'status': 'completed', 'output': [
                    {'type': 'message', 'content': [{'type': 'output_text', 'text': long_text}]}]})
            return original_open(request, timeout)

        self.opener.open = open_response
        self.assertEqual(self.client.invoke(ROLES[0], self.events[0], 'a' * 32), long_text)

    def test_incomplete_reason_is_allowlisted(self):
        original_open = self.opener.open
        reason = ["max_output_tokens"]
        def open_response(request, timeout):
            if request.method == 'POST':
                return Response({'status': 'incomplete', 'incomplete_details': {'reason': reason[0]}})
            return original_open(request, timeout)
        self.opener.open = open_response
        with self.assertRaises(FoundryError) as caught:
            self.client.invoke(ROLES[0], self.events[0], 'a' * 32)
        self.assertIn("max_output_tokens", str(caught.exception))
        reason[0] = "secret-service-detail"
        with self.assertRaises(FoundryError) as caught:
            self.client.invoke(ROLES[0], self.events[0], 'a' * 32)
        self.assertNotIn(reason[0], str(caught.exception))

    def test_missing_or_cross_run_evidence_fails_closed(self):
        hero = next(event for event in self.events if event.risk == 'high')
        previous = next(event for event in self.events if event.sequence == hero.evidence[0])
        with self.assertRaises(FoundryError):
            self.client.invoke(ROLES[2], hero, 'a' * 32)
        other_run = replace(previous, run_id=2, id=10004 + previous.sequence)
        with self.assertRaises(FoundryError):
            self.client.invoke(ROLES[2], hero, 'a' * 32, related=(other_run,))
        delivery = Delivery(self.client)
        try:
            delivery.submit([hero, other_run])
            results = self.wait(delivery, 8)
            hero_results = [item for item in results if item['run_id'] == hero.run_id]
            self.assertTrue(all(item['status'] == 'failed' for item in hero_results))
        finally:
            delivery.close()

    @patch('numberguard.foundry.subprocess.run')
    def test_cli_auth_failure_does_not_send_request(self, run):
        run.side_effect = subprocess.CalledProcessError(1, 'secret', stderr=b'secret')
        self.client.token_provider = azure_cli_token
        with self.assertRaises(FoundryError) as caught:
            self.client.invoke(ROLES[0], self.events[0], 'a' * 32)
        self.assertIn('Azure CLI token unavailable', str(caught.exception))
        self.assertNotIn('secret', str(caught.exception))
        self.assertEqual(self.opener.requests, [])

    def test_reject_real_data_and_unsafe_agents(self):
        for bad in (replace(self.events[0], synthetic=False), replace(self.events[0], phone='425-555-0199'),
                    replace(self.events[0], actor='real name'), replace(self.events[0], kind='untrusted')):
            with self.assertRaises(ValueError):
                self.client.invoke(ROLES[0], bad, 'a' * 32)
        self.assertFalse(self.opener.requests)
        self.opener.tools = [{'type': 'mcp'}]
        with self.assertRaises(FoundryError):
            self.client.invoke(ROLES[0], self.events[0], 'a' * 32)
        self.assertEqual(len(self.opener.requests), 1)

    def test_all_elapsed_events_deduplicated_and_live_outcomes(self):
        delivery = Delivery(self.client)
        try:
            delivery.submit(self.events)
            delivery.submit(self.events)
            results = self.wait(delivery, len(self.events) * 4)
            self.assertTrue(all(x['status'] == 'completed' for x in results))
            self.assertEqual(len(self.opener.requests), len(self.events) * 8)
            self.assertEqual({(r['run_id'], r['sequence']) for r in results}, {(e.run_id, e.sequence) for e in self.events})
            self.assertEqual(self.stream.status().state, 'completed')
        finally:
            delivery.close()

    def test_failed_unavailable_and_validation_visible(self):
        self.opener.error = 403
        delivery = Delivery(self.client)
        try:
            delivery.submit([self.events[0], replace(self.events[0], phone='real')])
            results = self.wait(delivery, 5)
            self.assertEqual(sum(r['status'] == 'failed' for r in results), 5)
            self.assertTrue(any('rejected' in r['detail'] for r in results))
        finally:
            delivery.close()
        self.opener.error = 503
        delivery = Delivery(self.client)
        try:
            delivery.submit([self.events[0]])
            self.assertTrue(all(r['status'] == 'unavailable' for r in self.wait(delivery, 4)))
        finally:
            delivery.close()
        def no_token():
            raise FoundryError('Credential unavailable')
        self.client.token_provider = no_token
        self.client._token_until = 0
        delivery = Delivery(self.client)
        try:
            delivery.submit([self.events[0]])
            self.assertTrue(all(r['status'] == 'unavailable' for r in self.wait(delivery, 4)))
        finally:
            delivery.close()

    def test_endpoint_restrictions(self):
        for endpoint in ('http://example.services.ai.azure.com/api/projects/x',
                         'https://evil.example/api/projects/x',
                         'https://user@example.services.ai.azure.com/api/projects/x'):
            with self.assertRaises(ValueError):
                FoundryClient(endpoint, self.agents)

    def test_expected_error_does_not_stop_worker(self):
        class Client:
            def invoke(self, role, event, instance, stop, related=()):
                if role == ROLES[0]:
                    raise FoundryError('Expected service error', status='failed')
                return 'Synthetic review'

        delivery = Delivery(Client())
        try:
            delivery.submit([self.events[0]])
            results = self.wait(delivery, 4)
            self.assertEqual([r['status'] for r in results],
                             ['failed', 'completed', 'completed', 'completed'])
            self.assertTrue(delivery.thread.is_alive())
        finally:
            delivery.close()

    def test_close_waits_for_in_flight_call_before_returning(self):
        entered, release, closed = threading.Event(), threading.Event(), threading.Event()

        class BlockingClient:
            def invoke(self, role, event, instance, stop, related=()):
                entered.set()
                if not release.wait(3):
                    raise AssertionError('Test synchronization failed')
                return 'Synthetic review'

        delivery = Delivery(BlockingClient())
        delivery.submit([self.events[0]])
        self.assertTrue(entered.wait(3))
        result = {}

        def close_delivery():
            result['drained'] = delivery.close()
            closed.set()

        closer = threading.Thread(target=close_delivery)
        closer.start()
        try:
            self.assertFalse(closed.wait(0.1))
            release.set()
            self.assertTrue(closed.wait(3))
            self.assertTrue(result['drained'])
            self.assertFalse(delivery.thread.is_alive())
            self.assertFalse(any(item['status'] in ('queued', 'running')
                                 for item in delivery.snapshot()
                                 if item['agent'] != 'delivery worker'))
        finally:
            release.set()
            closer.join(3)
            delivery.close()

    def test_unexpected_error_stops_worker_and_exposes_safe_diagnostic(self):
        for error_type in (RuntimeError, SystemExit):
            with self.subTest(error_type=error_type):
                entered, release = threading.Event(), threading.Event()

                class BrokenClient:
                    def invoke(self, role, event, instance, stop, related=()):
                        entered.set()
                        if not release.wait(3):
                            raise AssertionError('Test synchronization failed')
                        raise error_type('sensitive-token-must-not-be-logged')

                with self.assertLogs('numberguard.foundry', level='ERROR') as logs:
                    delivery = Delivery(BrokenClient())
                    try:
                        delivery.submit([self.events[0]])
                        self.assertTrue(entered.wait(3))
                        release.set()
                        results = self.wait(delivery, 5)
                        delivery.thread.join(3)
                        self.assertFalse(delivery.thread.is_alive())
                        self.assertEqual(sum(r['status'] == 'unavailable' for r in results), 4)
                        diagnostic = next(r for r in results if r['agent'] == 'delivery worker')
                        self.assertEqual(diagnostic['status'], 'failed')
                        self.assertIn(error_type.__name__, diagnostic['detail'])
                        delivery.submit([self.events[1]])
                        results = self.wait(delivery, 9)
                        self.assertTrue(all(r['status'] == 'unavailable'
                                            for r in results if r['agent'] != 'delivery worker'))
                        self.assertNotIn('sensitive-token', json.dumps(results))
                    finally:
                        release.set()
                        delivery.close()
                self.assertIn(error_type.__name__, '\n'.join(logs.output))
                self.assertNotIn('sensitive-token', '\n'.join(logs.output))


if __name__ == '__main__':
    unittest.main()
