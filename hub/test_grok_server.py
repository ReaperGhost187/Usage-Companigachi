"""Exercise the server reader without a desktop, credentials, or a network."""
import unittest
from unittest.mock import patch

import grok_server as grok


class Node:
    def __init__(self, role, name='', description='', action=None, callback=None):
        self.role, self.name, self.description = role, name, description
        self.action, self.callback = action, callback
        self.parent, self.children = None, []

    def add(self, *nodes):
        for node in nodes:
            node.parent = self
            self.children.append(node)
        return self

    def get_role_name(self): return self.role
    def get_name(self): return self.name
    def get_description(self): return self.description
    def get_parent(self): return self.parent
    def get_child_count(self): return len(self.children)
    def get_child_at_index(self, index): return self.children[index]
    def get_n_actions(self): return int(self.action is not None)
    def get_action_name(self, index): return [self.action][index]

    def do_action(self, index):
        self.callback(self.get_action_name(index))
        return True


class GrokReaderTests(unittest.TestCase):
    def stub(self, name, **kwargs):
        task = patch(name, **kwargs)
        self.addCleanup(task.stop)
        return task.start()

    def setUp(self):
        self.app = Node('application', 'Grok Bot')
        self.actions = []

        def show(view):
            def switch(action):
                self.actions.append(action)
                self.app.children.clear()
                self.app.add(view)
            return switch

        self.account = Node('button', description='Open account menu', action='open')
        self.home = Node('landmark').add(self.account)
        self.app.add(self.home)
        self.bar = Node('level bar', 'Weekly usage: 1% used')
        self.section = Node('section').add(
            Node('static', 'Weekly usage'), self.bar, Node('static', 'Resets in 7 days'))
        self.meter = Node('landmark', 'Usage').add(
            self.section, Node('button', 'Close dialog', action='press', callback=show(self.home)))
        self.general = Node('landmark', 'General').add(
            Node('button', 'General'), Node('button', 'Usage', action='press', callback=show(self.meter)),
            Node('button', 'Close dialog', action='press', callback=show(self.home)))
        self.menu = Node('panel').add(
            Node('menu item', 'Settings', action='select', callback=show(self.general)))
        self.account.callback = show(self.menu)
        self.idle = self.stub('grok_server.idle_s', return_value=121)
        self.find = self.stub('grok_server.find_app', return_value=self.app)
        self.send = self.stub('grok_server.exchange')
        self.stub('grok_server.time.time', return_value=1712345678)
        self.stub('grok_server.time.sleep')
        self.log = self.stub('builtins.print')

    def test_fresh_weekly_only_and_close(self):
        self.assertEqual(grok.main(), 0)
        self.assertEqual(self.actions, ['open', 'select', 'press', 'press'])
        self.assertEqual(self.app.children, [self.home])
        self.send.assert_called_once_with({'x': {
            'weekly': {'used': 1, 'reset_at': None}, 'session': None,
            'observed_at': 1712345678, 'source': 'server-grok'}})

    def test_avoid_active_or_unavailable_desktop(self):
        for age in (0, 120):
            self.idle.return_value = age
            self.assertEqual(grok.main(), 0)
        self.find.assert_not_called()
        self.send.assert_not_called()

    def test_leave_existing_modal_alone(self):
        for role in ('dialog', 'menu', 'popup menu', 'menu item'):
            self.app.children = [self.home, Node(role)]
            self.assertEqual(grok.main(), 0)
        self.assertFalse(self.actions)
        self.send.assert_not_called()

    def test_stop_as_soon_as_input_resumes(self):
        self.idle.side_effect = lambda: 0 if len(self.actions) == 2 else 200
        self.assertEqual(grok.main(), 0)
        self.assertEqual(self.actions, ['open', 'select'])
        self.send.assert_not_called()

    def test_refuse_unexpected_action_or_duplicate_button(self):
        self.account.action = 'click'
        self.assertEqual(grok.main(), 0)
        self.account.action = 'open'
        self.home.add(Node('button', description='Open account menu'))
        self.assertEqual(grok.main(), 0)
        self.assertFalse(self.actions)
        self.send.assert_not_called()

    def test_meter_boundaries(self):
        for raw, expected in (('0', 0), ('85.5', 86), ('100', 100), ('100.2', None)):
            self.bar.name = 'Weekly usage: %s%% used' % raw
            self.assertEqual(grok.weekly(list(grok.walk(self.meter))), expected)

    def test_wrong_meter_or_missing_reset_closes_without_publishing(self):
        self.bar.name = 'Weekly usage: 20% left'
        self.assertEqual(grok.main(), 0)
        self.assertEqual(self.app.children, [self.home])
        self.bar.name = 'Weekly usage: 20% used'
        self.section.children.pop()
        self.assertEqual(grok.main(), 0)
        self.assertEqual(self.app.children, [self.home])
        self.send.assert_not_called()

    def test_missing_general_does_not_press_usage(self):
        self.general.children.pop(0)
        self.assertEqual(grok.main(), 0)
        self.assertEqual(self.actions, ['open', 'select', 'press'])
        self.assertEqual(self.app.children, [self.home])
        self.send.assert_not_called()

    def test_transient_node_error_retries_without_reopening(self):
        with patch.object(self.bar, 'get_name', side_effect=[
                RuntimeError('node expired'), self.bar.name, self.bar.name]):
            self.assertEqual(grok.main(), 0)
        self.assertEqual(self.actions.count('open'), 1)
        self.send.assert_called_once()

    def test_hidden_exception_details(self):
        self.send.side_effect = RuntimeError('private diagnostic')
        self.assertEqual(grok.main(), 1)
        self.assertNotIn('private diagnostic', str(self.log.call_args_list))


if __name__ == '__main__':
    unittest.main()
