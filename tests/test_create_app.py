import multiprocessing
import time
import unittest
from unittest.mock import patch

from app.app import create_app, db
from app.demo_helpers import DVDs_data
from app.models import User
from app.queries import get_all_dvds


def start_worker(all_workers_ready, delay):
    """ Create the app in a process of its own, as each gunicorn worker does """
    create_all = db.create_all

    def slow_create_all():
        """ Give the other workers time to get in between """
        time.sleep(1)
        create_all()
        time.sleep(1)

    with patch.object(db, 'create_all', slow_create_all):
        all_workers_ready.wait()
        time.sleep(delay)
        app = create_app('creation_test')

    # No worker may start to work with incomplete data
    with app.app_context():
        assert db.session.query(User).count() == 2


@unittest.skipUnless('fork' in multiprocessing.get_all_start_methods(), 'gunicorn needs fork')
class CreateAppTestCase(unittest.TestCase):
    """ This class tests the creation of the app. """

    # The last worker starts when there are tables, but no users yet
    delays = [0, 0, 1.5]

    def setUp(self):
        # Just need to get access to the database instance here
        # and push the context
        self.app = create_app('creation_test')
        self.app_context = self.app.app_context()
        self.app_context.push()
        self.db = db
        # The workers should not find any tables
        self.db.drop_all()

    def tearDown(self):
        self.db.drop_all()
        self.app_context.pop()

    def test_several_workers(self):
        """ Test that workers started at the same time only set up the database once """

        context = multiprocessing.get_context('fork')  # Like gunicorn
        all_workers_ready = context.Barrier(len(self.delays), timeout=60)
        workers = [context.Process(target=start_worker, args=(all_workers_ready, delay)) for delay in self.delays]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()

        self.assertEqual([worker.exitcode for worker in workers], [0] * len(self.delays))
        self.assertEqual(len(get_all_dvds(self.db)), len(DVDs_data))
        self.assertEqual(self.db.session.query(User).count(), 2)
