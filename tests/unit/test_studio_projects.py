import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from nexus.studio.server import StudioServer


class ProjectIsolationTests(unittest.TestCase):
    def test_folder_http_interface_uses_current_project_and_preserves_text(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            server = StudioServer(0, conversation_db=Path(directory) / 'studio.sqlite')
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def post(route, body, project='local'):
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                headers = {'Origin': f'http://127.0.0.1:{server.server_port}', 'X-Nexus-Token': server.token,
                           'X-Nexus-Project': project, 'Content-Type': 'application/json'}
                connection.request('POST', route, json.dumps(body), headers)
                response = connection.getresponse()
                data = json.loads(response.read())
                connection.close()
                return response.status, data
            try:
                _, doc = post('/api/documents', {'name': 'a.md', 'text': 'Synthetic document.'})
                _, folder = post('/api/atlas/folders/create', {'name': 'Policies'})
                status, _ = post('/api/atlas/folders/move', {'document_id': doc['node_id'], 'folder_id': folder['id']})
                self.assertEqual(status, 200)
                _, atlas = post('/api/atlas', {})
                self.assertEqual(atlas['organization']['assignments'][doc['node_id']], folder['id'])
                self.assertEqual(post('/api/documents/view', {'revision_id': doc['revision_id']})[1]['text'], 'Synthetic document.')
                status, updated = post('/api/documents/replace', {'node_id': doc['node_id'], 'name': 'a.md',
                    'text': 'Updated synthetic document.', 'corpus_fingerprint': server.corpus_fingerprint()})
                self.assertEqual(status, 200)
                self.assertEqual(updated['node_id'], doc['node_id'])
                self.assertEqual(post('/api/documents/view', {'revision_id': updated['revision_id']})[1]['text'], 'Updated synthetic document.')
                self.assertEqual(post('/api/atlas', {})[1]['organization']['assignments'][doc['node_id']], folder['id'])
                _, project = post('/api/projects', {'name': 'Other'})
                self.assertEqual(post('/api/atlas/folders/move', {'document_id': doc['node_id'], 'folder_id': folder['id']}, project['id'])[0], 400)
            finally:
                server.shutdown(); server.server_close(); thread.join()

    def test_atlas_folders_persist_and_remove_assignments_with_sources(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            path = Path(directory) / 'studio.sqlite'
            server = StudioServer(0, conversation_db=path)
            try:
                from nexus.local_lab import LocalLab
                lab = LocalLab()
                doc = lab.add('first.md', 'Synthetic source.')
                server.replace_corpus(lab)
                store = server.corpus_store
                folder = store.create_folder('local', 'Políticas')
                store.move_document('local', doc['node_id'], folder['id'])
                with self.assertRaises(ValueError):
                    store.create_folder('local', 'políticas')
                second = store.create_project('Outro')
                with self.assertRaises(ValueError):
                    store.move_document(second, doc['node_id'], folder['id'])
                self.assertEqual(store.folder_state('local')['assignments'][doc['node_id']], folder['id'])
            finally:
                server.server_close()
            server = StudioServer(0, conversation_db=path)
            try:
                store = server.corpus_store
                self.assertEqual(store.folder_state('local')['assignments'][doc['node_id']], folder['id'])
                server.replace_corpus(LocalLab())
                self.assertEqual(store.folder_state('local')['assignments'], {})
                self.assertEqual(store.folder_state('local')['folders'][0]['name'], 'Políticas')
            finally:
                server.server_close()

    def test_projects_keep_sources_and_conversations_separate_after_restart(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            path = Path(directory) / 'studio.sqlite'
            server = StudioServer(0, conversation_db=path)
            def run(server):
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                return thread
            thread = run(server)
            def request(method, route, body=None, project='local'):
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                headers = {'Origin': f'http://127.0.0.1:{server.server_port}',
                           'X-Nexus-Token': server.token, 'X-Nexus-Project': project,
                           'Content-Type': 'application/json'}
                connection.request(method, route, json.dumps(body) if body is not None else None, headers)
                response = connection.getresponse()
                result = json.loads(response.read())
                connection.close()
                return response.status, result
            try:
                self.assertEqual(request('POST', '/api/documents', {'name': 'original.txt', 'text': 'alpha unique'})[0], 200)
                original_revision = request('GET', '/api/session')[1]['documents'][0]['revision_id']
                self.assertEqual(request('POST', '/api/documents/view', {'revision_id': original_revision})[1]['text'], 'alpha unique')
                old_chat = request('POST', '/api/conversations', {})[1]['id']
                project = request('POST', '/api/projects', {'name': 'Segundo'})[1]['id']
                self.assertEqual(request('GET', '/api/session', project=project)[1]['documents'], [])
                self.assertEqual(request('POST', '/api/documents/view', {'revision_id': original_revision}, project)[0], 400)
                self.assertEqual(request('GET', '/api/conversations', project=project)[1]['conversations'], [])
                self.assertEqual(request('GET', '/api/conversations/' + old_chat, project=project)[0], 404)
                self.assertEqual(request('POST', '/api/documents', {'name': 'novo.txt', 'text': 'beta unique'}, project)[0], 200)
                new_chat = request('POST', '/api/conversations', {}, project)[1]['id']
                self.assertEqual(request('GET', '/api/conversations/' + new_chat)[0], 404)
                self.assertEqual([x['name'] for x in request('GET', '/api/session')[1]['documents']], ['original.txt'])
                self.assertEqual(request('GET', '/api/session', project='invalid')[0], 404)
            finally:
                server.shutdown(); server.server_close(); thread.join()
            server = StudioServer(0, conversation_db=path)
            thread = run(server)
            try:
                self.assertEqual([x['name'] for x in request('GET', '/api/session', project=project)[1]['documents']], ['novo.txt'])
                self.assertEqual(request('GET', '/api/conversations', project=project)[1]['conversations'][0]['id'], new_chat)
                self.assertEqual(request('GET', '/api/conversations')[1]['conversations'][0]['id'], old_chat)
                blocked = request('POST', '/api/projects', {'name': 'Com checkpoint'})[1]['id']
                blocked_chat = request('POST', '/api/conversations', {}, blocked)[1]['id']
                server.conversation_store().track_checkpoint('local', blocked, blocked_chat, 'checkpoint-test')
                self.assertEqual(request('POST', '/api/projects/delete', {'project_id': blocked})[0], 400)
                self.assertEqual(request('GET', '/api/conversations/' + blocked_chat, project=blocked)[0], 200)
                self.assertEqual(request('POST', '/api/projects/delete', {'project_id': 'local'})[0], 400)
                self.assertEqual(request('POST', '/api/projects/delete', {'project_id': project}, project)[0], 200)
                self.assertEqual(request('GET', '/api/session', project=project)[0], 404)
                self.assertEqual(request('GET', '/api/conversations/' + new_chat)[0], 404)
                self.assertEqual([x['name'] for x in request('GET', '/api/session')[1]['documents']], ['original.txt'])
                self.assertEqual(request('GET', '/api/conversations/' + old_chat)[0], 200)
            finally:
                server.shutdown(); server.server_close(); thread.join()
